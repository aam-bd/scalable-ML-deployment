"""1 RPS synthetic probe hitting the NodePort service with a tiny fixed base64 JPEG payload."""

import asyncio
import base64
import glob
import io
import logging
import os
import time
import httpx

from dashboard.backend.config import Settings
from dashboard.backend.store import StateStore

logger = logging.getLogger("dashboard.collectors.probe")

# Minimal valid 1x1 JPEG bytes as fallback when loadtest/payloads/ isn't mounted
_FALLBACK_1X1_JPEG_B64 = (
    "/9j/4AAQSkZJRgABAQEASABIAAD/2wBDAP//////////////////////////////////////////"
    "////////////wgALCAABAAEBAREA/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/aAAgBAQABPxA="
)


def _load_fixed_probe_payload() -> dict:
    repo_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
    candidates = sorted(glob.glob(os.path.join(repo_root, "loadtest", "payloads", "*.jpg")))
    if candidates:
        with open(candidates[0], "rb") as f:
            b64_str = base64.b64encode(f.read()).decode("utf-8")
    else:
        b64_str = _FALLBACK_1X1_JPEG_B64

    return {
        "signature_name": "serving_default",
        "instances": [{"b64": b64_str}],
    }


async def run_synthetic_probe(settings: Settings, store: StateStore):
    payload = _load_fixed_probe_payload()
    async with httpx.AsyncClient(timeout=3.0) as client:
        while True:
            t0 = time.perf_counter()
            try:
                resp = await client.post(settings.nodeport_predict_url, json=payload)
                lat_ms = (time.perf_counter() - t0) * 1000.0
                if resp.status_code == 200:
                    store.update_probe(up=True, latency_ms=lat_ms, status_code=200, error=None)
                else:
                    store.update_probe(
                        up=False, latency_ms=lat_ms, status_code=resp.status_code,
                        error=f"HTTP {resp.status_code}"
                    )
            except asyncio.CancelledError:
                raise
            except Exception as e:
                lat_ms = (time.perf_counter() - t0) * 1000.0
                store.update_probe(
                    up=False, latency_ms=lat_ms, status_code=None,
                    error=f"{type(e).__name__}: {e}"
                )
            await asyncio.sleep(settings.probe_interval_sec)
