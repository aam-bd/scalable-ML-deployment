"""Automated tests for Phase D9C controller-only Visual Load Tester & safety limits."""

import asyncio
import json
import os
import tempfile
import unittest

import httpx
from fastapi.testclient import TestClient

from dashboard.backend.app import create_app
from dashboard.backend.config import Settings
from dashboard.backend.loadgen.patterns import (
    LoadTestRequestConfig,
    evaluate_target_level,
    sample_schedule_preview,
    validate_loadtest_config,
)
from dashboard.backend.loadgen.runner import LoadTestManager, RunAlreadyActiveError
from dashboard.backend.store import StateStore


def _make_test_settings(tmpdir: str, mode: str = "controller", error_stop_window_sec: float = 10.0) -> Settings:
    return Settings(
        mode=mode,
        k8s_api_url="https://127.0.0.1:6443",
        k8s_token="k8s-test",
        k8s_verify_ssl=False,
        k8s_namespace="default",
        target_app_label="classifier-serving",
        nodeport_predict_url="http://mock-cluster/v1/models/classifier:predict",
        sqlite_path=os.path.join(tmpdir, "test.db"),
        metrics_interval_sec=15.0,
        tf_serving_interval_sec=5.0,
        probe_interval_sec=1.0,
        enable_collectors=False,
        dashboard_controller_token="secret-ctrl-token",
        loadgen_max_rps=250.0,
        loadgen_max_users=32,
        loadgen_max_duration_sec=300,
        loadgen_confirm_rps=80.0,
        loadgen_error_stop_pct=20.0,
        loadgen_error_stop_window_sec=error_stop_window_sec,
        loadgen_runs_dir=os.path.join(tmpdir, "runs"),
        loadgen_payloads_dir=os.path.abspath(
            os.path.join(os.path.dirname(__file__), "..", "..", "..", "loadtest", "payloads")
        ),
    )


