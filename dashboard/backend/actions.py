"""Controller-only opt-in safe cluster actions (disabled by default)."""

import copy
import json
import os
from typing import Any, Dict, List, Optional

import httpx
from fastapi import HTTPException, status

from dashboard.backend.config import Settings
from dashboard.backend.store import StateStore, utc_now_iso


class SafeActionsManager:
    """Executes bounded namespace-scoped actions using dashboard-operator token + audit log."""

    def __init__(
        self,
        settings: Settings,
        state_store: StateStore,
        transport: Optional[httpx.AsyncBaseTransport] = None,
    ):
        self.settings = settings
        self.store = state_store
        self._transport = transport

    def _client_kwargs(self) -> Dict[str, Any]:
        kw: Dict[str, Any] = {
            "base_url": self.settings.k8s_api_url,
            "verify": self.settings.k8s_verify_ssl,
            "timeout": 8.0,
        }
        if self._transport is not None:
            kw["transport"] = self._transport
        return kw

    def _auth_headers(self, content_type: Optional[str] = None) -> Dict[str, str]:
        tok = (self.settings.k8s_actions_token or "").strip()
        if not tok:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="K8S_ACTIONS_TOKEN is not configured for dashboard-operator",
            )
        headers = {"Authorization": f"Bearer {tok}"}
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def _write_audit(self, action: str, target: str, outcome: str, detail: str) -> Dict[str, Any]:
        entry = {
            "ts": utc_now_iso(),
            "source": "dashboard action",
            "action": action,
            "target": target,
            "outcome": outcome,
            "detail": detail,
        }
        os.makedirs(os.path.dirname(os.path.abspath(self.settings.actions_audit_path)), exist_ok=True)
        with open(self.settings.actions_audit_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry) + "\n")
        self.store.record_internal_event(
            source="dashboard action",
            event_type="Normal" if outcome == "ok" else "Warning",
            reason=f"Dashboard{action.title().replace('_', '')}",
            object_ref=target,
            message=f"{action}: {detail}",
        )
        return entry

    def list_audit(self, limit: int = 50) -> List[Dict[str, Any]]:
        path = self.settings.actions_audit_path
        if not path or not os.path.isfile(path):
            return []
        rows: List[Dict[str, Any]] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
        return list(reversed(rows[-limit:]))

    async def delete_pod(self, pod_name: str) -> Dict[str, Any]:
        safe_name = pod_name.strip()
        if not safe_name or "/" in safe_name or " " in safe_name:
            raise HTTPException(status_code=422, detail="Invalid pod_name")
        snap = self.store.snapshot(mode="controller")
        known_pods = {p["name"] for p in snap.get("pods", [])}
        if known_pods and safe_name not in known_pods:
            raise HTTPException(status_code=404, detail=f"Pod '{safe_name}' not managed by {self.settings.target_app_label}")

        ns = self.settings.k8s_namespace
        async with httpx.AsyncClient(**self._client_kwargs()) as client:
            resp = await client.delete(
                f"/api/v1/namespaces/{ns}/pods/{safe_name}",
                headers=self._auth_headers(),
            )
        if resp.status_code not in (200, 202):
            self._write_audit("delete_pod", f"Pod/{safe_name}", "error", f"HTTP {resp.status_code}")
            raise HTTPException(status_code=resp.status_code, detail=resp.text[:300])

        entry = self._write_audit("delete_pod", f"Pod/{safe_name}", "ok", f"Deleted pod {safe_name} (ReplicaSet will recreate)")
        return {"ok": True, "audit": entry}

    async def scale_deployment(self, replicas: int) -> Dict[str, Any]:
        if replicas < 1 or replicas > 5:
            raise HTTPException(status_code=422, detail="Replicas must be between 1 and 5")

        snap = self.store.snapshot(mode="controller")
        hpas = (snap.get("workloads") or {}).get("hpas") or []
        hpa_warning = None
        if hpas:
            hpa_name = hpas[0].get("name", "classifier-hpa")
            hpa_warning = f"Active HPA '{hpa_name}' will override manual replica counts on its next sync cycle."

        ns = self.settings.k8s_namespace
        async with httpx.AsyncClient(**self._client_kwargs()) as client:
            resp = await client.patch(
                f"/apis/apps/v1/namespaces/{ns}/deployments/classifier-deployment/scale",
                headers=self._auth_headers("application/merge-patch+json"),
                json={"spec": {"replicas": int(replicas)}},
            )
        if resp.status_code != 200:
            self._write_audit("scale_deployment", "Deployment/classifier-deployment", "error", f"HTTP {resp.status_code}")
            raise HTTPException(status_code=resp.status_code, detail=resp.text[:300])

        detail = f"Scaled classifier-deployment to {replicas} replicas" + (f" ({hpa_warning})" if hpa_warning else "")
        entry = self._write_audit("scale_deployment", "Deployment/classifier-deployment", "ok", detail)
        return {"ok": True, "replicas": replicas, "hpa_warning": hpa_warning, "audit": entry}

    async def rollout_restart(self) -> Dict[str, Any]:
        ns = self.settings.k8s_namespace
        ts = utc_now_iso()
        patch_body = {
            "spec": {
                "template": {
                    "metadata": {
                        "annotations": {"kubectl.kubernetes.io/restartedAt": ts}
                    }
                }
            }
        }
        async with httpx.AsyncClient(**self._client_kwargs()) as client:
            resp = await client.patch(
                f"/apis/apps/v1/namespaces/{ns}/deployments/classifier-deployment",
                headers=self._auth_headers("application/strategic-merge-patch+json"),
                json=patch_body,
            )
        if resp.status_code != 200:
            self._write_audit("rollout_restart", "Deployment/classifier-deployment", "error", f"HTTP {resp.status_code}")
            raise HTTPException(status_code=resp.status_code, detail=resp.text[:300])

        entry = self._write_audit("rollout_restart", "Deployment/classifier-deployment", "ok", f"Triggered rollout restart at {ts}")
        return {"ok": True, "restarted_at": ts, "audit": entry}

    async def rollout_undo(self) -> Dict[str, Any]:
        ns = self.settings.k8s_namespace
        async with httpx.AsyncClient(**self._client_kwargs()) as client:
            rs_resp = await client.get(
                f"/apis/apps/v1/namespaces/{ns}/replicasets",
                params={"labelSelector": f"app={self.settings.target_app_label}"},
                headers=self._auth_headers(),
            )
            if rs_resp.status_code != 200:
                raise HTTPException(status_code=rs_resp.status_code, detail="Failed to list ReplicaSets")

            items = rs_resp.json().get("items", [])
            revs = []
            for item in items:
                ann = (item.get("metadata") or {}).get("annotations") or {}
                rev_str = ann.get("deployment.kubernetes.io/revision")
                if rev_str and rev_str.isdigit():
                    revs.append((int(rev_str), item))
            revs.sort(key=lambda pair: pair[0], reverse=True)
            if len(revs) < 2:
                raise HTTPException(status_code=409, detail="No previous ReplicaSet revision available for rollout undo")

            current_rev = revs[0][0]
            prev_rev, prev_rs = revs[1]
            prev_tpl = copy.deepcopy(prev_rs["spec"]["template"])
            labels = (prev_tpl.get("metadata") or {}).get("labels") or {}
            labels.pop("pod-template-hash", None)

            patch_resp = await client.patch(
                f"/apis/apps/v1/namespaces/{ns}/deployments/classifier-deployment",
                headers=self._auth_headers("application/strategic-merge-patch+json"),
                json={"spec": {"template": prev_tpl}},
            )
        if patch_resp.status_code != 200:
            self._write_audit("rollout_undo", "Deployment/classifier-deployment", "error", f"HTTP {patch_resp.status_code}")
            raise HTTPException(status_code=patch_resp.status_code, detail=patch_resp.text[:300])

        entry = self._write_audit(
            "rollout_undo",
            "Deployment/classifier-deployment",
            "ok",
            f"Rolled back Deployment from revision {current_rev} to revision {prev_rev}",
        )
        return {"ok": True, "from_revision": current_rev, "to_revision": prev_rev, "audit": entry}
