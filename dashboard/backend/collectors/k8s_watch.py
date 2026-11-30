"""Kubernetes API watch stream collector with automatic reconnect and 410 recovery."""

import asyncio
import json
import logging
from typing import Dict, Tuple
import httpx

from dashboard.backend.config import Settings
from dashboard.backend.store import StateStore, utc_now_iso

logger = logging.getLogger("dashboard.collectors.k8s_watch")


def _watch_targets(ns: str) -> Dict[str, str]:
    return {
        "nodes": "/api/v1/nodes",
        "pods": f"/api/v1/namespaces/{ns}/pods",
        "events": f"/api/v1/namespaces/{ns}/events",
        "deployments": f"/apis/apps/v1/namespaces/{ns}/deployments",
        "replicasets": f"/apis/apps/v1/namespaces/{ns}/replicasets",
        "horizontalpodautoscalers": f"/apis/autoscaling/v2/namespaces/{ns}/horizontalpodautoscalers",
        "services": f"/api/v1/namespaces/{ns}/services",
        "endpoints": f"/api/v1/namespaces/{ns}/endpoints",
    }


async def _watch_single_resource(
    client: httpx.AsyncClient,
    store: StateStore,
    kind: str,
    api_path: str,
    headers: Dict[str, str],
):
    backoff = 1.0
    rv = None

    while True:
        try:
            # 1. Initial List (or re-list after 410 / reconnect)
            if rv is None:
                resp = await client.get(api_path, headers=headers, timeout=15.0)
                resp.raise_for_status()
                data = resp.json()
                rv = data.get("metadata", {}).get("resourceVersion")
                items = data.get("items", []) or []
                store.apply_k8s_list(kind, items, source_ts=utc_now_iso())
                backoff = 1.0

            # 2. Long-lived Watch Stream
            params = {
                "watch": "true",
                "resourceVersion": rv,
                "allowWatchBookmarks": "true",
                "timeoutSeconds": "240",
            }
            async with client.stream("GET", api_path, headers=headers, params=params, timeout=httpx.Timeout(270.0, connect=10.0)) as stream:
                stream.raise_for_status()
                async for line in stream.aiter_lines():
                    if not line:
                        continue
                    event = json.loads(line)
                    ev_type = event.get("type")
                    obj = event.get("object", {})

                    if ev_type == "ERROR":
                        code = obj.get("code")
                        msg = obj.get("message", "K8s watch error")
                        logger.warning(f"Watch ERROR on {kind} ({code}): {msg}")
                        if code == 410:
                            rv = None
                        break

                    new_rv = obj.get("metadata", {}).get("resourceVersion")
                    if new_rv:
                        rv = new_rv

                    if ev_type == "BOOKMARK":
                        store.sources["k8s_watch"].record_success(source_ts=utc_now_iso())
                        continue

                    if ev_type in ("ADDED", "MODIFIED", "DELETED"):
                        store.apply_k8s_watch_event(kind, ev_type, obj, source_ts=utc_now_iso())
                        backoff = 1.0

        except asyncio.CancelledError:
            raise
        except httpx.HTTPStatusError as e:
            err_str = f"HTTP {e.response.status_code} on {kind}"
            logger.warning(f"K8s watch status error: {err_str}")
            store.sources["k8s_watch"].record_error(err_str)
            if e.response.status_code in (410, 404):
                rv = None
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2.0)
        except Exception as e:
            err_str = f"{type(e).__name__} on {kind}: {e}"
            logger.warning(f"K8s watch exception: {err_str}")
            store.sources["k8s_watch"].record_error(err_str)
            rv = None
            await asyncio.sleep(backoff)
            backoff = min(30.0, backoff * 2.0)


async def run_k8s_watch_collector(settings: Settings, store: StateStore):
    headers = {"Authorization": f"Bearer {settings.k8s_token}"}
    targets = _watch_targets(settings.k8s_namespace)

    async with httpx.AsyncClient(
        base_url=settings.k8s_api_url,
        verify=settings.k8s_verify_ssl,
    ) as client:
        tasks = [
            asyncio.create_task(_watch_single_resource(client, store, kind, path, headers))
            for kind, path in targets.items()
        ]
        try:
            await asyncio.gather(*tasks)
        except asyncio.CancelledError:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            raise