class TestLoadGenPatternsAndSafety(unittest.TestCase):
    def test_all_six_patterns_and_caps(self):
        for pat in ("constant", "ramp", "step", "spike", "sine", "custom"):
            cfg = LoadTestRequestConfig(
                loop_mode="open",
                pattern=pat,
                duration_sec=40,
                base_level=10.0,
                peak_level=60.0,
                spike_start_sec=10.0,
                spike_duration_sec=8.0,
                sine_period_sec=20.0,
                custom_points=[(0.0, 5.0), (20.0, 55.0), (40.0, 10.0)],
            )
            norm, peak = validate_loadtest_config(cfg, max_rps=250.0, max_users=32, max_duration_sec=300)
            pts = sample_schedule_preview(norm, num_points=21)
            self.assertEqual(len(pts), 21)
            self.assertGreater(peak, 0.0)
            self.assertLessEqual(peak, 250.0)

        self.assertEqual(evaluate_target_level(LoadTestRequestConfig(pattern="spike", base_level=5, peak_level=50, spike_start_sec=10, spike_duration_sec=5, duration_sec=30), 12.0), 50.0)
        self.assertEqual(evaluate_target_level(LoadTestRequestConfig(pattern="spike", base_level=5, peak_level=50, spike_start_sec=10, spike_duration_sec=5, duration_sec=30), 20.0), 5.0)

        # Reject exceeding RPS, user, and duration caps
        with self.assertRaises(ValueError):
            validate_loadtest_config(LoadTestRequestConfig(loop_mode="open", peak_level=251.0), 250.0, 32, 300)
        with self.assertRaises(ValueError):
            validate_loadtest_config(LoadTestRequestConfig(loop_mode="closed", peak_level=33.0), 250.0, 32, 300)
        with self.assertRaises(ValueError):
            validate_loadtest_config(LoadTestRequestConfig(duration_sec=301), 250.0, 32, 300)

    def test_viewer_mode_strict_route_exclusion_and_controller_auth(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            viewer_app = create_app(_make_test_settings(tmpdir, mode="viewer"))
            with TestClient(viewer_app) as client:
                self.assertEqual(client.get("/api/loadtest/config").status_code, 404)
                self.assertEqual(client.post("/api/loadtest/start", json={}).status_code, 404)
                snap = client.get("/api/snapshot").json()
                self.assertNotIn("loadtest", snap)

            ctrl_app = create_app(_make_test_settings(tmpdir, mode="controller"))
            with TestClient(ctrl_app) as client:
                self.assertEqual(client.get("/api/loadtest/config").status_code, 200)
                # Missing / invalid token rejected
                self.assertEqual(client.post("/api/loadtest/start", json={}).status_code, 401)
                self.assertEqual(
                    client.post("/api/loadtest/start", json={}, headers={"X-Controller-Token": "wrong"}).status_code,
                    401,
                )
                # Exceeding cap rejected cleanly with 422
                bad_cap = client.post(
                    "/api/loadtest/start",
                    json={"loop_mode": "open", "peak_level": 999, "duration_sec": 20},
                    headers={"X-Controller-Token": "secret-ctrl-token"},
                )
                self.assertEqual(bad_cap.status_code, 422)

    def test_concurrent_lock_stop_and_exports(self):
        async def _scenario():
            with tempfile.TemporaryDirectory() as tmpdir:
                cfg = _make_test_settings(tmpdir, mode="controller")
                store = StateStore(history_store=None)

                def handler(request: httpx.Request) -> httpx.Response:
                    return httpx.Response(200, json={"predictions": [[0.9, 0.02, 0.02, 0.02, 0.02, 0.02]]})

                mgr = LoadTestManager(cfg, store, transport=httpx.MockTransport(handler))
                run_cfg = LoadTestRequestConfig(loop_mode="open", pattern="constant", duration_sec=20, base_level=15, peak_level=15)
                snap = await mgr.start_run(run_cfg)
                self.assertEqual(snap["status"], "running")

                # Concurrent start blocked
                with self.assertRaises(RunAlreadyActiveError):
                    await mgr.start_run(run_cfg)

                await asyncio.sleep(1.3)
                stopped = await mgr.stop_run("Unit test stop")
                self.assertEqual(stopped["status"], "stopped")
                self.assertEqual(stopped["demo_label"], "DEMO LOAD")
                self.assertGreater(stopped["totals"]["requests"], 0)
                self.assertEqual(stopped["class_counts"]["buildings"], stopped["totals"]["ok"])

                run_id = stopped["run_id"]
                for fmt in ("json", "csv", "png"):
                    res = mgr.get_run_export_path(run_id, fmt)
                    self.assertIsNotNone(res)
                    self.assertTrue(os.path.isfile(res[0]))

                csv_text = open(mgr.get_run_export_path(run_id, "csv")[0], "r", encoding="utf-8").read()
                self.assertIn("DEMO LOAD", csv_text)

        asyncio.run(_scenario())

    def test_auto_stop_on_sustained_error_rate(self):
        async def _scenario():
            with tempfile.TemporaryDirectory() as tmpdir:
                # Use 2s error window in unit test for fast verification of the >20% auto-stop fuse
                cfg = _make_test_settings(tmpdir, mode="controller", error_stop_window_sec=2.0)
                store = StateStore(history_store=None)

                def failing_handler(request: httpx.Request) -> httpx.Response:
                    return httpx.Response(503, json={"error": "overloaded"})

                mgr = LoadTestManager(cfg, store, transport=httpx.MockTransport(failing_handler))
                run_cfg = LoadTestRequestConfig(loop_mode="open", pattern="constant", duration_sec=30, base_level=15, peak_level=15)
                await mgr.start_run(run_cfg)

                # Wait up to 4.5s for 2s sustained >20% auto-stop fuse
                for _ in range(25):
                    await asyncio.sleep(0.2)
                    if not mgr.is_running():
                        break

                snap = mgr.live_snapshot()
                self.assertFalse(mgr.is_running())
                self.assertEqual(snap["status"], "auto_stopped")
                self.assertIn("Auto-stopped", snap["abort_reason"] or "")
                self.assertGreater(snap["error_breakdown"]["http_5xx"], 0)

        asyncio.run(_scenario())


if __name__ == "__main__":
    unittest.main()
