"""Asyncio load generator manager with live metrics, safety caps, auto-stop, and pod attribution."""

import asyncio
import math
import os
import time
import uuid
from collections import deque
from datetime import datetime, timezone
from typing import Any, Callable, Deque, Dict, List, Optional, Tuple

import httpx
import numpy as np
import psutil

from dashboard.backend.config import Settings
from dashboard.backend.loadgen.exporter import export_run_artifacts
from dashboard.backend.loadgen.patterns import (
    LoadTestRequestConfig,
    evaluate_target_level,
    sample_schedule_preview,
    validate_loadtest_config,
)
from dashboard.backend.loadgen.payloads import PayloadPool, SCENE_CLASSES
from dashboard.backend.store import StateStore


LATENCY_BINS: List[Tuple[str, float, float]] = [
    ("0-10ms", 0.0, 10.0),
    ("10-25ms", 10.0, 25.0),
    ("25-50ms", 25.0, 50.0),
    ("50-100ms", 50.0, 100.0),
    ("100-250ms", 100.0, 250.0),
    ("250-500ms", 250.0, 500.0),
    ("500-1000ms", 500.0, 1000.0),
    (">1000ms", 1000.0, float("inf")),
]

CONFIDENCE_BINS: List[Tuple[str, float, float]] = [
    ("0.0-0.2", 0.0, 0.2),
    ("0.2-0.4", 0.2, 0.4),
    ("0.4-0.6", 0.4, 0.6),
    ("0.6-0.8", 0.6, 0.8),
    ("0.8-0.95", 0.8, 0.95),
    ("0.95-1.0", 0.95, 1.0001),
]


class RunAlreadyActiveError(RuntimeError):
    """Raised when attempting to start a second concurrent load test."""


def _utc_iso(ts: Optional[float] = None) -> str:
    dt = datetime.fromtimestamp(ts if ts is not None else time.time(), tz=timezone.utc)
    return dt.isoformat()


def _quantiles(values: List[float]) -> Tuple[float, float, float]:
    if not values:
        return 0.0, 0.0, 0.0
    arr = np.array(values, dtype=np.float64)
    p50, p95, p99 = np.percentile(arr, [50.0, 95.0, 99.0])
    return round(float(p50), 2), round(float(p95), 2), round(float(p99), 2)


class _ActiveRunState:
    def __init__(
        self,
        run_id: str,
        config: LoadTestRequestConfig,
        peak_target: float,
        start_wall_ts: float,
        baseline_pod_counts: Dict[str, int],
    ):
        self.run_id = run_id
        self.config = config
        self.peak_target = peak_target
        self.start_wall_ts = start_wall_ts
        self.end_wall_ts: Optional[float] = None
        self.status = "running"  # running, completed, stopped, auto_stopped, failed
        self.abort_reason: Optional[str] = None

        self.inflight = 0
        self.total_requests = 0
        self.total_ok = 0
        self.total_err = 0
        self.error_breakdown: Dict[str, int] = {
            "http_4xx": 0,
            "http_5xx": 0,
            "timeout": 0,
            "connect": 0,
            "other": 0,
        }
        self.class_counts: Dict[str, int] = {c: 0 for c in SCENE_CLASSES}
        self.latency_hist: List[int] = [0] * len(LATENCY_BINS)
        self.confidence_hist: List[int] = [0] * len(CONFIDENCE_BINS)
        self.all_latencies: List[float] = []
        self.recent_requests: Deque[Dict[str, Any]] = deque(maxlen=300)
        self.recent_predictions: Deque[Dict[str, Any]] = deque(maxlen=8)
        self.markers: List[Dict[str, Any]] = [
            {"ts": round(start_wall_ts, 3), "elapsed_sec": 0.0, "type": "start", "label": "Start"}
        ]

        # Per-second scratch accumulators
        self.cur_sec_ok = 0
        self.cur_sec_err = 0
        self.cur_sec_err_types: Dict[str, int] = {k: 0 for k in self.error_breakdown}
        self.cur_sec_lats: List[float] = []
        self.rolling_10s_buckets: Deque[Tuple[int, int, List[float]]] = deque(maxlen=10)
        self.high_error_streak_sec = 0.0

        # Generator health
        self.cur_sec_max_lag_ms = 0.0
        self.latest_lag_ms = 0.0
        self.latest_gen_cpu_pct = 0.0
        self.peak_lag_ms = 0.0
        self.peak_gen_cpu_pct = 0.0
        self.gen_saturated = False

        self.baseline_pod_counts = baseline_pod_counts
        self.timeseries: List[Dict[str, Any]] = []


