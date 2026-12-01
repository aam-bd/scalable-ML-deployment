"""Unit & Fixture Verification for dashboard_lite (Section 13 Part A checks)."""

import asyncio
import io
import os
import re
import tempfile
import unittest

from fastapi.testclient import TestClient
from PIL import Image

from dashboard_lite import app as dl


def _offline_settings(tmpdir: str) -> dl.Settings:
    s = dl.Settings()
    s.enable_collectors = False
    s.load_duration_sec = 5
    s.max_concurrency = 32
    s.cls_rate_rpm = 5
    return s


class TestDashboardLite(unittest.TestCase):
    def test_offline_assets_zero_external_urls(self):
        for rel in ("static/index.html", "static/style.css", "static/app.js", "classifier_page/index.html"):
            txt = open(os.path.join(dl.BASE_DIR, rel), encoding="utf-8").read()
            urls = [u for u in re.findall(r'https?://[^\s"<>]+', txt) if not u.startswith(("http://127.0.0.1", "http://localhost", "http://${host}"))]
            self.assertEqual(urls, [], f"External URL in {rel}: {urls}")

    def test_system_log_issue_fixtures_and_health_states(self):
        st = dl.LiteState(_offline_settings(tempfile.gettempdir()))
        nodes = [
            {"metadata": {"name": "k3s-worker-1", "labels": {}}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}},
            {"metadata": {"name": "k3s-server", "labels": {"node-role.kubernetes.io/control-plane": "true"}}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}},
        ]
        pods = [
            {"metadata": {"name": "clf-abc"}, "spec": {"nodeName": "k3s-worker-1", "containers": [{"resources": {"requests": {"cpu": "500m"}}}]}, "status": {"phase": "Running", "containerStatuses": [{"ready": True, "restartCount": 0}]}},
        ]
        st.apply_k8s_snapshot(nodes, pods, [], [])
        st.probe_ok = True
        st.probe_ms = 22.0
        self.assertEqual(st.compute_health()[0], "GREEN")

        # Simulate node down, pod crash, HPA scale, and Unhealthy probe event
        nodes[0]["status"]["conditions"][0]["status"] = "False"
        pods[0]["status"]["containerStatuses"][0] = {"ready": False, "restartCount": 2, "state": {"waiting": {"reason": "CrashLoopBackOff"}}}
        hpas = [{"status": {"currentReplicas": 1, "desiredReplicas": 3}}]
        st.apply_k8s_snapshot(nodes, pods, hpas, [])
        hpas[0]["status"]["desiredReplicas"] = 4
        evs = [{"metadata": {"uid": "u1"}, "reason": "Unhealthy", "involvedObject": {"name": "clf-abc"}, "message": "Readiness failed"}]
        st.apply_k8s_snapshot(nodes, pods, hpas, evs)
        self.assertEqual(st.compute_health()[0], "RED")

        texts = [x["text"] for x in st.sys_log]
        self.assertTrue(any("Node k3s-worker-1 went down" in t for t in texts))
        self.assertTrue(any("keeps crashing" in t for t in texts))
        self.assertTrue(any("restarted (count 0 -> 2)" in t for t in texts))
        self.assertTrue(any("Autoscaler changed pods from 3 to 4" in t for t in texts))
        self.assertTrue(any("failing its health check" in t for t in texts))

    def test_classifier_validation_rate_limit_and_anonymity(self):
        cfg = _offline_settings(tempfile.gettempdir())
        cfg.predict_url = "http://127.0.0.1:1/unreachable"
        st = dl.LiteState(cfg)
        cls_app = dl.build_classifier_app(st)
        with TestClient(cls_app) as client:
            self.assertEqual(client.get("/").status_code, 200)
            # Non-image rejected 400
            r_bad = client.post("/classify", files={"file": ("secret_filename.jpg", b"not an image", "image/jpeg")})
            self.assertEqual(r_bad.status_code, 400)
            # Oversized (>5MB) rejected 413
            r_big = client.post("/classify", files={"file": ("big.jpg", b"0" * (5 * 1024 * 1024 + 10), "image/jpeg")})
            self.assertEqual(r_big.status_code, 413)
            # Valid JPEG fails upstream cleanly with 502 (predict_url unreachable) -> increments error + logs
            buf = io.BytesIO()
            Image.new("RGB", (32, 32), (10, 120, 20)).save(buf, format="JPEG")
            r_img = client.post("/classify", files={"file": ("my_private_photo.jpg", buf.getvalue(), "image/jpeg")})
            self.assertEqual(r_img.status_code, 502)
            # Rate limit kicks in cleanly after 5 requests
            for _ in range(4):
                r_rl = client.post("/classify", files={"file": ("x.jpg", b"bad", "image/jpeg")})
            self.assertEqual(r_rl.status_code, 429)

        # Ensure raw filename / IP never appears in user_log
        joined = " ".join(x["text"] for x in st.user_log)
        self.assertNotIn("secret_filename.jpg", joined)
        self.assertNotIn("my_private_photo.jpg", joined)
        self.assertNotIn("127.0.0.1", joined)

    def test_demo_load_cap_lock_stop_and_error_autostop(self):
        async def _run():
            cfg = _offline_settings(tempfile.gettempdir())
            cfg.predict_url = "http://127.0.0.1:1/unreachable"
            cfg.max_concurrency = 5
            cfg.error_stop_sec = 2
            st = dl.LiteState(cfg)
            app = dl.build_dashboard_app(st)
            with TestClient(app) as client:
                self.assertEqual(client.get("/api/state").status_code, 200)
                self.assertEqual(client.post("/api/load/start", json={"preset": "invalid"}).status_code, 422)
                r1 = client.post("/api/load/start", json={"preset": "heavy"})
                self.assertEqual(r1.status_code, 200)
                self.assertEqual(r1.json()["concurrency"], 5)  # hard-capped by max_concurrency
                self.assertEqual(client.post("/api/load/start", json={"preset": "light"}).status_code, 409)
                await asyncio.sleep(0.3)
                self.assertEqual(client.post("/api/load/stop").status_code, 200)

                # Verify >20% error rate auto-stops automatically
                client.post("/api/load/start", json={"preset": "medium"})
                for _ in range(15):
                    await asyncio.sleep(0.3)
                    if not client.get("/api/state").json()["demo_load"]["active"]:
                        break
                self.assertFalse(client.get("/api/state").json()["demo_load"]["active"])
                self.assertTrue(any("auto-stopped" in x["text"] for x in st.sys_log))

        asyncio.run(_run())

    def test_idle_probe_does_not_mark_serving_while_real_traffic_does(self):
        st = dl.LiteState(_offline_settings(tempfile.gettempdir()))
        st.apply_k8s_snapshot(
            [{"metadata": {"name": "k3s-worker-1", "labels": {}}, "status": {"conditions": [{"type": "Ready", "status": "True"}]}}],
            [{"metadata": {"name": "clf-1"}, "spec": {"nodeName": "k3s-worker-1", "containers": [{"resources": {"requests": {"cpu": "500m"}}}]}, "status": {"phase": "Running", "containerStatuses": [{"ready": True, "restartCount": 0}]}}],
            [],
            [],
        )
        st.apply_tf_counters({"clf-1": 100})
        st.apply_tf_counters({"clf-1": 102})  # idle 2s probe (~2 hits/4s) should NOT pulse serving_now
        self.assertFalse(st.snapshot()["nodes"][0]["pods"][0]["serving_now"])
        st.apply_tf_counters({"clf-1": 120})  # real traffic bursts well past idle probe
        self.assertTrue(st.snapshot()["nodes"][0]["pods"][0]["serving_now"])


if __name__ == "__main__":
    unittest.main()
