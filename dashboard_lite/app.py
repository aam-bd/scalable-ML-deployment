"""Phase D10 Simple Live Dashboard (port 8090) & Visitor Classifier Page (port 8091).

Completely self-contained single-file backend:
- Dashboard server strictly binds 127.0.0.1:8090 (max 5 endpoints, plain 2s polling).
- Classifier server binds TRY_BIND:8091 (default 127.0.0.1) with Pillow check,
  5 MB upload cap, rate limit, and rotated anonymized JSONL log (no raw IP/filename).
- Read-only Kubernetes token only; zero writes to cluster or existing dashboard.
"""

import asyncio
import base64
import glob
import hashlib
import io
import json
import logging
import os
import random
import re
import secrets
import sys
import time
from collections import defaultdict, deque
from datetime import datetime
from logging.handlers import RotatingFileHandler
from typing import Any, Deque, Dict, List, Optional, Tuple

import httpx
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.abspath(os.path.join(BASE_DIR, ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"), override=False)

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

SCENE_CLASSES = ["buildings", "forest", "glacier", "mountain", "sea", "street"]
PRESETS = {"light": 3, "medium": 10, "heavy": 24}
_TF_OK_RE = re.compile(r'^:tensorflow:serving:request_count\{([^}]*)\}\s+([0-9eE.+\-]+)', re.MULTILINE)


def _resolve_ssl(raw: str) -> Any:
    val = (raw or "").strip()
    if val.lower() in ("false", "0", "no", ""):
        return False
    if val.lower() in ("true", "1", "yes"):
        return True
    return val if os.path.isabs(val) else os.path.join(REPO_ROOT, val)


def parse_cpu_millicores(qty: Any) -> float:
    if not qty:
        return 0.0
    s = str(qty).strip()
    if s.endswith("n"):
        return float(s[:-1]) / 1_000_000.0
    if s.endswith("u"):
        return float(s[:-1]) / 1_000.0
    if s.endswith("m"):
        return float(s[:-1])
    return float(s) * 1000.0


def hhmmss(ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(ts or time.time()).strftime("%H:%M:%S")


def load_payloads() -> List[bytes]:
    pdir = os.path.join(BASE_DIR, "payloads")
    files = sorted(glob.glob(os.path.join(pdir, "*.jpg")) + glob.glob(os.path.join(pdir, "*.png")))
    encoded: List[bytes] = []
    for fp in files:
        with open(fp, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        encoded.append(json.dumps({"signature_name": "serving_default", "instances": [{"b64": b64}]}).encode())
    if not encoded:
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), (30, 80, 120)).save(buf, format="JPEG")
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        encoded.append(json.dumps({"signature_name": "serving_default", "instances": [{"b64": b64}]}).encode())
    return encoded


class Settings:
    def __init__(self) -> None:
        self.k8s_api_url = os.getenv("K8S_API_URL", "https://10.13.130.137:6443").rstrip("/")
        self.k8s_token = os.getenv("K8S_TOKEN", "").strip()
        self.k8s_verify_ssl = _resolve_ssl(os.getenv("K8S_VERIFY_SSL", "dashboard/.k3s-ca.pem"))
        self.namespace = os.getenv("K8S_NAMESPACE", "default")
        self.target_label = os.getenv("TARGET_APP_LABEL", "classifier-serving")
        self.predict_url = os.getenv("NODEPORT_PREDICT_URL", "http://10.13.130.137:30501/v1/models/classifier:predict")
        self.dash_port = int(os.getenv("DASHBOARD_PORT", "8090"))
        self.cls_port = int(os.getenv("CLASSIFIER_PORT", "8091"))
        self.try_bind = os.getenv("TRY_BIND", "127.0.0.1").strip() or "127.0.0.1"
        self.max_concurrency = int(os.getenv("DEMO_LOAD_MAX_CONCURRENCY", "32"))
        self.load_duration_sec = int(os.getenv("DEMO_LOAD_DURATION_SEC", "60"))
        self.cls_rate_rpm = int(os.getenv("CLASSIFIER_RATE_LIMIT_RPM", "30"))
        self.error_stop_sec = int(os.getenv("DEMO_LOAD_ERROR_STOP_SEC", "10"))
        self.enable_collectors = os.getenv("LITE_ENABLE_COLLECTORS", "true").lower() in ("true", "1", "yes")


class LiteState:
    """In-memory cluster state, 10-minute graph history, plain logs, and demo load."""

    def __init__(self, cfg: Settings) -> None:
        self.cfg = cfg
        self.salt = secrets.token_hex(16)
        self.payloads = load_payloads()

        # Live telemetry snapshots (None = no data yet / unreachable)
        self.k8s_ok: Optional[bool] = None
        self.metrics_ok: Optional[bool] = None
        self.tf_ok: Optional[bool] = None
        self.probe_ok: Optional[bool] = None
        self.probe_ms: Optional[float] = None
        self.cpu_updated_ts: Optional[float] = None

        self.nodes: List[Dict[str, Any]] = []
        self.pods: List[Dict[str, Any]] = []
        self.hpa: Optional[Dict[str, Any]] = None
        self.pod_hits: Dict[str, int] = {}
        self.pod_rps: Dict[str, float] = {}
        self.pod_last_hit_ts: Dict[str, float] = {}
        self.pod_cpu_pct: Dict[str, Optional[float]] = {}
        self.prev_hit_sample: Dict[str, Tuple[int, float]] = {}

        # Change-detection trackers for plain-English System log
        self._seen_nodes: Dict[str, bool] = {}
        self._seen_pods: Dict[str, Tuple[str, str, int, Optional[str]]] = {}
        self._seen_hpa_des: Optional[int] = None
        self._seen_probe: Optional[bool] = None
        self._seen_k8s: Optional[bool] = None
        self._seen_event_uids: set[str] = set()

        # Rolling logs & 10-min graph ring buffer (max 300 ticks @ 2 s)
        self.sys_log: Deque[Dict[str, str]] = deque(maxlen=50)
        self.user_log: Deque[Dict[str, str]] = deque(maxlen=100)
        self.history: Deque[Dict[str, Any]] = deque(maxlen=300)
        self.error_times: Deque[float] = deque(maxlen=2000)

        # Visitor counters & rotated JSONL file logger
        self.seen_visitors: set[str] = set()
        self.pred_count = 0
        self.last_class = "--"
        self.last_visitor_pred_ts: float = 0.0
        self.rate_buckets: Dict[str, Deque[float]] = defaultdict(deque)

        data_dir = os.path.join(BASE_DIR, "data")
        os.makedirs(data_dir, exist_ok=True)
        self._activity_logger = logging.getLogger("dashboard_lite.user_activity")
        self._activity_logger.propagate = False
        self._activity_logger.handlers.clear()
        handler = RotatingFileHandler(
            os.path.join(data_dir, "user_activity.jsonl"), maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
        )
        self._activity_logger.addHandler(handler)
        self._activity_logger.setLevel(logging.INFO)

        # Demo load runtime state
        self.load_task: Optional[asyncio.Task] = None
        self.load_stop_ev = asyncio.Event()
        self.load_preset: Optional[str] = None
        self.load_start_ts: float = 0.0
        self.load_sent = 0
        self.load_failed = 0
        self.load_recent: Deque[Tuple[float, bool]] = deque(maxlen=2000)

    def add_sys(self, level: str, text: str) -> None:
        self.sys_log.appendleft({"ts": hhmmss(), "level": level, "text": text})

    def add_error(self) -> None:
        self.error_times.append(time.time())

    def visitor_id(self, client_ip: str) -> str:
        digest = hashlib.sha256(f"{self.salt}:{client_ip}".encode()).hexdigest()
        return digest[:4].upper()

    def log_visitor(self, vid: str, kind: str, text: str) -> None:
        self.seen_visitors.add(vid)
        entry = {"ts": hhmmss(), "visitor_id": vid, "kind": kind, "text": text}
        self.user_log.appendleft(entry)
        self._activity_logger.info(json.dumps({"time": datetime.now().isoformat(), **entry}))

    def apply_k8s_snapshot(
        self, nodes_raw: List[dict], pods_raw: List[dict], hpas_raw: List[dict], events_raw: List[dict]
    ) -> None:
        self.k8s_ok = True
        if self._seen_k8s is False:
            self.add_sys("OK", "Kubernetes API is reachable again")
        self._seen_k8s = True

        # 1. Nodes
        parsed_nodes = []
        for n in sorted(nodes_raw, key=lambda x: x["metadata"]["name"]):
            name = n["metadata"]["name"]
            labels = n["metadata"].get("labels") or {}
            conds = {c["type"]: c["status"] for c in (n.get("status", {}).get("conditions") or [])}
            ready = conds.get("Ready") == "True"
            is_cp = any("control-plane" in k or "master" in k for k in labels)
            parsed_nodes.append({"name": name, "ready": ready, "role": "control-plane" if is_cp else "worker"})
            prev = self._seen_nodes.get(name)
            if prev is True and not ready:
                self.add_sys("ISSUE", f"Node {name} went down")
            elif prev is False and ready:
                self.add_sys("OK", f"Node {name} is back")
            self._seen_nodes[name] = ready
        self.nodes = parsed_nodes

        # 2. Pods (matching target label, simplified states)
        parsed_pods = []
        cur_pod_names = set()
        for p in sorted(pods_raw, key=lambda x: x["metadata"]["name"]):
            meta = p["metadata"]
            name = meta["name"]
            cur_pod_names.add(name)
            short = name.split("-")[-1]
            node = p.get("spec", {}).get("nodeName") or "unscheduled"
            phase = p.get("status", {}).get("phase", "Unknown")
            css = p.get("status", {}).get("containerStatuses") or []
            ready = bool(css) and all(c.get("ready") for c in css)
            restarts = sum(c.get("restartCount", 0) for c in css)
            reason = None
            for c in css:
                w = (c.get("state") or {}).get("waiting") or {}
                lt = (c.get("lastState") or {}).get("terminated") or {}
                reason = w.get("reason") or lt.get("reason") or reason

            if meta.get("deletionTimestamp"):
                state = "Stopping"
            elif phase == "Failed" or reason in ("CrashLoopBackOff", "OOMKilled", "Error", "ImagePullBackOff"):
                state = "Failed"
            elif phase in ("Pending",) or reason in ("ContainerCreating", "PodInitializing"):
                state = "Starting"
            elif phase == "Running":
                state = "Running" if ready else "Starting"
            else:
                state = phase

            # Request CPU baseline for CPU % calculation
            containers = p.get("spec", {}).get("containers") or []
            req_m = sum(parse_cpu_millicores((c.get("resources") or {}).get("requests", {}).get("cpu")) for c in containers)
            parsed_pods.append({
                "name": name, "short": short, "node": node, "state": state,
                "ready": ready, "restarts": restarts, "req_cpu_m": req_m or 500.0,
            })

            # Plain-English diff transitions
            prev_p = self._seen_pods.get(name)
            if prev_p is None:
                if state == "Failed":
                    self.add_sys("ISSUE", f"Pod {short} failed ({reason or 'error'})")
                else:
                    self.add_sys("OK", f"Pod {short} started on {node}")
                    if ready:
                        self.add_sys("OK", f"Pod {short} is ready")
            else:
                _, prev_state, prev_rest, prev_reason = prev_p
                if restarts > prev_rest:
                    self.add_sys("WARN", f"Pod {short} restarted (count {prev_rest} -> {restarts})")
                if reason == "OOMKilled" and prev_reason != "OOMKilled":
                    self.add_sys("ISSUE", f"Pod {short} was killed (out of memory)")
                elif reason == "CrashLoopBackOff" and prev_reason != "CrashLoopBackOff":
                    self.add_sys("ISSUE", f"Pod {short} keeps crashing")
                elif state == "Running" and prev_state != "Running" and ready:
                    self.add_sys("OK", f"Pod {short} is ready")
                elif state != "Running" and prev_state == "Running" and not meta.get("deletionTimestamp"):
                    self.add_sys("WARN", f"Pod {short} is not ready yet")
            self._seen_pods[name] = (node, state, restarts, reason)

        for old_name in list(self._seen_pods):
            if old_name not in cur_pod_names:
                self.add_sys("INFO", f"Pod {old_name.split('-')[-1]} stopped")
                self._seen_pods.pop(old_name, None)
        self.pods = parsed_pods

        # 3. HPA
        if hpas_raw:
            h = hpas_raw[0]
            cur_r = int((h.get("status") or {}).get("currentReplicas") or 0)
            des_r = int((h.get("status") or {}).get("desiredReplicas") or 0)
            self.hpa = {"current": cur_r, "desired": des_r}
            if self._seen_hpa_des is not None and des_r != self._seen_hpa_des:
                self.add_sys("INFO", f"Autoscaler changed pods from {self._seen_hpa_des} to {des_r} (reason: CPU)")
            self._seen_hpa_des = des_r
        else:
            self.hpa = None

        # 4. Translate key Kubernetes Events (drop noisy "Pulled")
        for ev in events_raw:
            uid = ev.get("metadata", {}).get("uid") or ""
            if not uid or uid in self._seen_event_uids:
                continue
            self._seen_event_uids.add(uid)
            if len(self._seen_event_uids) == 1 and len(events_raw) > 5:
                continue  # skip backlog on initial startup
            reason = ev.get("reason", "")
            msg = ev.get("message", "")
            obj = (ev.get("involvedObject") or {}).get("name", "").split("-")[-1]
            if reason == "Pulled":
                continue
            if reason == "FailedScheduling":
                self.add_sys("ISSUE", "A pod could not be placed on any node")
            elif reason == "Unhealthy":
                self.add_sys("WARN", f"Pod {obj} is failing its health check")
            elif reason == "SuccessfulRescale" and "New size:" in msg and self.hpa is None:
                self.add_sys("INFO", f"Autoscaler updated pod count ({msg[:60]})")

    def apply_tf_counters(self, counts: Dict[str, Optional[int]]) -> None:
        now = time.time()
        ok_any = False
        # Exclude the dashboard's own 2 s health probe (~2 hits per 4 s poll on 1 pod)
        # so "Serving now" reflects real visitor or load traffic.
        min_extra_delta = 3 if len(counts) == 1 else 1
        visitor_recent = (now - self.last_visitor_pred_ts) <= 6.0
        for pod_name, val in counts.items():
            if val is None:
                continue
            ok_any = True
            self.pod_hits[pod_name] = val
            prev = self.prev_hit_sample.get(pod_name)
            if prev is not None:
                prev_val, prev_ts = prev
                dt = max(0.5, now - prev_ts)
                delta = max(0, val - prev_val)
                self.pod_rps[pod_name] = round(delta / dt, 1)
                if delta > min_extra_delta or (visitor_recent and delta > 0):
                    self.pod_last_hit_ts[pod_name] = now if (visitor_recent and delta <= min_extra_delta) else (now - 1.0)
            self.prev_hit_sample[pod_name] = (val, now)
        if ok_any:
            self.tf_ok = True

    def record_tick(self) -> None:
        now = time.time()
        rps_per_pod = {p["short"]: self.pod_rps.get(p["name"], 0.0) for p in self.pods if p["state"] == "Running"}
        cpu_per_pod = {p["short"]: self.pod_cpu_pct.get(p["name"]) for p in self.pods if self.pod_cpu_pct.get(p["name"]) is not None}
        ready_cnt = sum(1 for p in self.pods if p["ready"])
        self.history.append({
            "t": round(now, 1),
            "label": hhmmss(now),
            "total_rps": round(sum(rps_per_pod.values()), 1),
            "rps_per_pod": rps_per_pod,
            "resp_ms": round(self.probe_ms, 1) if (self.probe_ok and self.probe_ms is not None) else None,
            "cpu_per_pod": cpu_per_pod,
            "ready_pods": ready_cnt,
            "hpa_desired": self.hpa["desired"] if self.hpa else ready_cnt,
        })

    def compute_health(self) -> Tuple[str, str]:
        nodes_up = sum(1 for n in self.nodes if n["ready"])
        nodes_tot = len(self.nodes)
        pods_rdy = sum(1 for p in self.pods if p["ready"])
        pods_tot = len(self.pods)
        rt = f"{round(self.probe_ms)} ms" if self.probe_ms is not None else "no data"

        if self.k8s_ok is False or self.probe_ok is False or (self.k8s_ok and pods_rdy == 0):
            reason = "Kubernetes API unreachable" if self.k8s_ok is False else ("service probe failed" if self.probe_ok is False else "no pods ready")
            return "RED", f"{nodes_up} of {nodes_tot} nodes ready, {pods_rdy} of {pods_tot} pods ready — {reason}"
        if self.k8s_ok is None or self.probe_ok is None:
            return "YELLOW", "Connecting to cluster and service probe..."
        if nodes_up < nodes_tot or pods_rdy < pods_tot:
            return "YELLOW", f"{nodes_up} of {nodes_tot} nodes ready, {pods_rdy} of {pods_tot} pods ready, answering in {rt}"
        return "GREEN", f"{nodes_up} of {nodes_tot} nodes ready, {pods_rdy} of {pods_tot} pods ready, answering in {rt}"

    def snapshot(self) -> Dict[str, Any]:
        now = time.time()
        while self.error_times and (now - self.error_times[0]) > 60.0:
            self.error_times.popleft()

        health_color, health_msg = self.compute_health()
        nodes_up = sum(1 for n in self.nodes if n["ready"])
        pods_ready = sum(1 for p in self.pods if p["ready"])
        total_rps = round(sum(self.pod_rps.get(p["name"], 0.0) for p in self.pods), 1)

        pods_by_node: Dict[str, List[Dict[str, Any]]] = {n["name"]: [] for n in self.nodes}
        for p in self.pods:
            serving_now = (now - self.pod_last_hit_ts.get(p["name"], 0.0)) <= 5.5
            pods_by_node.setdefault(p["node"], []).append({
                "name": p["name"],
                "short": p["short"],
                "state": p["state"],
                "ready": p["ready"],
                "hits": self.pod_hits.get(p["name"]),
                "rps": self.pod_rps.get(p["name"]),
                "cpu_pct": self.pod_cpu_pct.get(p["name"]),
                "serving_now": serving_now,
            })

        nodes_out = []
        for n in self.nodes:
            plist = pods_by_node.get(n["name"], [])
            nodes_out.append({
                **n,
                "serving_now": any(p["serving_now"] for p in plist),
                "pods": plist,
            })

        load_active = self.load_task is not None and not self.load_task.done()
        elapsed = max(0.0, now - self.load_start_ts) if load_active else 0.0
        left = max(0, int(round(self.cfg.load_duration_sec - elapsed))) if load_active else 0
        load_rps = round(self.load_sent / max(0.5, elapsed), 1) if load_active else 0.0

        sources_down = []
        if self.k8s_ok is False:
            sources_down.append("Kubernetes API")
        if self.metrics_ok is False:
            sources_down.append("CPU metrics (~15s)")
        if self.tf_ok is False:
            sources_down.append("TF Serving counters")

        return {
            "health": {"color": health_color, "message": health_msg},
            "sources_warning": ("Cannot reach: " + ", ".join(sources_down)) if sources_down else None,
            "summary": {
                "nodes_up": f"{nodes_up}/{len(self.nodes)}" if self.k8s_ok else "no data",
                "pods_ready": f"{pods_ready}/{len(self.pods)}" if self.k8s_ok else "no data",
                "rps": total_rps if self.tf_ok else None,
                "response_ms": round(self.probe_ms, 1) if (self.probe_ok and self.probe_ms is not None) else None,
                "errors_1m": len(self.error_times),
            },
            "nodes": nodes_out,
            "hpa": self.hpa,
            "graphs": list(self.history),
            "demo_load": {
                "active": load_active,
                "preset": self.load_preset,
                "seconds_left": left,
                "rps_sent": load_rps,
                "failed": self.load_failed,
                "max_concurrency": self.cfg.max_concurrency,
            },
            "system_log": list(self.sys_log),
            "user_activity": {
                "visitors": len(self.seen_visitors),
                "predictions": self.pred_count,
                "last_class": self.last_class,
                "lines": list(self.user_log),
            },
            "classifier_port": self.cfg.cls_port,
        }


async def run_collectors(state: LiteState) -> None:
    cfg = state.cfg
    headers = {"Authorization": f"Bearer {cfg.k8s_token}"}
    ns = cfg.namespace
    lbl = f"app={cfg.target_label}"
    tick_i = 0

    async with httpx.AsyncClient(base_url=cfg.k8s_api_url, verify=cfg.k8s_verify_ssl, timeout=4.0) as k8s, \
            httpx.AsyncClient(timeout=3.0) as probe_cli:
        while True:
            t0 = time.monotonic()
            # 1. Every 2 s: K8s nodes, pods, HPA, events + real Service probe
            try:
                nr, pr, hr, er = await asyncio.gather(
                    k8s.get("/api/v1/nodes", headers=headers),
                    k8s.get(f"/api/v1/namespaces/{ns}/pods", params={"labelSelector": lbl}, headers=headers),
                    k8s.get(f"/apis/autoscaling/v2/namespaces/{ns}/horizontalpodautoscalers", headers=headers),
                    k8s.get(f"/api/v1/namespaces/{ns}/events", headers=headers),
                )
                if nr.status_code == 200 and pr.status_code == 200:
                    h_items = hr.json().get("items", []) if hr.status_code == 200 else []
                    e_items = er.json().get("items", []) if er.status_code == 200 else []
                    state.apply_k8s_snapshot(nr.json().get("items", []), pr.json().get("items", []), h_items, e_items)
                else:
                    raise RuntimeError(f"HTTP {nr.status_code}/{pr.status_code}")
            except Exception:
                if state._seen_k8s is not False:
                    state.add_sys("ISSUE", "Cannot reach the Kubernetes API")
                state.k8s_ok = False
                state._seen_k8s = False

            p_t0 = time.perf_counter()
            try:
                p_resp = await probe_cli.post(cfg.predict_url, content=state.payloads[0], headers={"Content-Type": "application/json"})
                lat = (time.perf_counter() - p_t0) * 1000.0
                ok = p_resp.status_code == 200
                state.probe_ok = ok
                state.probe_ms = lat if ok else None
                if not ok:
                    state.add_error()
                if state._seen_probe is True and not ok:
                    state.add_sys("ISSUE", "The service is not answering")
                elif state._seen_probe is False and ok:
                    state.add_sys("OK", "The service is answering again")
                state._seen_probe = ok
            except Exception:
                state.probe_ok = False
                state.probe_ms = None
                state.add_error()
                if state._seen_probe is True:
                    state.add_sys("ISSUE", "The service is not answering")
                state._seen_probe = False

            # 2. Every 5 s (roughly every 2-3 cycles): TF Serving per-pod hit counters
            if tick_i % 2 == 0 and state.pods:
                running_names = [p["name"] for p in state.pods if p["state"] == "Running"]
                if running_names:
                    resps = await asyncio.gather(
                        *[k8s.get(f"/api/v1/namespaces/{ns}/pods/{pn}:8501/proxy/monitoring/prometheus", headers=headers) for pn in running_names],
                        return_exceptions=True,
                    )
                    counts: Dict[str, Optional[int]] = {}
                    for pn, resp in zip(running_names, resps):
                        if isinstance(resp, httpx.Response) and resp.status_code == 200:
                            ok_sum = sum(int(float(v)) for lbls, v in _TF_OK_RE.findall(resp.text) if 'status="OK"' in lbls)
                            counts[pn] = ok_sum
                    if counts:
                        state.apply_tf_counters(counts)
                    else:
                        state.tf_ok = False

            # 3. Every ~15 s (every 7 cycles): metrics-server pod CPU %
            if tick_i % 7 == 0 and state.k8s_ok:
                try:
                    mr = await k8s.get(f"/apis/metrics.k8s.io/v1beta1/namespaces/{ns}/pods", params={"labelSelector": lbl}, headers=headers)
                    if mr.status_code == 200:
                        req_map = {p["name"]: p["req_cpu_m"] for p in state.pods}
                        for item in mr.json().get("items", []):
                            pn = item["metadata"]["name"]
                            used_m = sum(parse_cpu_millicores((c.get("usage") or {}).get("cpu")) for c in (item.get("containers") or []))
                            state.pod_cpu_pct[pn] = round((used_m / req_map.get(pn, 500.0)) * 100.0, 1)
                        state.metrics_ok = True
                        state.cpu_updated_ts = time.time()
                    else:
                        state.metrics_ok = False
                except Exception:
                    state.metrics_ok = False

            state.record_tick()
            tick_i += 1
            await asyncio.sleep(max(0.2, 2.0 - (time.monotonic() - t0)))


async def run_demo_load(state: LiteState, preset: str, concurrency: int) -> None:
    cfg = state.cfg
    state.load_preset = preset.capitalize()
    state.load_start_ts = time.time()
    state.load_sent = 0
    state.load_failed = 0
    state.load_recent.clear()
    state.load_stop_ev.clear()
    state.add_sys("INFO", f"Demo load started: {state.load_preset} ({concurrency} users, 60 s)")

    end_t = time.monotonic() + cfg.load_duration_sec
    hdrs = {"Content-Type": "application/json"}

    async def worker(client: httpx.AsyncClient) -> None:
        while not state.load_stop_ev.is_set() and time.monotonic() < end_t:
            body = random.choice(state.payloads)
            ok = False
            try:
                r = await client.post(cfg.predict_url, content=body, headers=hdrs)
                ok = r.status_code == 200
            except Exception:
                ok = False
            state.load_sent += 1
            if not ok:
                state.load_failed += 1
                state.add_error()
            state.load_recent.append((time.time(), ok))
            if not state.load_stop_ev.is_set():
                await asyncio.sleep(0.2)

    async def safety_watch() -> None:
        high_err_streak = 0
        while not state.load_stop_ev.is_set() and time.monotonic() < end_t:
            await asyncio.sleep(1.0)
            now = time.time()
            recent = [ok for ts, ok in state.load_recent if (now - ts) <= 10.0]
            if len(recent) >= 5:
                err_pct = (sum(1 for x in recent if not x) / len(recent)) * 100.0
                high_err_streak = high_err_streak + 1 if err_pct > 20.0 else 0
                if high_err_streak >= cfg.error_stop_sec:
                    state.add_sys("WARN", "Demo load auto-stopped (>20% errors for 10 s)")
                    state.load_stop_ev.set()
                    break

    async with httpx.AsyncClient(timeout=5.0, limits=httpx.Limits(max_connections=64)) as client:
        tasks = [asyncio.create_task(worker(client)) for _ in range(concurrency)]
        watch = asyncio.create_task(safety_watch())
        try:
            await asyncio.gather(*tasks, return_exceptions=True)
        finally:
            state.load_stop_ev.set()
            watch.cancel()
            await asyncio.gather(watch, return_exceptions=True)
            state.add_sys("INFO", f"Demo load stopped ({state.load_sent} sent, {state.load_failed} failed)")


class LoadStartReq(BaseModel):
    preset: str


def build_dashboard_app(state: LiteState) -> FastAPI:
    app = FastAPI(title="Simple Live Dashboard", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")

    @app.get("/")
    async def index():
        return FileResponse(os.path.join(BASE_DIR, "static", "index.html"))

    @app.get("/api/state")
    async def get_state():
        return JSONResponse(state.snapshot())

    @app.post("/api/load/start")
    async def start_load(body: LoadStartReq):
        p = body.preset.strip().lower()
        if p not in PRESETS:
            raise HTTPException(status_code=422, detail="preset must be light, medium, or heavy")
        if state.load_task and not state.load_task.done():
            raise HTTPException(status_code=409, detail="Demo load already running")
        conc = min(state.cfg.max_concurrency, PRESETS[p])
        state.load_task = asyncio.create_task(run_demo_load(state, p, conc))
        return {"started": True, "preset": p, "concurrency": conc}

    @app.post("/api/load/stop")
    async def stop_load():
        state.load_stop_ev.set()
        if state.load_task and not state.load_task.done():
            await asyncio.wait_for(asyncio.shield(state.load_task), timeout=3.0)
        return {"stopped": True}

    @app.get("/api/health")
    async def health():
        color, msg = state.compute_health()
        return {"status": color, "message": msg, "k8s_ok": state.k8s_ok}

    return app


def build_classifier_app(state: LiteState) -> FastAPI:
    app = FastAPI(title="Visitor Image Classifier", docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/")
    async def page(request: Request):
        ip = request.client.host if request.client else "unknown"
        state.log_visitor(state.visitor_id(ip), "open", f"Visitor {state.visitor_id(ip)} opened the classifier page")
        return FileResponse(os.path.join(BASE_DIR, "classifier_page", "index.html"))

    @app.post("/classify")
    async def classify(request: Request, file: UploadFile = File(...)):
        ip = request.client.host if request.client else "unknown"
        vid = state.visitor_id(ip)
        now = time.time()
        q = state.rate_buckets[vid]
        while q and (now - q[0]) > 60.0:
            q.popleft()
        if len(q) >= state.cfg.cls_rate_rpm:
            state.log_visitor(vid, "reject", f"Visitor {vid}: rate limit reached")
            raise HTTPException(status_code=429, detail="Too many requests; wait a minute.")
        q.append(now)

        raw = await file.read()
        if len(raw) > 5 * 1024 * 1024:
            state.log_visitor(vid, "reject", f"Visitor {vid}: upload rejected (over 5 MB)")
            raise HTTPException(status_code=413, detail="Image exceeds 5 MB limit")

        try:
            img = Image.open(io.BytesIO(raw))
            img.verify()
            fmt = (img.format or "").upper()
            if fmt not in ("JPEG", "PNG"):
                raise ValueError("Only JPEG and PNG images are allowed")
        except Exception:
            state.log_visitor(vid, "reject", f"Visitor {vid}: upload rejected (not an image)")
            raise HTTPException(status_code=400, detail="Invalid or unsupported image file (JPEG/PNG only)")

        kb = max(1, round(len(raw) / 1024))
        state.log_visitor(vid, "upload", f"Visitor {vid} uploaded a {fmt} ({kb} KB)")

        payload = {"signature_name": "serving_default", "instances": [{"b64": base64.b64encode(raw).decode("ascii")}]}
        t0 = time.perf_counter()
        try:
            async with httpx.AsyncClient(timeout=6.0) as client:
                r = await client.post(state.cfg.predict_url, json=payload)
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 1)
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}")
            scores = [float(x) for x in r.json()["predictions"][0]]
        except Exception:
            state.add_error()
            state.log_visitor(vid, "fail", f"Visitor {vid}: service did not answer")
            raise HTTPException(status_code=502, detail="Model service unavailable")

        best_i = max(range(len(scores)), key=lambda i: scores[i])
        pred_cls = SCENE_CLASSES[best_i]
        conf_pct = round(scores[best_i] * 100.0, 1)
        state.pred_count += 1
        state.last_class = pred_cls
        state.last_visitor_pred_ts = time.time()
        if len(state.pods) == 1:
            state.pod_last_hit_ts[state.pods[0]["name"]] = state.last_visitor_pred_ts
        state.log_visitor(vid, "result", f"Visitor {vid} got: {pred_cls}, {conf_pct}% confident, {round(lat_ms)} ms")
        return {
            "predicted_class": pred_cls,
            "confidence_pct": conf_pct,
            "latency_ms": lat_ms,
            "scores": {SCENE_CLASSES[i]: round(scores[i] * 100.0, 2) for i in range(len(SCENE_CLASSES))},
        }

    return app


async def serve_both() -> None:
    cfg = Settings()
    state = LiteState(cfg)
    dash_srv = uvicorn.Server(uvicorn.Config(build_dashboard_app(state), host="127.0.0.1", port=cfg.dash_port, log_level="warning"))
    cls_srv = uvicorn.Server(uvicorn.Config(build_classifier_app(state), host=cfg.try_bind, port=cfg.cls_port, log_level="warning"))
    print(f"Simple Dashboard : http://127.0.0.1:{cfg.dash_port}")
    print(f"Classifier Page  : http://{cfg.try_bind}:{cfg.cls_port}")
    tasks = [dash_srv.serve(), cls_srv.serve()]
    if cfg.enable_collectors:
        tasks.append(run_collectors(state))
    await asyncio.gather(*tasks)


if __name__ == "__main__":
    try:
        asyncio.run(serve_both())
    except KeyboardInterrupt:
        sys.exit(0)
