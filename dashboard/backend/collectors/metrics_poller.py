"""Polls Kubernetes metrics-server (metrics.k8s.io) and measures observed update intervals."""

import asyncio
import logging
from datetime import datetime
from typing import Optional
import httpx

from dashboard.backend.config import Settings
from dashboard.backend.store import StateStore

logger = logging.getLogger("dashboard.collectors.metrics")


def _parse_iso_epoch(ts_str: Optional[str]) -> Optional[float]:
    if not ts_str:
        return None
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


async def run_metrics_collector(settings: Settings, store: StateStore):
    headers = {"Authorization": f"Bearer {settings.k8s_token}"}
    ns = settings.k8s_namespace
    backoff = 2.0
    last_metric_ts_epoch: Optional[float] = None

    async with httpx.AsyncClient(
        base_url=settings.k8s_api_url,
        verify=settings.k8s_verify_ssl,
        timeout=10.0,
    ) as client:
        while True:
            try:
                node_resp, pod_resp = await asyncio.gather(
                    client.get("/apis/metrics.k8s.io/v1beta1/nodes", headers=headers),
                    client.get(f"/apis/metrics.k8s.io/v1beta1/namespaces/{ns}/pods", headers=headers),
                )
                node_resp.raise_for_status()
                pod_resp.raise_for_status()

                node_items = node_resp.json().get("items", []) or []
                pod_items = pod_resp.json().get("items", []) or []

                # Measure actual observed metrics-server refresh cadence
                observed_interval = None
                sample_ts = node_items[0].get("timestamp") if node_items else None
                sample_epoch = _parse_iso_epoch(sample_ts)
                if sample_epoch is not None and last_metric_ts_epoch is not None:
                    diff = sample_epoch - last_metric_ts_epoch
                    if diff > 0.1:
                        observed_interval = diff
                if sample_epoch is not None:
                    last_metric_ts_epoch = sample_epoch

                store.update_metrics(node_items, pod_items, observed_interval=observed_interval)
                backoff = 2.0
                await asyncio.sleep(settings.metrics_interval_sec)

            except asyncio.CancelledError:
                raise
            except Exception as e:
                err_str = f"{type(e).__name__}: {e}"
                logger.warning(f"metrics-server poll failed: {err_str}")
                store.sources["metrics_server"].record_error(err_str)
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2.0)
