"""Normalized in-memory cluster state and 24-hour downsampled SQLite history."""

import json
import os
import sqlite3
import threading
import time
from collections import deque
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

from dashboard.backend.allocation import (
    compute_node_allocations,
    compute_pod_spec_resources,
    mask_ip,
    mask_ips_in_text,
    parse_cpu_millicores,
    parse_memory_mib,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _compute_pod_state_badge(pod_obj: Dict[str, Any], ready: bool) -> str:
    """Derives explicit UI state badge from Kubernetes pod lifecycle fields."""
    meta = pod_obj.get("metadata", {})
    if meta.get("deletionTimestamp"):
        return "Terminating"
    status = pod_obj.get("status", {})
    phase = status.get("phase", "Unknown")
    if phase == "Failed":
        return "Failed"
    for cs in (status.get("containerStatuses") or []):
        waiting = (cs.get("state") or {}).get("waiting") or {}
        reason = waiting.get("reason", "")
        if reason in ("ContainerCreating", "PodInitializing"):
            return "ContainerCreating"
        if "Err" in reason or "BackOff" in reason:
            return "Failed"
    for cs in (status.get("initContainerStatuses") or []):
        waiting = (cs.get("state") or {}).get("waiting") or {}
        if waiting.get("reason") in ("ContainerCreating", "PodInitializing"):
            return "ContainerCreating"
    if phase == "Pending":
        return "Pending"
    if phase == "Running":
        return "Ready" if ready else "Running"
    return phase


class SourceHealth:
    """Tracks freshness, expected/observed intervals, and disconnect state per source."""

    def __init__(self, name: str, expected_interval_sec: float, resolution_label: str):
        self.name = name
        self.expected_interval_sec = expected_interval_sec
        self.resolution_label = resolution_label
        self.last_success_ts: Optional[float] = None
        self.last_attempt_ts: Optional[float] = None
        self.last_source_ts: Optional[str] = None
        self.observed_interval_sec: Optional[float] = None
        self.consecutive_errors: int = 0
        self.last_error: Optional[str] = None

    def record_success(self, source_ts: Optional[str] = None, observed_interval_sec: Optional[float] = None):
        now = time.time()
        if observed_interval_sec is not None:
            self.observed_interval_sec = round(float(observed_interval_sec), 2)
        elif self.last_success_ts is not None and self.expected_interval_sec > 0:
            self.observed_interval_sec = round(now - self.last_success_ts, 2)

        self.last_attempt_ts = now
        self.last_success_ts = now
        self.last_source_ts = source_ts or utc_now_iso()
        self.consecutive_errors = 0
        self.last_error = None

    def record_error(self, err_msg: str):
        self.last_attempt_ts = time.time()
        self.consecutive_errors += 1
        self.last_error = err_msg[:240]

    def to_dict(self, now: Optional[float] = None) -> Dict[str, Any]:
        now = now or time.time()
        age_sec = round(now - self.last_success_ts, 2) if self.last_success_ts else None

        if self.last_success_ts is None:
            status = "disconnected" if self.consecutive_errors > 0 else "initializing"
        elif self.consecutive_errors >= 2:
            status = "disconnected"
        elif self.expected_interval_sec > 0 and age_sec is not None and age_sec > (2.0 * self.expected_interval_sec):
            status = "stale"
        else:
            status = "ok"

        return {
            "name": self.name,
            "status": status,
            "resolution": self.resolution_label,
            "expected_interval_sec": self.expected_interval_sec,
            "observed_interval_sec": self.observed_interval_sec,
            "last_success_ts": self.last_success_ts,
            "last_source_ts": self.last_source_ts,
            "age_sec": age_sec,
            "consecutive_errors": self.consecutive_errors,
            "last_error": self.last_error,
        }


class SQLiteHistoryStore:
    """Thread-safe SQLite storage with 24h retention and 60s downsampling past 1h."""

    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.execute("PRAGMA journal_mode=WAL;")
        self._conn.execute("PRAGMA synchronous=NORMAL;")
        self._init_schema()

    def _init_schema(self):
        with self._lock:
            self._conn.executescript("""
                CREATE TABLE IF NOT EXISTS metrics_history (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    source_ts TEXT,
                    metric TEXT NOT NULL,
                    labels TEXT DEFAULT '{}',
                    value REAL NOT NULL,
                    resolution_sec INTEGER DEFAULT 1
                );
                CREATE INDEX IF NOT EXISTS idx_metrics_metric_ts ON metrics_history(metric, ts);

                CREATE TABLE IF NOT EXISTS events_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    source_ts TEXT,
                    source TEXT NOT NULL,
                    event_type TEXT NOT NULL,
                    reason TEXT,
                    object_ref TEXT,
                    message TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_events_ts ON events_log(ts);
            """)
            self._conn.commit()

    def insert_metrics(self, rows: List[tuple]):
        """Batch inserts (ts, source_ts, metric, labels_json, value, resolution_sec)."""
        if not rows:
            return
        with self._lock:
            self._conn.executemany(
                "INSERT INTO metrics_history (ts, source_ts, metric, labels, value, resolution_sec) VALUES (?, ?, ?, ?, ?, ?)",
                rows,
            )
            self._conn.commit()

    def insert_event(self, ts: float, source_ts: str, source: str, event_type: str, reason: str, object_ref: str, message: str):
        with self._lock:
            self._conn.execute(
                "INSERT INTO events_log (ts, source_ts, source, event_type, reason, object_ref, message) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (ts, source_ts, source, event_type, reason, object_ref, message),
            )
            self._conn.commit()

    def query_history(self, metric: Optional[str] = None, window_sec: int = 900) -> List[Dict[str, Any]]:
        cutoff = time.time() - window_sec
        with self._lock:
            if metric:
                cur = self._conn.execute(
                    "SELECT ts, source_ts, metric, labels, value, resolution_sec FROM metrics_history WHERE metric = ? AND ts >= ? ORDER BY ts ASC",
                    (metric, cutoff),
                )
            else:
                cur = self._conn.execute(
                    "SELECT ts, source_ts, metric, labels, value, resolution_sec FROM metrics_history WHERE ts >= ? ORDER BY ts ASC",
                    (cutoff,),
                )
            rows = cur.fetchall()
        return [
            {
                "ts": r[0],
                "source_ts": r[1],
                "metric": r[2],
                "labels": json.loads(r[3]) if r[3] else {},
                "value": r[4],
                "resolution_sec": r[5],
            }
            for r in rows
        ]

    def query_events(self, limit: int = 100) -> List[Dict[str, Any]]:
        with self._lock:
            cur = self._conn.execute(
                "SELECT ts, source_ts, source, event_type, reason, object_ref, message FROM events_log ORDER BY id DESC LIMIT ?",
                (limit,),
            )
            rows = cur.fetchall()
        return [
            {
                "ts": r[0],
                "source_ts": r[1],
                "source": r[2],
                "type": r[3],
                "reason": r[4],
                "object_ref": r[5],
                "message": r[6],
            }
            for r in rows
        ]

    def maintain_retention_and_downsample(self, now: Optional[float] = None):
        """Keeps 24h retention and downsamples fine-grained (>1h old, res<60) into 60s averages."""
        now = now or time.time()
        retention_cutoff = now - 86400.0
        downsample_cutoff = now - 3600.0

        with self._lock:
            self._conn.execute("DELETE FROM metrics_history WHERE ts < ?", (retention_cutoff,))
            self._conn.execute("DELETE FROM events_log WHERE ts < ?", (retention_cutoff,))

            # Downsample high-res rows older than 1 hour into 60s buckets
            cur = self._conn.execute(
                """
                SELECT CAST(ts / 60 AS INTEGER) * 60 AS bucket_ts, metric, labels, AVG(value)
                FROM metrics_history
                WHERE ts < ? AND resolution_sec < 60
                GROUP BY bucket_ts, metric, labels
                """,
                (downsample_cutoff,),
            )
            agg_rows = cur.fetchall()
            if agg_rows:
                self._conn.execute(
                    "DELETE FROM metrics_history WHERE ts < ? AND resolution_sec < 60",
                    (downsample_cutoff,),
                )
                insert_rows = [
                    (float(b_ts), datetime.fromtimestamp(b_ts, tz=timezone.utc).isoformat(), m, lbl, round(float(val), 4), 60)
                    for b_ts, m, lbl, val in agg_rows
                ]
                self._conn.executemany(
                    "INSERT INTO metrics_history (ts, source_ts, metric, labels, value, resolution_sec) VALUES (?, ?, ?, ?, ?, ?)",
                    insert_rows,
                )
            self._conn.commit()

    def close(self):
        with self._lock:
            self._conn.close()


class StateStore:
    """Normalized in-memory cluster state updated by background collectors."""

    def __init__(
        self,
        history_store: Optional[SQLiteHistoryStore] = None,
        metrics_interval_sec: float = 15.0,
        tf_serving_interval_sec: float = 5.0,
        probe_interval_sec: float = 1.0,
        target_app_label: str = "classifier-serving",
    ):
        self._lock = threading.Lock()
        self.history = history_store
        self.target_app_label = target_app_label

        self.sources: Dict[str, SourceHealth] = {
            "k8s_watch": SourceHealth("k8s_watch", expected_interval_sec=30.0, resolution_label="real-time stream"),
            "metrics_server": SourceHealth("metrics_server", expected_interval_sec=metrics_interval_sec, resolution_label=f"~{int(metrics_interval_sec)}s poll"),
            "tf_serving_proxy": SourceHealth("tf_serving_proxy", expected_interval_sec=tf_serving_interval_sec, resolution_label=f"{int(tf_serving_interval_sec)}s poll"),
            "synthetic_probe": SourceHealth("synthetic_probe", expected_interval_sec=probe_interval_sec, resolution_label=f"{int(probe_interval_sec)}s probe"),
        }

        # Raw Kubernetes objects keyed by name
        self.nodes: Dict[str, Dict[str, Any]] = {}
        self.pods: Dict[str, Dict[str, Any]] = {}
        self.deployments: Dict[str, Dict[str, Any]] = {}
        self.replicasets: Dict[str, Dict[str, Any]] = {}
        self.hpas: Dict[str, Dict[str, Any]] = {}
        self.services: Dict[str, Dict[str, Any]] = {}
        self.endpoints: Dict[str, Dict[str, Any]] = {}

        # Metrics-server snapshots
        self.node_metrics: Dict[str, Dict[str, Any]] = {}
        self.pod_metrics: Dict[str, Dict[str, Any]] = {}

        # TF Serving pod proxy telemetry
        self.tf_serving_pods: Dict[str, Dict[str, Any]] = {}
        self._last_tf_counts: Dict[str, tuple] = {}

        # Synthetic probe latest + rolling window
        self.probe_latest: Dict[str, Any] = {
            "status": "initializing",
            "up": None,
            "latency_ms": None,
            "status_code": None,
            "error": None,
            "timestamp": None,
        }
        self._seen_k8s_events: Deque[str] = deque(maxlen=500)
        self.recent_events: Deque[Dict[str, Any]] = deque(maxlen=200)

    def _target_bucket(self, kind: str) -> Dict[str, Dict[str, Any]]:
        mapping = {
            "nodes": self.nodes,
            "pods": self.pods,
            "deployments": self.deployments,
            "replicasets": self.replicasets,
            "horizontalpodautoscalers": self.hpas,
            "services": self.services,
            "endpoints": self.endpoints,
        }
        return mapping[kind]

    def apply_k8s_list(self, kind: str, items: List[Dict[str, Any]], source_ts: Optional[str] = None):
        now_iso = source_ts or utc_now_iso()
        with self._lock:
            if kind == "events":
                for ev in items:
                    self._ingest_k8s_event(ev)
            else:
                bucket = self._target_bucket(kind)
                bucket.clear()
                for obj in items:
                    name = obj.get("metadata", {}).get("name")
                    if name:
                        bucket[name] = obj
            self.sources["k8s_watch"].record_success(source_ts=now_iso)

    def apply_k8s_watch_event(self, kind: str, event_type: str, obj: Dict[str, Any], source_ts: Optional[str] = None):
        now_iso = source_ts or utc_now_iso()
        name = obj.get("metadata", {}).get("name")
        if not name:
            return
        with self._lock:
            if kind == "events":
                if event_type in ("ADDED", "MODIFIED"):
                    self._ingest_k8s_event(obj)
            else:
                bucket = self._target_bucket(kind)
                if event_type == "DELETED":
                    bucket.pop(name, None)
                    if kind == "pods":
                        self.tf_serving_pods.pop(name, None)
                        self.pod_metrics.pop(name, None)
                else:
                    bucket[name] = obj
            self.sources["k8s_watch"].record_success(source_ts=now_iso)

    def _ingest_k8s_event(self, ev: Dict[str, Any]):
        meta = ev.get("metadata", {})
        uid = meta.get("uid") or meta.get("name")
        rv = meta.get("resourceVersion", "")
        key = f"{uid}:{rv}"
        if key in self._seen_k8s_events:
            return
        self._seen_k8s_events.append(key)

        involved = ev.get("involvedObject", {})
        obj_ref = f"{involved.get('kind', '')}/{involved.get('name', '')}"
        src_ts = ev.get("lastTimestamp") or ev.get("eventTime") or meta.get("creationTimestamp") or utc_now_iso()
        rec = {
            "ts": time.time(),
            "source_ts": src_ts,
            "source": "k8s",
            "type": ev.get("type", "Normal"),
            "reason": ev.get("reason", ""),
            "object_ref": obj_ref,
            "message": ev.get("message", ""),
        }
        self.recent_events.appendleft(rec)
        if self.history:
            self.history.insert_event(
                rec["ts"], rec["source_ts"], rec["source"], rec["type"],
                rec["reason"], rec["object_ref"], rec["message"],
            )

    def record_internal_event(self, source: str, event_type: str, reason: str, object_ref: str, message: str):
        now = time.time()
        now_iso = utc_now_iso()
        rec = {
            "ts": now,
            "source_ts": now_iso,
            "source": source,
            "type": event_type,
            "reason": reason,
            "object_ref": object_ref,
            "message": message,
        }
        with self._lock:
            self.recent_events.appendleft(rec)
        if self.history:
            self.history.insert_event(now, now_iso, source, event_type, reason, object_ref, message)

    def update_metrics(
        self,
        node_items: List[Dict[str, Any]],
        pod_items: List[Dict[str, Any]],
        observed_interval: Optional[float] = None,
    ):
        now = time.time()
        latest_ts = None
        history_rows = []

        with self._lock:
            self.node_metrics.clear()
            for item in node_items:
                n_name = item.get("metadata", {}).get("name")
                usage = item.get("usage", {})
                ts_str = item.get("timestamp")
                if ts_str:
                    latest_ts = ts_str
                if n_name:
                    self.node_metrics[n_name] = {
                        "cpu": usage.get("cpu"),
                        "memory": usage.get("memory"),
                        "timestamp": ts_str,
                        "window": item.get("window"),
                    }
                    lbl = json.dumps({"node": n_name})
                    history_rows.append((now, ts_str or utc_now_iso(), "node_cpu_m", lbl, parse_cpu_millicores(usage.get("cpu")), 15))
                    history_rows.append((now, ts_str or utc_now_iso(), "node_mem_mib", lbl, parse_memory_mib(usage.get("memory")), 15))

            self.pod_metrics.clear()
            for item in pod_items:
                p_name = item.get("metadata", {}).get("name")
                ts_str = item.get("timestamp")
                if ts_str and not latest_ts:
                    latest_ts = ts_str
                containers = item.get("containers", []) or []
                cpu_sum = sum(parse_cpu_millicores(c.get("usage", {}).get("cpu")) for c in containers)
                mem_sum = sum(parse_memory_mib(c.get("usage", {}).get("memory")) for c in containers)
                if p_name:
                    self.pod_metrics[p_name] = {
                        "cpu_m": round(cpu_sum, 2),
                        "mem_mib": round(mem_sum, 2),
                        "timestamp": ts_str,
                        "window": item.get("window"),
                    }
                    lbl = json.dumps({"pod": p_name})
                    history_rows.append((now, ts_str or utc_now_iso(), "pod_cpu_m", lbl, round(cpu_sum, 2), 15))
                    history_rows.append((now, ts_str or utc_now_iso(), "pod_mem_mib", lbl, round(mem_sum, 2), 15))

            self.sources["metrics_server"].record_success(source_ts=latest_ts or utc_now_iso(), observed_interval_sec=observed_interval)

        if self.history and history_rows:
            self.history.insert_metrics(history_rows)

    def update_tf_serving(self, pod_results: Dict[str, Dict[str, Any]]):
        now = time.time()
        now_iso = utc_now_iso()
        history_rows = []
        total_rps = 0.0

        with self._lock:
            # Prune removed pods
            for existing in list(self.tf_serving_pods.keys()):
                if existing not in pod_results:
                    self.tf_serving_pods.pop(existing, None)
                    self._last_tf_counts.pop(existing, None)

            for pod_name, info in pod_results.items():
                ok_count = info.get("request_count_ok")
                rps = None
                if ok_count is not None:
                    prev = self._last_tf_counts.get(pod_name)
                    if prev is not None:
                        prev_ts, prev_cnt = prev
                        dt = now - prev_ts
                        if dt > 0 and ok_count >= prev_cnt:
                            rps = round((ok_count - prev_cnt) / dt, 2)
                            total_rps += rps
                    self._last_tf_counts[pod_name] = (now, ok_count)

                info["rps"] = rps
                info["timestamp"] = now_iso
                self.tf_serving_pods[pod_name] = info

                if rps is not None:
                    history_rows.append((now, now_iso, "pod_tf_rps", json.dumps({"pod": pod_name}), rps, 5))

            history_rows.append((now, now_iso, "cluster_tf_rps", "{}", round(total_rps, 2), 5))
            if pod_results:
                self.sources["tf_serving_proxy"].record_success(source_ts=now_iso)

        if self.history and history_rows:
            self.history.insert_metrics(history_rows)

    def update_probe(self, up: bool, latency_ms: Optional[float], status_code: Optional[int], error: Optional[str]):
        now = time.time()
        now_iso = utc_now_iso()
        with self._lock:
            prev_up = self.probe_latest.get("up")
            self.probe_latest = {
                "status": "up" if up else "down",
                "up": up,
                "latency_ms": round(latency_ms, 2) if latency_ms is not None else None,
                "status_code": status_code,
                "error": error,
                "timestamp": now_iso,
            }
            if up:
                self.sources["synthetic_probe"].record_success(source_ts=now_iso)
            else:
                self.sources["synthetic_probe"].record_error(error or f"HTTP {status_code}")

        if prev_up is not None and prev_up != up:
            self.record_internal_event(
                "probe",
                "Normal" if up else "Warning",
                "ServiceRecovered" if up else "ServiceDown",
                "service/classifier-service",
                f"Synthetic probe transitioned to {'UP' if up else 'DOWN'} (HTTP {status_code})",
            )

        rows = [(now, now_iso, "probe_up", "{}", 1.0 if up else 0.0, 1)]
        if latency_ms is not None:
            rows.append((now, now_iso, "probe_latency_ms", "{}", round(latency_ms, 2), 1))

        # Record 1s replica count and node readiness samples for availability & step charts
        with self._lock:
            for d_name, d in self.deployments.items():
                d_lbl = json.dumps({"deployment": d_name})
                desired = float((d.get("spec") or {}).get("replicas", 0))
                ready_r = float((d.get("status") or {}).get("readyReplicas", 0))
                rows.append((now, now_iso, "deploy_desired_replicas", d_lbl, desired, 1))
                rows.append((now, now_iso, "deploy_ready_replicas", d_lbl, ready_r, 1))
            for n_name, n in self.nodes.items():
                n_ready = 0.0
                for cond in (n.get("status", {}).get("conditions") or []):
                    if cond.get("type") == "Ready":
                        n_ready = 1.0 if cond.get("status") == "True" else 0.0
                        break
                rows.append((now, now_iso, "node_ready", json.dumps({"node": n_name}), n_ready, 1))

        if self.history:
            self.history.insert_metrics(rows)

    def snapshot(self, mode: str = "controller") -> Dict[str, Any]:
        is_viewer = (mode == "viewer")
        now = time.time()

        with self._lock:
            nodes_alloc = compute_node_allocations(self.nodes, self.pods, self.node_metrics, mask_ips=is_viewer)

            # Normalize pods
            pods_out = []
            for p_name in sorted(self.pods.keys()):
                p = self.pods[p_name]
                meta = p.get("metadata", {})
                spec = p.get("spec", {})
                status = p.get("status", {})
                res = compute_pod_spec_resources(p)
                pm = self.pod_metrics.get(p_name, {})
                tf = self.tf_serving_pods.get(p_name, {})

                c_statuses = status.get("containerStatuses", []) or []
                ready = all(cs.get("ready", False) for cs in c_statuses) if c_statuses else False
                state_badge = _compute_pod_state_badge(p, ready)
                restarts = sum(cs.get("restartCount", 0) for cs in c_statuses)
                images = [c.get("image", "") for c in (spec.get("containers", []) or [])]
                image_tag = images[0].rsplit(":", 1)[-1] if images and ":" in images[0] else "latest"

                pod_ip = status.get("podIP")
                host_ip = status.get("hostIP")
                if is_viewer:
                    pod_ip = mask_ip(pod_ip)
                    host_ip = mask_ip(host_ip)
                    images = [mask_ips_in_text(im) for im in images]

                pods_out.append({
                    "name": p_name,
                    "namespace": meta.get("namespace", "default"),
                    "labels": meta.get("labels", {}),
                    "phase": status.get("phase", "Unknown"),
                    "state_badge": state_badge,
                    "ready": ready,
                    "restarts": restarts,
                    "node_name": spec.get("nodeName"),
                    "pod_ip": pod_ip,
                    "host_ip": host_ip,
                    "creation_timestamp": meta.get("creationTimestamp"),
                    "images": images,
                    "image_tag": image_tag,
                    "requests_cpu_m": res["requests_cpu_m"],
                    "requests_mem_mib": res["requests_mem_mib"],
                    "limits_cpu_m": res["limits_cpu_m"],
                    "limits_mem_mib": res["limits_mem_mib"],
                    "used_cpu_m": pm.get("cpu_m", 0.0),
                    "used_mem_mib": pm.get("mem_mib", 0.0),
                    "metrics_timestamp": pm.get("timestamp"),
                    "tf_serving": tf if tf else None,
                })

            # Normalize deployments
            deployments_out = []
            for d_name, d in sorted(self.deployments.items()):
                spec = d.get("spec", {})
                st = d.get("status", {})
                containers = spec.get("template", {}).get("spec", {}).get("containers", []) or []
                deployments_out.append({
                    "name": d_name,
                    "desired_replicas": spec.get("replicas", 0),
                    "current_replicas": st.get("replicas", 0),
                    "ready_replicas": st.get("readyReplicas", 0),
                    "available_replicas": st.get("availableReplicas", 0),
                    "updated_replicas": st.get("updatedReplicas", 0),
                    "image": (mask_ips_in_text(containers[0].get("image")) if is_viewer else containers[0].get("image")) if containers else None,
                })

            # Normalize replicasets
            rs_out = []
            for r_name, r in sorted(self.replicasets.items()):
                spec = r.get("spec", {})
                st = r.get("status", {})
                containers = spec.get("template", {}).get("spec", {}).get("containers", []) or []
                rs_out.append({
                    "name": r_name,
                    "desired_replicas": spec.get("replicas", 0),
                    "ready_replicas": st.get("readyReplicas", 0),
                    "revision": r.get("metadata", {}).get("annotations", {}).get("deployment.kubernetes.io/revision"),
                    "image": (mask_ips_in_text(containers[0].get("image")) if is_viewer else containers[0].get("image")) if containers else None,
                })

            # Normalize HPAs
            hpas_out = []
            for h_name, h in sorted(self.hpas.items()):
                spec = h.get("spec", {})
                st = h.get("status", {})
                current_cpu = None
                for m in st.get("currentMetrics", []) or []:
                    if m.get("type") == "Resource" and m.get("resource", {}).get("name") == "cpu":
                        current_cpu = m["resource"].get("current", {}).get("averageUtilization")
                target_cpu = None
                for m in spec.get("metrics", []) or []:
                    if m.get("type") == "Resource" and m.get("resource", {}).get("name") == "cpu":
                        target_cpu = m["resource"].get("target", {}).get("averageUtilization")
                hpas_out.append({
                    "name": h_name,
                    "min_replicas": spec.get("minReplicas", 1),
                    "max_replicas": spec.get("maxReplicas", 1),
                    "current_replicas": st.get("currentReplicas", 0),
                    "desired_replicas": st.get("desiredReplicas", 0),
                    "current_cpu_pct": current_cpu,
                    "target_cpu_pct": target_cpu,
                })

            # Normalize endpoints & services
            ep_out = []
            for e_name, e in sorted(self.endpoints.items()):
                ready_addrs = 0
                not_ready_addrs = 0
                for sub in e.get("subsets", []) or []:
                    ready_addrs += len(sub.get("addresses", []) or [])
                    not_ready_addrs += len(sub.get("notReadyAddresses", []) or [])
                ep_out.append({
                    "name": e_name,
                    "ready_addresses": ready_addrs,
                    "not_ready_addresses": not_ready_addrs,
                })

            sources_out = {k: v.to_dict(now=now) for k, v in self.sources.items()}
            total_tf_rps = round(sum((p.get("tf_serving") or {}).get("rps") or 0.0 for p in pods_out), 2)

            return {
                "generated_at": utc_now_iso(),
                "mode": mode,
                "sources": sources_out,
                "cluster_summary": {
                    "node_count": len(nodes_alloc),
                    "nodes_ready": sum(1 for n in nodes_alloc if n["ready"]),
                    "pod_count": len(pods_out),
                    "pods_ready": sum(1 for p in pods_out if p["ready"]),
                    "total_allocatable_cpu_m": round(sum(n["allocatable_cpu_m"] for n in nodes_alloc), 2),
                    "total_requests_cpu_m": round(sum(n["requests_cpu_m"] for n in nodes_alloc), 2),
                    "total_used_cpu_m": round(sum(n["used_cpu_m"] for n in nodes_alloc), 2),
                    "total_allocatable_mem_mib": round(sum(n["allocatable_mem_mib"] for n in nodes_alloc), 2),
                    "total_requests_mem_mib": round(sum(n["requests_mem_mib"] for n in nodes_alloc), 2),
                    "total_used_mem_mib": round(sum(n["used_mem_mib"] for n in nodes_alloc), 2),
                    "cluster_tf_rps": total_tf_rps,
                },
                "nodes": nodes_alloc,
                "pods": pods_out,
                "workloads": {
                    "deployments": deployments_out,
                    "replicasets": rs_out,
                    "hpas": hpas_out,
                    "endpoints": ep_out,
                },
                "probe": dict(self.probe_latest),
                "recent_events": [
                    {**ev, "message": mask_ips_in_text(ev.get("message"))}
                    for ev in list(self.recent_events)[:30]
                ] if is_viewer else list(self.recent_events)[:30],
            }
