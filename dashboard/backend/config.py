"""Environment-driven configuration for the dashboard backend.

Loads from dashboard/.env (untracked) or environment variables.
Never logs or exposes Bearer tokens.
"""

import os
from dataclasses import dataclass
from dotenv import load_dotenv

# Load dashboard/.env if present (never overrides explicit env vars)
_DASHBOARD_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
_ENV_PATH = os.path.join(_DASHBOARD_DIR, ".env")
if os.path.exists(_ENV_PATH):
    load_dotenv(_ENV_PATH, override=False)


@dataclass(frozen=True)
class Settings:
    mode: str
    k8s_api_url: str
    k8s_token: str
    k8s_verify_ssl: str | bool
    k8s_namespace: str
    target_app_label: str
    nodeport_predict_url: str
    sqlite_path: str
    metrics_interval_sec: float
    tf_serving_interval_sec: float
    probe_interval_sec: float
    enable_collectors: bool

    @staticmethod
    def from_env() -> "Settings":
        mode = os.getenv("DASHBOARD_MODE", "controller").strip().lower()
        if mode not in ("controller", "viewer"):
            mode = "viewer"

        verify_raw = os.getenv("K8S_VERIFY_SSL", "false").strip()
        if verify_raw.lower() in ("false", "0", "no", ""):
            verify_ssl: str | bool = False
        elif verify_raw.lower() in ("true", "1", "yes"):
            verify_ssl = True
        else:
            # Resolve relative CA path against repo root if needed
            repo_root = os.path.abspath(os.path.join(_DASHBOARD_DIR, ".."))
            verify_ssl = verify_raw if os.path.isabs(verify_raw) else os.path.join(repo_root, verify_raw)

        sqlite_raw = os.getenv("SQLITE_PATH", os.path.join(_DASHBOARD_DIR, "dashboard.db"))
        repo_root = os.path.abspath(os.path.join(_DASHBOARD_DIR, ".."))
        sqlite_path = sqlite_raw if os.path.isabs(sqlite_raw) else os.path.join(repo_root, sqlite_raw)

        return Settings(
            mode=mode,
            k8s_api_url=os.getenv("K8S_API_URL", "https://10.13.130.137:6443").rstrip("/"),
            k8s_token=os.getenv("K8S_TOKEN", ""),
            k8s_verify_ssl=verify_ssl,
            k8s_namespace=os.getenv("K8S_NAMESPACE", "default"),
            target_app_label=os.getenv("TARGET_APP_LABEL", "classifier-serving"),
            nodeport_predict_url=os.getenv(
                "NODEPORT_PREDICT_URL",
                "http://10.13.130.137:30501/v1/models/classifier:predict",
            ),
            sqlite_path=sqlite_path,
            metrics_interval_sec=float(os.getenv("METRICS_POLL_INTERVAL_SEC", "15")),
            tf_serving_interval_sec=float(os.getenv("TF_SERVING_POLL_INTERVAL_SEC", "5")),
            probe_interval_sec=float(os.getenv("SYNTHETIC_PROBE_INTERVAL_SEC", "1")),
            enable_collectors=os.getenv("ENABLE_COLLECTORS", "true").lower() in ("true", "1", "yes"),
        )