class LoadTestManager:
    """Manages controller-only load tests, live telemetry, safety fuses, and exports."""

    def __init__(
        self,
        settings: Settings,
        state_store: StateStore,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.settings = settings
        self.store = state_store
        self._transport = transport
        self.payload_pool = PayloadPool(settings.loadgen_payloads_dir)
        self._proc = psutil.Process(os.getpid())
        self._proc.cpu_percent(interval=None)  # prime baseline

        self._run_lock = asyncio.Lock()
        self._stop_requested = asyncio.Event()
        self._runner_task: Optional[asyncio.Task] = None
        self._active: Optional[_ActiveRunState] = None
        self._last_completed_summary: Optional[Dict[str, Any]] = None

    def get_public_config(self) -> Dict[str, Any]:
        return {
            "enabled": True,
            "target_url": self.settings.nodeport_predict_url,
            "caps": {
                "max_rps": self.settings.loadgen_max_rps,
                "max_users": self.settings.loadgen_max_users,
                "max_duration_sec": self.settings.loadgen_max_duration_sec,
                "confirm_rps": self.settings.loadgen_confirm_rps,
                "error_stop_pct": self.settings.loadgen_error_stop_pct,
                "error_stop_window_sec": self.settings.loadgen_error_stop_window_sec,
            },
            "scene_classes": SCENE_CLASSES,
            "payloads": self.payload_pool.get_summary(),
        }

    def is_running(self) -> bool:
        return self._runner_task is not None and not self._runner_task.done()

    def _capture_pod_baselines(self) -> Dict[str, int]:
        snap = self.store.snapshot(mode="controller")
        baselines: Dict[str, int] = {}
        for pod in snap.get("pods", []):
            tf = pod.get("tf_serving") or {}
            ok_cnt = tf.get("request_count_ok")
            if ok_cnt is not None:
                baselines[pod["name"]] = int(ok_cnt)
        return baselines

    def _compute_pod_deltas(self, run_state: Optional[_ActiveRunState]) -> List[Dict[str, Any]]:
        if run_state is None:
            return []
        snap = self.store.snapshot(mode="controller")
        deltas = []
        total_delta = 0
        for pod in snap.get("pods", []):
            tf = pod.get("tf_serving") or {}
            cur_ok = tf.get("request_count_ok")
            if cur_ok is None:
                continue
            base_ok = run_state.baseline_pod_counts.get(pod["name"], 0)
            delta = max(0, int(cur_ok) - int(base_ok))
            total_delta += delta
            deltas.append({
                "pod": pod["name"],
                "node": pod.get("node_name"),
                "state": pod.get("state_badge"),
                "delta_requests": delta,
            })
        for row in deltas:
            row["share_pct"] = round((row["delta_requests"] / total_delta) * 100.0, 1) if total_delta > 0 else 0.0
        return deltas

    async def start_run(self, raw_cfg: LoadTestRequestConfig) -> Dict[str, Any]:
        if self._run_lock.locked() or self.is_running():
            raise RunAlreadyActiveError("A load test is already active; wait or stop it first.")

        async with self._run_lock:
            if self.is_running():
                raise RunAlreadyActiveError("A load test is already active; wait or stop it first.")

            cfg, peak_target = validate_loadtest_config(
                raw_cfg,
                max_rps=self.settings.loadgen_max_rps,
                max_users=self.settings.loadgen_max_users,
                max_duration_sec=self.settings.loadgen_max_duration_sec,
            )
            if cfg.class_filter == "custom" and self.payload_pool.custom_sample is None:
                raise ValueError("Custom image selected, but no custom image has been uploaded yet.")

            run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S_") + uuid.uuid4().hex[:6]
            now = time.time()
            baselines = self._capture_pod_baselines()
            state = _ActiveRunState(
                run_id=run_id,
                config=cfg,
                peak_target=peak_target,
                start_wall_ts=now,
                baseline_pod_counts=baselines,
            )
            self._active = state
            self._stop_requested.clear()
            self._runner_task = asyncio.create_task(self._execute_run(state))
            return self.live_snapshot()

    async def stop_run(self, reason: str = "User stopped test") -> Dict[str, Any]:
        if not self.is_running() or self._active is None:
            return {"stopped": False, "message": "No active load test"}
        self._active.abort_reason = reason
        if self._active.status == "running":
            self._active.status = "stopped"
        self._stop_requested.set()
        if self._runner_task:
            try:
                await asyncio.wait_for(asyncio.shield(self._runner_task), timeout=5.0)
            except asyncio.TimeoutError:
                self._runner_task.cancel()
        return self.live_snapshot()

    async def _execute_run(self, state: _ActiveRunState) -> None:
        cfg = state.config
        start_mono = time.monotonic()
        end_mono = start_mono + cfg.duration_sec

        limits = (
            httpx.Limits(max_connections=300, max_keepalive_connections=150)
            if cfg.keep_alive
            else httpx.Limits(max_connections=300, max_keepalive_connections=0)
        )
        client_kwargs: Dict[str, Any] = {
            "timeout": httpx.Timeout(10.0, connect=3.0),
            "limits": limits,
        }
        if self._transport is not None:
            client_kwargs["transport"] = self._transport

        headers = {"Content-Type": "application/json"}
        if not cfg.keep_alive:
            headers["Connection"] = "close"

        inflight_sem = asyncio.Semaphore(max(64, int(self.settings.loadgen_max_rps * 3)))
        worker_tasks: set[asyncio.Task] = set()

        async def fire_one(client: httpx.AsyncClient) -> None:
            sample = self.payload_pool.pick(cfg.class_filter)
            body = sample.tensor_json_bytes if cfg.signature == "serving_tensor" else sample.default_json_bytes
            state.inflight += 1
            t0 = time.perf_counter()
            ok = False
            err_type: Optional[str] = None
            pred_cls: Optional[str] = None
            conf: Optional[float] = None
            status_code: Optional[int] = None
            try:
                resp = await client.post(self.settings.nodeport_predict_url, content=body, headers=headers)
                lat_ms = (time.perf_counter() - t0) * 1000.0
                status_code = resp.status_code
                if resp.status_code == 200:
                    ok = True
                    try:
                        preds = resp.json().get("predictions", [])
                        if preds and isinstance(preds[0], list) and preds[0]:
                            vec = [float(x) for x in preds[0]]
                            best_idx = max(range(len(vec)), key=lambda i: vec[i])
                            pred_cls = SCENE_CLASSES[best_idx] if best_idx < len(SCENE_CLASSES) else f"class_{best_idx}"
                            conf = max(0.0, min(1.0, vec[best_idx]))
                    except Exception:
                        pass
                elif 400 <= resp.status_code < 500:
                    err_type = "http_4xx"
                else:
                    err_type = "http_5xx"
            except httpx.TimeoutException:
                lat_ms = (time.perf_counter() - t0) * 1000.0
                err_type = "timeout"
            except httpx.ConnectError:
                lat_ms = (time.perf_counter() - t0) * 1000.0
                err_type = "connect"
            except asyncio.CancelledError:
                state.inflight = max(0, state.inflight - 1)
                raise
            except Exception:
                lat_ms = (time.perf_counter() - t0) * 1000.0
                err_type = "other"
            finally:
                state.inflight = max(0, state.inflight - 1)

            elapsed_now = round(time.monotonic() - start_mono, 3)
            self._record_result(
                state=state,
                elapsed_sec=elapsed_now,
                lat_ms=lat_ms,
                ok=ok,
                err_type=err_type,
                status_code=status_code,
                pred_cls=pred_cls,
                conf=conf,
                sample=sample,
            )

        async def loop_lag_watchdog() -> None:
            loop = asyncio.get_running_loop()
            interval = 0.1
            expected = loop.time() + interval
            while not self._stop_requested.is_set():
                await asyncio.sleep(interval)
                now_l = loop.time()
                lag_ms = max(0.0, (now_l - expected) * 1000.0)
                if lag_ms > state.cur_sec_max_lag_ms:
                    state.cur_sec_max_lag_ms = lag_ms
                expected = now_l + interval

        async def metrics_ticker() -> None:
            tick_idx = 0
            while not self._stop_requested.is_set():
                await asyncio.sleep(1.0)
                tick_idx += 1
                now_wall = time.time()
                elapsed = round(min(float(cfg.duration_sec), time.monotonic() - start_mono), 2)
                target = evaluate_target_level(cfg, elapsed)

                sec_ok = state.cur_sec_ok
                sec_err = state.cur_sec_err
                sec_total = sec_ok + sec_err
                sec_lats = state.cur_sec_lats
                state.cur_sec_ok = 0
                state.cur_sec_err = 0
                err_types_copy = dict(state.cur_sec_err_types)
                state.cur_sec_err_types = {k: 0 for k in state.error_breakdown}
                state.cur_sec_lats = []

                state.rolling_10s_buckets.append((sec_ok, sec_err, sec_lats))
                win_ok = sum(b[0] for b in state.rolling_10s_buckets)
                win_err = sum(b[1] for b in state.rolling_10s_buckets)
                win_total = win_ok + win_err
                win_lats: List[float] = []
                for b in state.rolling_10s_buckets:
                    win_lats.extend(b[2])
                p50, p95, p99 = _quantiles(win_lats)

                lag_ms = round(state.cur_sec_max_lag_ms, 2)
                state.cur_sec_max_lag_ms = 0.0
                cpu_pct = round(float(self._proc.cpu_percent(interval=None)), 1)
                state.latest_lag_ms = lag_ms
                state.latest_gen_cpu_pct = cpu_pct
                state.peak_lag_ms = max(state.peak_lag_ms, lag_ms)
                state.peak_gen_cpu_pct = max(state.peak_gen_cpu_pct, cpu_pct)
                state.gen_saturated = (lag_ms > 50.0) or (cpu_pct > 85.0)

                snap = self.store.snapshot(mode="controller")
                cs = snap.get("cluster_summary", {})
                state.timeseries.append({
                    "elapsed_sec": tick_idx,
                    "ts": round(now_wall, 3),
                    "ts_iso": _utc_iso(now_wall),
                    "target_level": round(target, 2),
                    "achieved_rps": sec_total,
                    "ok_count": sec_ok,
                    "err_count": sec_err,
                    "err_types": err_types_copy,
                    "inflight": state.inflight,
                    "p50_ms": p50,
                    "p95_ms": p95,
                    "p99_ms": p99,
                    "loop_lag_ms": lag_ms,
                    "gen_cpu_pct": cpu_pct,
                    "ready_pods": cs.get("pods_ready", 0),
                    "cluster_cpu_m": cs.get("total_used_cpu_m", 0.0),
                })

                # Auto-stop check: sustained > error_stop_pct over error_stop_window_sec
                if win_total >= 5:
                    err_pct = (win_err / float(win_total)) * 100.0
                    if err_pct > self.settings.loadgen_error_stop_pct:
                        state.high_error_streak_sec += 1.0
                    else:
                        state.high_error_streak_sec = 0.0
                else:
                    state.high_error_streak_sec = 0.0

                if state.high_error_streak_sec >= self.settings.loadgen_error_stop_window_sec:
                    state.status = "auto_stopped"
                    state.abort_reason = (
                        f"Auto-stopped: rolling error rate exceeded "
                        f"{self.settings.loadgen_error_stop_pct:.0f}% for "
                        f"{self.settings.loadgen_error_stop_window_sec:.0f}s"
                    )
                    self._stop_requested.set()
                    break

        async def open_loop_driver(client: httpx.AsyncClient) -> None:
            token_acc = 0.0
            step_dt = 0.025
            prev_t = time.monotonic()
            while not self._stop_requested.is_set():
                now_t = time.monotonic()
                if now_t >= end_mono:
                    break
                dt = max(0.0, now_t - prev_t)
                prev_t = now_t
                rate = evaluate_target_level(cfg, now_t - start_mono)
                token_acc += rate * dt
                to_launch = int(math.floor(token_acc))
                if to_launch > 0:
                    token_acc -= to_launch
                    for _ in range(to_launch):
                        if self._stop_requested.is_set() or time.monotonic() >= end_mono:
                            break
                        if inflight_sem.locked() and state.inflight >= max(64, int(self.settings.loadgen_max_rps * 3)):
                            break

                        async def _guarded():
                            async with inflight_sem:
                                await fire_one(client)

                        t = asyncio.create_task(_guarded())
                        worker_tasks.add(t)
                        t.add_done_callback(worker_tasks.discard)
                await asyncio.sleep(step_dt)

        async def closed_loop_driver(client: httpx.AsyncClient) -> None:
            active_workers: List[Tuple[asyncio.Event, asyncio.Task]] = []

            async def worker_loop(stop_ev: asyncio.Event) -> None:
                while not stop_ev.is_set() and not self._stop_requested.is_set() and time.monotonic() < end_mono:
                    await fire_one(client)
                    if cfg.think_time_ms > 0 and not stop_ev.is_set() and not self._stop_requested.is_set():
                        await asyncio.sleep(cfg.think_time_ms / 1000.0)

            try:
                while not self._stop_requested.is_set() and time.monotonic() < end_mono:
                    desired = max(1, min(self.settings.loadgen_max_users, round(evaluate_target_level(cfg, time.monotonic() - start_mono))))
                    while len(active_workers) < desired:
                        ev = asyncio.Event()
                        t = asyncio.create_task(worker_loop(ev))
                        active_workers.append((ev, t))
                    while len(active_workers) > desired:
                        ev, t = active_workers.pop()
                        ev.set()
                        worker_tasks.add(t)
                        t.add_done_callback(worker_tasks.discard)
                    await asyncio.sleep(0.2)
            finally:
                for ev, t in active_workers:
                    ev.set()
                    worker_tasks.add(t)
                    t.add_done_callback(worker_tasks.discard)

        lag_task = asyncio.create_task(loop_lag_watchdog())
        tick_task = asyncio.create_task(metrics_ticker())
        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                if cfg.loop_mode == "open":
                    await open_loop_driver(client)
                else:
                    await closed_loop_driver(client)

                # Wait briefly for in-flight requests on normal completion; cancel promptly on stop/auto-stop
                if not self._stop_requested.is_set() and worker_tasks:
                    try:
                        await asyncio.wait_for(asyncio.gather(*list(worker_tasks), return_exceptions=True), timeout=2.5)
                    except asyncio.TimeoutError:
                        pass
                for t in list(worker_tasks):
                    if not t.done():
                        t.cancel()
                if worker_tasks:
                    await asyncio.gather(*list(worker_tasks), return_exceptions=True)

            if state.status == "running":
                state.status = "completed"
        except asyncio.CancelledError:
            if state.status == "running":
                state.status = "stopped"
            raise
        except Exception as e:
            state.status = "failed"
            state.abort_reason = f"{type(e).__name__}: {e}"
        finally:
            self._stop_requested.set()
            lag_task.cancel()
            tick_task.cancel()
            await asyncio.gather(lag_task, tick_task, return_exceptions=True)
            state.end_wall_ts = time.time()
            end_elapsed = round(state.end_wall_ts - state.start_wall_ts, 2)
            marker_type = "auto_stop" if state.status == "auto_stopped" else ("stop" if state.status == "stopped" else "end")
            state.markers.append({
                "ts": round(state.end_wall_ts, 3),
                "elapsed_sec": end_elapsed,
                "type": marker_type,
                "label": state.status.replace("_", " ").title(),
            })
            summary = self._build_summary(state)
            self._last_completed_summary = summary
            try:
                run_dir = os.path.join(self.settings.loadgen_runs_dir, state.run_id)
                export_run_artifacts(run_dir, summary)
            except Exception:
                pass

    def _record_result(
        self,
        state: _ActiveRunState,
        elapsed_sec: float,
        lat_ms: float,
        ok: bool,
        err_type: Optional[str],
        status_code: Optional[int],
        pred_cls: Optional[str],
        conf: Optional[float],
        sample: Any,
    ) -> None:
        state.total_requests += 1
        state.all_latencies.append(lat_ms)
        state.cur_sec_lats.append(lat_ms)

        for idx, (_, low, high) in enumerate(LATENCY_BINS):
            if low <= lat_ms < high:
                state.latency_hist[idx] += 1
                break

        if ok:
            state.total_ok += 1
            state.cur_sec_ok += 1
            if pred_cls in state.class_counts:
                state.class_counts[pred_cls] += 1
            if conf is not None:
                for idx, (_, low, high) in enumerate(CONFIDENCE_BINS):
                    if low <= conf < high:
                        state.confidence_hist[idx] += 1
                        break
            if pred_cls is not None and (len(state.recent_predictions) < 8 or (state.total_ok % 3 == 1)):
                state.recent_predictions.appendleft({
                    "ts": round(time.time(), 2),
                    "filename": sample.filename,
                    "true_class": sample.true_class,
                    "pred_class": pred_cls,
                    "confidence": round(conf, 4) if conf is not None else None,
                    "lat_ms": round(lat_ms, 1),
                    "thumb_data_uri": sample.thumb_data_uri,
                })
        else:
            state.total_err += 1
            state.cur_sec_err += 1
            etype = err_type or "other"
            if etype in state.error_breakdown:
                state.error_breakdown[etype] += 1
                state.cur_sec_err_types[etype] += 1
            else:
                state.error_breakdown["other"] += 1
                state.cur_sec_err_types["other"] += 1

        state.recent_requests.append({
            "t": elapsed_sec,
            "lat_ms": round(lat_ms, 2),
            "ok": ok,
            "status": status_code,
            "err": err_type,
            "cls": pred_cls,
        })

    def _build_summary(self, state: _ActiveRunState) -> Dict[str, Any]:
        p50, p95, p99 = _quantiles(state.all_latencies)
        mean_ms = round(float(np.mean(state.all_latencies)), 2) if state.all_latencies else 0.0
        min_ms = round(float(min(state.all_latencies)), 2) if state.all_latencies else 0.0
        max_ms = round(float(max(state.all_latencies)), 2) if state.all_latencies else 0.0
        dur = max(0.1, (state.end_wall_ts or time.time()) - state.start_wall_ts)

        return {
            "demo_label": "DEMO LOAD",
            "run_id": state.run_id,
            "status": state.status,
            "abort_reason": state.abort_reason,
            "started_at": _utc_iso(state.start_wall_ts),
            "ended_at": _utc_iso(state.end_wall_ts) if state.end_wall_ts else None,
            "elapsed_sec": round(dur, 2),
            "config": state.config.to_dict(),
            "peak_target": state.peak_target,
            "totals": {
                "requests": state.total_requests,
                "ok": state.total_ok,
                "errors": state.total_err,
                "error_rate_pct": round((state.total_err / state.total_requests) * 100.0, 2) if state.total_requests else 0.0,
                "avg_rps": round(state.total_requests / dur, 2),
            },
            "latency_ms": {
                "min": min_ms,
                "p50": p50,
                "p95": p95,
                "p99": p99,
                "mean": mean_ms,
                "max": max_ms,
            },
            "error_breakdown": dict(state.error_breakdown),
            "class_counts": dict(state.class_counts),
            "latency_histogram": [
                {"bin": LATENCY_BINS[i][0], "count": state.latency_hist[i]}
                for i in range(len(LATENCY_BINS))
            ],
            "confidence_histogram": [
                {"bin": CONFIDENCE_BINS[i][0], "count": state.confidence_hist[i]}
                for i in range(len(CONFIDENCE_BINS))
            ],
            "generator_health": {
                "latest_loop_lag_ms": state.latest_lag_ms,
                "peak_loop_lag_ms": round(state.peak_lag_ms, 2),
                "latest_cpu_pct": state.latest_gen_cpu_pct,
                "peak_cpu_pct": round(state.peak_gen_cpu_pct, 1),
                "saturated": state.gen_saturated,
            },
            "pod_deltas": self._compute_pod_deltas(state),
            "markers": list(state.markers),
            "timeseries": list(state.timeseries),
        }

    def live_snapshot(self) -> Dict[str, Any]:
        st = self._active
        if st is None:
            return {
                "demo_label": "DEMO LOAD",
                "active": False,
                "status": "idle",
                "last_run": self._summary_without_timeseries(self._last_completed_summary)
                if self._last_completed_summary
                else None,
            }

        summary = self._build_summary(st)
        summary["active"] = st.status == "running" and self.is_running()
        summary["inflight"] = st.inflight
        summary["recent_requests"] = list(st.recent_requests)[-200:]
        summary["recent_predictions"] = list(st.recent_predictions)
        summary["schedule_preview"] = sample_schedule_preview(st.config, num_points=61)
        return summary

    def _summary_without_timeseries(self, full: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        if not full:
            return None
        copy = dict(full)
        copy.pop("timeseries", None)
        return copy

    def list_saved_runs(self, limit: int = 20) -> List[Dict[str, Any]]:
        runs_dir = self.settings.loadgen_runs_dir
        if not runs_dir or not os.path.isdir(runs_dir):
            return []
        entries = []
        for name in sorted(os.listdir(runs_dir), reverse=True):
            s_path = os.path.join(runs_dir, name, "summary.json")
            if os.path.isfile(s_path):
                try:
                    import json
                    with open(s_path, "r", encoding="utf-8") as f:
                        data = json.load(f)
                    entries.append({
                        "run_id": data.get("run_id", name),
                        "demo_label": data.get("demo_label", "DEMO LOAD"),
                        "status": data.get("status"),
                        "started_at": data.get("started_at"),
                        "elapsed_sec": data.get("elapsed_sec"),
                        "config": data.get("config"),
                        "totals": data.get("totals"),
                        "latency_ms": data.get("latency_ms"),
                    })
                except Exception:
                    continue
            if len(entries) >= limit:
                break
        return entries

    def get_run_summary(self, run_id: str) -> Optional[Dict[str, Any]]:
        safe_id = os.path.basename(run_id)
        if not safe_id:
            return None
        s_path = os.path.join(self.settings.loadgen_runs_dir, safe_id, "summary.json")
        if not os.path.isfile(s_path):
            return None
        import json
        with open(s_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def get_run_export_path(self, run_id: str, fmt: str) -> Optional[Tuple[str, str]]:
        safe_id = os.path.basename(run_id)
        if not safe_id:
            return None
        mapping = {
            "json": ("summary.json", "application/json"),
            "csv": ("timeseries.csv", "text/csv"),
            "png": ("summary.png", "image/png"),
        }
        if fmt not in mapping:
            return None
        fname, media_type = mapping[fmt]
        path = os.path.join(self.settings.loadgen_runs_dir, safe_id, fname)
        if not os.path.isfile(path):
            return None
        return path, media_type
