"""Polls per-pod TF Serving model state and Prometheus counters via K8s pods/proxy."""

import asyncio
import logging
import re
from typing import Any, Dict, Tuple
import httpx

from dashboard.backend.config import Settings
from dashboard.backend.store import StateStore

logger = logging.getLogger("dashboard.collectors.tf_serving")

_REQ_COUNT_RE = re.compile(r'^:tensorflow:serving:request_count\{([^}]*)\}\s+([0-9eE.+\-]+)', re.MULTILINE)


def parse_tf_prometheus_text(prom_text: str) -> Tuple[int, int]:
    """Parses ':tensorflow:serving:request_count' lines into (ok_count, error_count)."""
    ok_total = 0
    err_total = 0
    for labels_str, val_str in _REQ_COUNT_RE.findall(prom_text or ""):
        try:
            val = int(float(val_str))
        except ValueError:
            continue
        if 'status="OK"' in labels_str:
            ok_total += val
        else:
            err_total += val
    return ok_total, err_total


async def _poll_single_pod(
    client: httpx.AsyncClient,
    ns: str,
    pod_name: str,
    headers: Dict[str, str],
) -> Tuple[str, Dict[str, Any]]:
    base = f"/api/v1/namespaces/{ns}/pods/{pod_name}:8501/proxy"
    model_version = None
    model_state = "UNKNOWN"
    ok_count = None
    err_count = None

    try:
        st_resp, pr_resp = await asyncio.gather(
            client.get(f"{base}/v1/models/classifier", headers=headers),
            client.get(f"{base}/monitoring/prometheus", headers=headers),
            return_exceptions=True,
        )

        if isinstance(st_resp, httpx.Response) and st_resp.status_code == 200:
            statuses = st_resp.json().get("model_version_status", []) or []
            if statuses:
                model_version = str(statuses[0].get("version", ""))
                model_state = str(statuses[0].get("state", "UNKNOWN"))
        elif isinstance(st_resp, httpx.Response):
            model_state = f"HTTP_{st_resp.status_code}"

        if isinstance(pr_resp, httpx.Response) and pr_resp.status_code == 200:
            ok_count, err_count = parse_tf_prometheus_text(pr_resp.text)

    except Exception as e:
        model_state = f"ERR:{type(e).__name__}"

    return pod_name, {
        "model_version": model_version,
        "model_state": model_state,
        "request_count_ok": ok_count,
        "request_count_err": err_count,
    }


async def run_tf_serving_collector(settings: Settings, store: StateStore):
    headers = {"Authorization": f"Bearer {settings.k8s_token}"}
    ns = settings.k8s_namespace
    backoff = 2.0

    async with httpx.AsyncClient(
        base_url=settings.k8s_api_url,
        verify=settings.k8s_verify_ssl,
        timeout=5.0,
    ) as client:
        while True:
            try:
                # Identify active pods belonging to the serving deployment
                with store._lock:
                    target_pods = [
                        p_name
                        for p_name, p_obj in store.pods.items()
                        if (p_obj.get("metadata", {}).get("labels", {}) or {}).get("app") == settings.target_app_label
                        and p_obj.get("status", {}).get("phase") == "Running"
                    ]

                if target_pods:
                    pairs = await asyncio.gather(
                        *[_poll_single_pod(client, ns, p, headers) for p in target_pods]
                    )
                    results = {name: info for name, info in pairs}
                    store.update_tf_serving(results)
                else:
                    store.update_tf_serving({})

                backoff = 2.0
                await asyncio.sleep(settings.tf_serving_interval_sec)

            except asyncio.CancelledError:
                raise
            except Exception as e:
                err_str = f"{type(e).__name__}: {e}"
                logger.warning(f"TF Serving proxy poll error: {err_str}")
                store.sources["tf_serving_proxy"].record_error(err_str)
                await asyncio.sleep(backoff)
                backoff = min(30.0, backoff * 2.0)
