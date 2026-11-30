"""Automated UI Scenario Verification & Headless Chrome Screenshot Capture (Phase D9B).

Renders all 5 recorded fixture scenarios + Presentation Mode (1280x720):
  1. 01_normal.png
  2. 02_scaling_up.png
  3. 03_rolling_update.png
  4. 04_node_not_ready.png
  5. 05_backend_disconnected.png
  6. 06_presentation_1280x720.png
Saves screenshots into results/dashboard/screenshots/.
"""

import copy
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import uvicorn

REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from dashboard.backend.app import create_app
from dashboard.backend.config import Settings

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")
SCREENSHOTS_DIR = os.path.join(REPO_ROOT, "results", "dashboard", "screenshots")
CHROME_EXE = r"C:\Program Files\Google\Chrome\Application\chrome.exe"


def load_fixture(name: str):
    with open(os.path.join(FIXTURES_DIR, name), "r", encoding="utf-8-sig") as f:
        return json.load(f)


def assert_offline_assets():
    """Verifies zero external CDN/network URLs in dashboard/frontend/."""
    frontend_dir = os.path.join(REPO_ROOT, "dashboard", "frontend")
    for root, _, files in os.walk(frontend_dir):
        if os.path.basename(root) == "vendor":
            continue
        for fname in files:
            if fname.endswith((".html", ".css", ".js")):
                path = os.path.join(root, fname)
                with open(path, "r", encoding="utf-8") as f:
                    txt = f.read()
                urls = re.findall(r'https?://[^\s"\')]+', txt)
                assert not urls, f"External URL found in {path}: {urls}"
    print("[Offline Audit] Verified 0 external CDN/URL references in dashboard/frontend/.")


