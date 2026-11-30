"""Automated tests for Phase D9D opt-in Safe Actions, Viewer Rate Limiting, and Offline Replay."""

import asyncio
import json
import os
import tempfile
import unittest

import httpx
from fastapi.testclient import TestClient

from dashboard.backend.actions import SafeActionsManager
from dashboard.backend.app import create_app
from dashboard.backend.config import Settings
from dashboard.backend.replay import ReplayStore, SessionRecorder
from dashboard.backend.store import StateStore


def _make_settings(
    tmpdir: str,
    mode: str = "controller",
    enable_safe_actions: bool = False,
    k8s_actions_token: str = "op-secret",
    viewer_rate_limit_rpm: int = 120,
) -> Settings:
    return Settings(
        mode=mode,
        k8s_api_url="https://127.0.0.1:6443",
        k8s_token="reader-secret",
        k8s_verify_ssl=False,
        k8s_namespace="default",
        target_app_label="classifier-serving",
        nodeport_predict_url="http://127.0.0.1:30501/v1/models/classifier:predict",
        sqlite_path=os.path.join(tmpdir, "test.db"),
        metrics_interval_sec=15.0,
        tf_serving_interval_sec=5.0,
        probe_interval_sec=1.0,
        enable_collectors=False,
        dashboard_controller_token="ctrl-secret",
        loadgen_runs_dir=os.path.join(tmpdir, "runs"),
        enable_safe_actions=enable_safe_actions,
        k8s_actions_token=k8s_actions_token,
        actions_audit_path=os.path.join(tmpdir, "actions_audit.jsonl"),
        viewer_rate_limit_rpm=viewer_rate_limit_rpm,
        recordings_dir=os.path.join(tmpdir, "recordings"),
    )


class TestActionsViewerAndReplay(unittest.TestCase):
    def test_actions_disabled_by_default_and_absent_in_viewer(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ctrl_default = create_app(_make_settings(tmpdir, mode="controller", enable_safe_actions=False))
            with TestClient(ctrl_default) as c:
                self.assertEqual(c.get("/api/actions/config").status_code, 404)
                self.assertEqual(c.post("/api/actions/rollout-restart").status_code, 404)
                snap = c.get("/api/snapshot").json()
                self.assertFalse(snap["actions_enabled"])

            viewer = create_app(_make_settings(tmpdir, mode="viewer", enable_safe_actions=True))
            with TestClient(viewer) as c:
                self.assertEqual(c.get("/api/actions/config").status_code, 404)
                self.assertEqual(c.post("/api/actions/scale", json={"replicas": 2}).status_code, 404)

    def test_actions_opt_in_execution_validation_and_audit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = _make_settings(tmpdir, mode="controller", enable_safe_actions=True)
            app = create_app(cfg)
            app.state.store.apply_k8s_list("pods", [{
                "metadata": {"name": "classifier-deployment-abc-111"},
                "spec": {"nodeName": "k3s-worker-1", "containers": [{"image": "repo/c:v1"}]},
                "status": {"phase": "Running", "containerStatuses": [{"ready": True}]},
            }])
            app.state.store.apply_k8s_list("horizontalpodautoscalers", [{
                "metadata": {"name": "classifier-hpa"},
                "spec": {"minReplicas": 1, "maxReplicas": 5, "metrics": []},
                "status": {"currentReplicas": 1, "desiredReplicas": 1},
            }])

            seen_k8s_calls = []

            def k8s_handler(request: httpx.Request) -> httpx.Response:
                seen_k8s_calls.append((request.method, request.url.path))
                if request.url.path.endswith("/replicasets"):
                    return httpx.Response(200, json={
                        "items": [
                            {
                                "metadata": {"annotations": {"deployment.kubernetes.io/revision": "2"}},
                                "spec": {"template": {"metadata": {"labels": {"app": "classifier-serving", "pod-template-hash": "new"}}, "spec": {"containers": [{"name": "tf-serving", "image": "repo/c:v2"}]}}},
                            },
                            {
                                "metadata": {"annotations": {"deployment.kubernetes.io/revision": "1"}},
                                "spec": {"template": {"metadata": {"labels": {"app": "classifier-serving", "pod-template-hash": "old"}}, "spec": {"containers": [{"name": "tf-serving", "image": "repo/c:v1"}]}}},
                            },
                        ]
                    })
                return httpx.Response(200, json={"status": "ok"})

            app.state.actions._transport = httpx.MockTransport(k8s_handler)

            with TestClient(app) as client:
                # Bad token rejected
                self.assertEqual(client.post("/api/actions/rollout-restart").status_code, 401)
                # Out-of-bounds scale rejected
                self.assertEqual(
                    client.post("/api/actions/scale", json={"replicas": 6}, headers={"X-Controller-Token": "ctrl-secret"}).status_code,
                    422,
                )
                # Valid scale includes HPA warning & creates dashboard action event
                r_scale = client.post(
                    "/api/actions/scale",
                    json={"replicas": 3},
                    headers={"X-Controller-Token": "ctrl-secret"},
                )
                self.assertEqual(r_scale.status_code, 200)
                self.assertIn("HPA", r_scale.json()["hpa_warning"])

                # Valid delete pod, restart, undo
                self.assertEqual(
                    client.post(
                        "/api/actions/delete-pod",
                        json={"pod_name": "classifier-deployment-abc-111"},
                        headers={"X-Controller-Token": "ctrl-secret"},
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    client.post("/api/actions/rollout-restart", headers={"X-Controller-Token": "ctrl-secret"}).status_code,
                    200,
                )
                r_undo = client.post("/api/actions/rollout-undo", headers={"X-Controller-Token": "ctrl-secret"})
                self.assertEqual(r_undo.status_code, 200)
                self.assertEqual(r_undo.json()["to_revision"], 1)

                audit = client.get("/api/actions/audit").json()["audit"]
                self.assertEqual(len(audit), 4)
                events = client.get("/api/events").json()["events"]
                self.assertTrue(any(e["source"] == "dashboard action" for e in events))

    def test_viewer_rate_limit(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cfg = _make_settings(tmpdir, mode="viewer", viewer_rate_limit_rpm=5)
            app = create_app(cfg)
            with TestClient(app) as client:
                statuses = [client.get("/api/health").status_code for _ in range(7)]
                self.assertEqual(statuses[:5], [200] * 5)
                self.assertEqual(statuses[5], 429)

    def test_recording_and_offline_replay_mode(self):
        async def _scenario():
            with tempfile.TemporaryDirectory() as tmpdir:
                cfg = _make_settings(tmpdir, mode="controller")
                store = StateStore(history_store=None)
                rec = SessionRecorder(cfg.recordings_dir, lambda: store.snapshot(mode="controller"))
                await rec.start(name="unit_replay", title="Unit Test Replay")
                await asyncio.sleep(1.3)
                res = await rec.stop()
                self.assertGreaterEqual(res["frame_count"], 1)

                replay_app = create_app(_make_settings(tmpdir, mode="replay"))
                with TestClient(replay_app) as client:
                    snap = client.get("/api/snapshot").json()
                    self.assertEqual(snap["mode"], "replay")
                    sess = client.get("/api/replay/sessions").json()["sessions"]
                    self.assertEqual(len(sess), 1)
                    data = client.get(f"/api/replay/sessions/{sess[0]['session_id']}").json()
                    self.assertEqual(data["meta"]["demo_label"], "REPLAY")
                    self.assertGreaterEqual(len(data["frames"]), 1)

        asyncio.run(_scenario())


if __name__ == "__main__":
    unittest.main()
