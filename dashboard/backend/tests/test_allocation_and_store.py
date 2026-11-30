import json
import os
import tempfile
import time
import unittest
from fastapi.testclient import TestClient

from dashboard.backend.allocation import (
    compute_node_allocations,
    compute_pod_spec_resources,
    mask_ip,
    parse_cpu_millicores,
    parse_memory_mib,
)
from dashboard.backend.app import create_app
from dashboard.backend.collectors.tf_serving_poller import parse_tf_prometheus_text
from dashboard.backend.config import Settings
from dashboard.backend.store import SQLiteHistoryStore, SourceHealth, StateStore

FIXTURES_DIR = os.path.join(os.path.dirname(__file__), "fixtures")


def load_fixture(name: str):
    path = os.path.join(FIXTURES_DIR, name)
    with open(path, "r", encoding="utf-8-sig") as f:
        if name.endswith(".json"):
            return json.load(f)
        return f.read()


class TestAllocationAndStore(unittest.TestCase):
    def test_quantity_parsers(self):
        self.assertEqual(parse_cpu_millicores("500m"), 500.0)
        self.assertEqual(parse_cpu_millicores("3"), 3000.0)
        self.assertEqual(parse_cpu_millicores("250000n"), 0.25)
        self.assertEqual(parse_cpu_millicores("1500u"), 1.5)
        self.assertEqual(parse_cpu_millicores(None), 0.0)

        self.assertEqual(parse_memory_mib("384Mi"), 384.0)
        self.assertEqual(parse_memory_mib("4Gi"), 4096.0)
        self.assertEqual(parse_memory_mib("4096Ki"), 4.0)
        self.assertAlmostEqual(parse_memory_mib("1048576"), 1.0, places=2)

    def test_real_cluster_fixtures_allocation(self):
        nodes_raw = load_fixture("nodes.json")["items"]
        pods_raw = load_fixture("pods.json")["items"]
        nm_raw = load_fixture("node_metrics.json")["items"]
        pm_raw = load_fixture("pod_metrics.json")["items"]

        store = StateStore(history_store=None)
        store.apply_k8s_list("nodes", nodes_raw)
        store.apply_k8s_list("pods", pods_raw)
        store.update_metrics(nm_raw, pm_raw, observed_interval=15.0)

        snap = store.snapshot(mode="controller")
        self.assertEqual(snap["cluster_summary"]["node_count"], 4)
        self.assertEqual(snap["cluster_summary"]["nodes_ready"], 4)
        self.assertGreaterEqual(snap["cluster_summary"]["pod_count"], 1)

        # Verify worker-2 (hosting classifier pod) reflects non-zero CPU/mem requests
        w2 = next(n for n in snap["nodes"] if n["name"] == "k3s-worker-2")
        self.assertEqual(w2["requests_cpu_m"], 500.0)
        self.assertEqual(w2["limits_cpu_m"], 1000.0)
        self.assertEqual(w2["requests_mem_mib"], 384.0)
        self.assertEqual(w2["limits_mem_mib"], 768.0)
        self.assertGreater(w2["used_cpu_m"], 0.0)
        self.assertEqual(w2["internal_ip"], "10.13.130.178")

    def test_terminal_pods_excluded_from_node_requests(self):
        nodes = {
            "n1": {
                "metadata": {"name": "n1"},
                "status": {"allocatable": {"cpu": "4", "memory": "4Gi"}, "conditions": [{"type": "Ready", "status": "True"}]},
            }
        }
        pods = {
            "running-pod": {
                "metadata": {"name": "running-pod"},
                "spec": {"nodeName": "n1", "containers": [{"resources": {"requests": {"cpu": "500m", "memory": "256Mi"}}}]},
                "status": {"phase": "Running"},
            },
            "succeeded-pod": {
                "metadata": {"name": "succeeded-pod"},
                "spec": {"nodeName": "n1", "containers": [{"resources": {"requests": {"cpu": "1000m", "memory": "512Mi"}}}]},
                "status": {"phase": "Succeeded"},
            },
        }
        allocs = compute_node_allocations(nodes, pods, {})
        self.assertEqual(allocs[0]["requests_cpu_m"], 500.0)
        self.assertEqual(allocs[0]["requests_mem_mib"], 256.0)
        self.assertEqual(allocs[0]["pod_count"], 1)

    def test_viewer_mode_ip_masking_and_readonly_routes(self):
        self.assertEqual(mask_ip("10.13.130.179"), "10.13.xxx.xxx")

        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "test.db")
            cfg = Settings(
                mode="viewer",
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
            app.state.store.apply_k8s_list("nodes", load_fixture("nodes.json")["items"])
            app.state.store.apply_k8s_list("pods", load_fixture("pods.json")["items"])

            # Verify zero write routes registered
            for route in app.routes:
                methods = getattr(route, "methods", set())
                self.assertTrue(methods.issubset({"GET", "HEAD", "OPTIONS"}))

            with TestClient(app) as client:
                snap = client.get("/api/snapshot").json()
                self.assertEqual(snap["mode"], "viewer")
                for n in snap["nodes"]:
                    self.assertTrue(n["internal_ip"].endswith(".xxx.xxx"))
                for p in snap["pods"]:
                    if p["pod_ip"]:
                        self.assertTrue(p["pod_ip"].endswith(".xxx.xxx"))

    def test_tf_serving_prometheus_parsing(self):
        prom_txt = load_fixture("tf_prometheus.txt")
        ok_cnt, err_cnt = parse_tf_prometheus_text(prom_txt)
        self.assertGreater(ok_cnt, 0)
        self.assertEqual(err_cnt, 0)

    def test_source_health_stale_and_disconnected(self):
        sh = SourceHealth("metrics_server", expected_interval_sec=15.0, resolution_label="~15s poll")
        self.assertEqual(sh.to_dict()["status"], "initializing")

        sh.record_success()
        now = sh.last_success_ts
        self.assertEqual(sh.to_dict(now=now + 10.0)["status"], "ok")
        self.assertEqual(sh.to_dict(now=now + 35.0)["status"], "stale")

        sh.record_error("conn refused")
        sh.record_error("conn refused")
        self.assertEqual(sh.to_dict(now=now + 40.0)["status"], "disconnected")

    def test_sqlite_retention_and_downsampling(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            db_path = os.path.join(tmpdir, "hist.db")
            hs = SQLiteHistoryStore(db_path)
            now = time.time()
            # Insert >24h old row (should be deleted), 2h old high-res rows (should downsample to 60s), and recent row
            hs.insert_metrics([
                (now - 90000, "old", "probe_latency_ms", "{}", 10.0, 1),
                (now - 7200 + 1, "2h", "probe_latency_ms", "{}", 20.0, 1),
                (now - 7200 + 2, "2h", "probe_latency_ms", "{}", 30.0, 1),
                (now - 60, "recent", "probe_latency_ms", "{}", 15.0, 1),
            ])
            hs.maintain_retention_and_downsample(now=now)

            rows = hs.query_history(metric="probe_latency_ms", window_sec=100000)
            self.assertEqual(len(rows), 2)
            resolutions = sorted(r["resolution_sec"] for r in rows)
            self.assertEqual(resolutions, [1, 60])
            downsampled = next(r for r in rows if r["resolution_sec"] == 60)
            self.assertEqual(downsampled["value"], 25.0)
            hs.close()


if __name__ == "__main__":
    unittest.main()