def populate_scenario(app, scenario: str):
    store = app.state.store
    hist = app.state.history
    now = time.time()

    nodes = copy.deepcopy(load_fixture("nodes.json")["items"])
    pods = copy.deepcopy(load_fixture("pods.json")["items"])
    nm = copy.deepcopy(load_fixture("node_metrics.json")["items"])
    pm = copy.deepcopy(load_fixture("pod_metrics.json")["items"])

    # Clear buckets cleanly
    store.nodes.clear()
    store.pods.clear()
    store.deployments.clear()
    store.replicasets.clear()
    store.hpas.clear()
    store.recent_events.clear()

    # Seed baseline history points (last 180 seconds, 5s intervals)
    hist_rows = []
    for i in range(36):
        t = now - (35 - i) * 5
        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))
        lat = 18.0 + (i % 5) * 2.5
        up = 1.0
        reps = 1.0

        if scenario == "scaling_up" and i > 20:
            reps = 4.0 if i > 26 else 2.0
            lat = 92.0 if i < 26 else 24.0
        elif scenario == "node_not_ready" and i > 26:
            up = 0.0
            lat = 210.0
        elif scenario == "backend_disconnected" and 18 <= i <= 26:
            # Explicit gap (skip rows to test uninterpolated gap rendering)
            continue

        hist_rows.append((t, iso, "probe_up", "{}", up, 1))
        hist_rows.append((t, iso, "probe_latency_ms", "{}", lat, 1))
        hist_rows.append((t, iso, "deploy_desired_replicas", '{"deployment": "classifier-deployment"}', 4.0 if scenario == "scaling_up" and i > 20 else reps, 1))
        hist_rows.append((t, iso, "deploy_ready_replicas", '{"deployment": "classifier-deployment"}', reps, 1))
        for n in nodes:
            n_name = n["metadata"]["name"]
            nr = 0.0 if (scenario == "node_not_ready" and n_name == "k3s-worker-3" and i > 26) else 1.0
            hist_rows.append((t, iso, "node_ready", json.dumps({"node": n_name}), nr, 1))
            hist_rows.append((t, iso, "node_cpu_m", json.dumps({"node": n_name}), 350.0 if "worker" in n_name else 80.0, 15))
            hist_rows.append((t, iso, "node_mem_mib", json.dumps({"node": n_name}), 650.0, 15))
        hist_rows.append((t, iso, "pod_cpu_m", json.dumps({"pod": pods[0]["metadata"]["name"]}), 420.0 if scenario == "scaling_up" else 65.0, 15))
        hist_rows.append((t, iso, "pod_tf_rps", json.dumps({"pod": pods[0]["metadata"]["name"]}), 45.0 if scenario == "scaling_up" else 12.0, 5))

    hist.insert_metrics(hist_rows)

    # Apply Scenario-Specific Objects
    if scenario == "node_not_ready":
        for n in nodes:
            if n["metadata"]["name"] == "k3s-worker-3":
                for c in n["status"]["conditions"]:
                    if c["type"] == "Ready":
                        c["status"] = "False"

    store.apply_k8s_list("nodes", nodes)
    store.update_metrics(nm, pm, observed_interval=15.0)

    base_pod = pods[0]
    base_name = base_pod["metadata"]["name"]

    if scenario == "normal":
        store.apply_k8s_list("pods", pods)
        store.apply_k8s_list("deployments", [{
            "metadata": {"name": "classifier-deployment"},
            "spec": {"replicas": 1, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v1"}]}}},
            "status": {"replicas": 1, "readyReplicas": 1, "availableReplicas": 1, "updatedReplicas": 1},
        }])
        store.apply_k8s_list("replicasets", [{
            "metadata": {"name": "classifier-deployment-5c7b78d4c6", "annotations": {"deployment.kubernetes.io/revision": "1"}},
            "spec": {"replicas": 1, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v1"}]}}},
            "status": {"readyReplicas": 1},
        }])
        store.update_tf_serving({base_name: {"model_version": "1", "model_state": "AVAILABLE", "request_count_ok": 32100, "request_count_err": 0}})
        store.update_probe(True, 18.4, 200, None)
        store.record_internal_event("k8s", "Normal", "Scheduled", f"Pod/{base_name}", "Successfully assigned default pod to k3s-worker-2")

    elif scenario == "scaling_up":
        p2 = copy.deepcopy(base_pod)
        p2["metadata"]["name"] = "classifier-deployment-5c7b78d4c6-hpa02"
        p2["spec"]["nodeName"] = "k3s-worker-1"
        p2["status"]["containerStatuses"][0]["ready"] = False

        p3 = copy.deepcopy(base_pod)
        p3["metadata"]["name"] = "classifier-deployment-5c7b78d4c6-hpa03"
        p3["spec"]["nodeName"] = "k3s-worker-3"
        p3["status"]["phase"] = "Pending"
        p3["status"]["containerStatuses"][0]["ready"] = False
        p3["status"]["containerStatuses"][0]["state"] = {"waiting": {"reason": "ContainerCreating"}}

        p4 = copy.deepcopy(base_pod)
        p4["metadata"]["name"] = "classifier-deployment-5c7b78d4c6-hpa04"
        p4["spec"]["nodeName"] = None
        p4["status"]["phase"] = "Pending"
        p4["status"]["containerStatuses"] = []

        store.apply_k8s_list("pods", [base_pod, p2, p3, p4])
        store.apply_k8s_list("deployments", [{
            "metadata": {"name": "classifier-deployment"},
            "spec": {"replicas": 4, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v1"}]}}},
            "status": {"replicas": 4, "readyReplicas": 1, "availableReplicas": 1, "updatedReplicas": 4},
        }])
        store.apply_k8s_list("horizontalpodautoscalers", [{
            "metadata": {"name": "classifier-hpa"},
            "spec": {"minReplicas": 1, "maxReplicas": 5, "metrics": [{"type": "Resource", "resource": {"name": "cpu", "target": {"averageUtilization": 50}}}]},
            "status": {"currentReplicas": 1, "desiredReplicas": 4, "currentMetrics": [{"type": "Resource", "resource": {"name": "cpu", "current": {"averageUtilization": 165}}}]},
        }])
        store.update_tf_serving({base_name: {"model_version": "1", "model_state": "AVAILABLE", "request_count_ok": 45000, "request_count_err": 0}})
        store.update_probe(True, 64.2, 200, None)
        store.record_internal_event("k8s", "Normal", "SuccessfulRescale", "HorizontalPodAutoscaler/classifier-hpa", "New size: 4; reason: cpu resource utilization (percentage of request) above target")
        store.record_internal_event("k8s", "Normal", "ScalingReplicaSet", "Deployment/classifier-deployment", "Scaled up replica set classifier-deployment-5c7b78d4c6 to 4 from 1")

    elif scenario == "rolling_update":
        p_term = copy.deepcopy(base_pod)
        p_term["metadata"]["deletionTimestamp"] = "2026-11-30T05:45:00Z"

        p_new1 = copy.deepcopy(base_pod)
        p_new1["metadata"]["name"] = "classifier-deployment-7ab89d11aa-v2p01"
        p_new1["spec"]["nodeName"] = "k3s-worker-1"
        p_new1["spec"]["containers"][0]["image"] = "10.13.130.175:5000/classifier-serving:v2"

        p_new2 = copy.deepcopy(base_pod)
        p_new2["metadata"]["name"] = "classifier-deployment-7ab89d11aa-v2p02"
        p_new2["spec"]["nodeName"] = "k3s-worker-3"
        p_new2["spec"]["containers"][0]["image"] = "10.13.130.175:5000/classifier-serving:v2"
        p_new2["status"]["containerStatuses"][0]["ready"] = False

        store.apply_k8s_list("pods", [p_term, p_new1, p_new2])
        store.apply_k8s_list("deployments", [{
            "metadata": {"name": "classifier-deployment"},
            "spec": {"replicas": 3, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v2"}]}}},
            "status": {"replicas": 4, "readyReplicas": 2, "availableReplicas": 2, "updatedReplicas": 2},
        }])
        store.apply_k8s_list("replicasets", [
            {
                "metadata": {"name": "classifier-deployment-5c7b78d4c6", "annotations": {"deployment.kubernetes.io/revision": "1"}},
                "spec": {"replicas": 1, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v1"}]}}},
                "status": {"readyReplicas": 1},
            },
            {
                "metadata": {"name": "classifier-deployment-7ab89d11aa", "annotations": {"deployment.kubernetes.io/revision": "2"}},
                "spec": {"replicas": 2, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v2"}]}}},
                "status": {"readyReplicas": 1},
            },
        ])
        store.update_tf_serving({
            base_name: {"model_version": "1", "model_state": "AVAILABLE", "request_count_ok": 12000, "request_count_err": 0},
            "classifier-deployment-7ab89d11aa-v2p01": {"model_version": "2", "model_state": "AVAILABLE", "request_count_ok": 4500, "request_count_err": 0},
        })
        store.update_probe(True, 22.1, 200, None)
        store.record_internal_event("k8s", "Normal", "ScalingReplicaSet", "Deployment/classifier-deployment", "Scaled up replica set classifier-deployment-7ab89d11aa to 2")
        store.record_internal_event("k8s", "Normal", "Killing", f"Pod/{base_name}", "Stopping container tf-serving via preStop hook")

    elif scenario == "node_not_ready":
        p_fail = copy.deepcopy(base_pod)
        p_fail["metadata"]["name"] = "classifier-deployment-5c7b78d4c6-fail9"
        p_fail["spec"]["nodeName"] = "k3s-worker-3"
        p_fail["status"]["phase"] = "Failed"
        p_fail["status"]["containerStatuses"][0]["ready"] = False

        store.apply_k8s_list("pods", [base_pod, p_fail])
        store.apply_k8s_list("deployments", [{
            "metadata": {"name": "classifier-deployment"},
            "spec": {"replicas": 2, "template": {"spec": {"containers": [{"image": "10.13.130.175:5000/classifier-serving:v1"}]}}},
            "status": {"replicas": 2, "readyReplicas": 1, "availableReplicas": 1, "updatedReplicas": 2},
        }])
        store.update_probe(False, 210.5, 503, "Service Unavailable")
        store.record_internal_event("k8s", "Warning", "NodeNotReady", "Node/k3s-worker-3", "Node k3s-worker-3 status is now: NodeNotReady")

    elif scenario == "backend_disconnected":
        store.apply_k8s_list("pods", pods)
        store.update_probe(True, 19.0, 200, None)
        # Simulate API disconnect and stale metrics
        store.sources["k8s_watch"].record_error("ConnectionRefusedError on nodes")
        store.sources["k8s_watch"].record_error("ConnectionRefusedError on pods")
        store.sources["metrics_server"].record_error("ConnectTimeout")
        store.sources["metrics_server"].record_error("ConnectTimeout")
        store.sources["tf_serving_proxy"].last_success_ts = time.time() - 42.0


def capture_screenshot(url: str, out_png: str, tmpdir: str, width: int = 1440, height: int = 1280):
    os.makedirs(os.path.dirname(out_png), exist_ok=True)
    profile_dir = os.path.join(tmpdir, f"chrome_{os.path.basename(out_png)}")
    cmd = [
        CHROME_EXE,
        "--headless=new",
        "--disable-gpu",
        "--no-sandbox",
        f"--user-data-dir={profile_dir}",
        f"--window-size={width},{height}",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=2500",
        f"--screenshot={out_png}",
        url,
    ]
    subprocess.run(cmd, check=True, timeout=25, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    assert os.path.exists(out_png) and os.path.getsize(out_png) > 10000
    print(f"Captured screenshot: {out_png} ({os.path.getsize(out_png):,} bytes)", flush=True)


def main():
    assert_offline_assets()
    assert os.path.exists(CHROME_EXE), f"Chrome not found at {CHROME_EXE}"

    scenarios = [
        ("normal", "01_normal.png", 1440, 1520, "?oneshot=1"),
        ("scaling_up", "02_scaling_up.png", 1440, 1520, "?oneshot=1"),
        ("rolling_update", "03_rolling_update.png", 1440, 1520, "?oneshot=1"),
        ("node_not_ready", "04_node_not_ready.png", 1440, 1520, "?oneshot=1"),
        ("backend_disconnected", "05_backend_disconnected.png", 1440, 1520, "?oneshot=1"),
        ("scaling_up", "06_presentation_1280x720.png", 1280, 720, "?presentation=1&oneshot=1"),
    ]

    with tempfile.TemporaryDirectory() as tmpdir:
        for idx, (scen, fname, w, h, query) in enumerate(scenarios):
            db_path = os.path.join(tmpdir, f"scen_{idx}.db")
            cfg = Settings(
                mode="controller",
                k8s_api_url="https://127.0.0.1:6443",
                k8s_token="",
                k8s_verify_ssl=False,
                k8s_namespace="default",
                target_app_label="classifier-serving",
                nodeport_predict_url="http://127.0.0.1:30501/v1/models/classifier:predict",
                sqlite_path=db_path,
                metrics_interval_sec=15.0,
                tf_serving_interval_sec=5.0,
                probe_interval_sec=1.0,
                enable_collectors=False,
            )
            app = create_app(cfg)
            populate_scenario(app, scen)

            port = 8190 + idx
            server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
            t = threading.Thread(target=server.run, daemon=True)
            t.start()
            time.sleep(0.8)

            try:
                capture_screenshot(f"http://127.0.0.1:{port}/{query}", os.path.join(SCREENSHOTS_DIR, fname), tmpdir, width=w, height=h)
            finally:
                server.should_exit = True
                t.join(timeout=3.0)

    print("All 6 UI scenario screenshots captured successfully.")


if __name__ == "__main__":
    main()
