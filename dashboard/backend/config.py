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
    dashboard_controller_token: str = ""
    loadgen_max_rps: float = 250.0
    loadgen_max_users: int = 32
    loadgen_max_duration_sec: int = 300
    loadgen_confirm_rps: float = 80.0
    loadgen_error_stop_pct: float = 20.0
    loadgen_error_stop_window_sec: float = 10.0
    loadgen_runs_dir: str = ""
    loadgen_payloads_dir: str = ""
    enable_safe_actions: bool = False
    k8s_actions_token: str = ""
    actions_audit_path: str = ""
    viewer_rate_limit_rpm: int = 120
    recordings_dir: str = ""

    @staticmethod
    def from_env() -> "Settings":
        mode = os.getenv("DASHBOARD_MODE", "controller").strip().lower()
        if mode not in ("controller", "viewer", "replay"):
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

        repo_root = os.path.abspath(os.path.join(_DASHBOARD_DIR, ".."))
        sqlite_raw = os.getenv("SQLITE_PATH", os.path.join(_DASHBOARD_DIR, "dashboard.db"))
        sqlite_path = sqlite_raw if os.path.isabs(sqlite_raw) else os.path.join(repo_root, sqlite_raw)

        runs_raw = os.getenv("LOADGEN_RUNS_DIR", os.path.join(repo_root, "results", "dashboard", "runs"))
        runs_dir = runs_raw if os.path.isabs(runs_raw) else os.path.join(repo_root, runs_raw)

        payloads_raw = os.getenv("LOADGEN_PAYLOADS_DIR", os.path.join(repo_root, "loadtest", "payloads"))
        payloads_dir = payloads_raw if os.path.isabs(payloads_raw) else os.path.join(repo_root, payloads_raw)

        audit_raw = os.getenv("ACTIONS_AUDIT_PATH", os.path.join(repo_root, "results", "dashboard", "actions_audit.jsonl"))
        audit_path = audit_raw if os.path.isabs(audit_raw) else os.path.join(repo_root, audit_raw)

        rec_raw = os.getenv("RECORDINGS_DIR", os.path.join(repo_root, "demo_recordings"))
        rec_dir = rec_raw if os.path.isabs(rec_raw) else os.path.join(repo_root, rec_raw)

        enable_collectors = (
            False
            if mode == "replay"
            else os.getenv("ENABLE_COLLECTORS", "true").lower() in ("true", "1", "yes")
        )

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
            enable_collectors=enable_collectors,
            dashboard_controller_token=os.getenv("DASHBOARD_CONTROLLER_TOKEN", "").strip(),
            loadgen_max_rps=float(os.getenv("LOADGEN_MAX_RPS", "250")),
            loadgen_max_users=int(os.getenv("LOADGEN_MAX_USERS", "32")),
            loadgen_max_duration_sec=int(os.getenv("LOADGEN_MAX_DURATION_SEC", "300")),
            loadgen_confirm_rps=float(os.getenv("LOADGEN_CONFIRM_RPS", "80")),
            loadgen_error_stop_pct=float(os.getenv("LOADGEN_ERROR_STOP_PCT", "20")),
            loadgen_error_stop_window_sec=float(os.getenv("LOADGEN_ERROR_STOP_WINDOW_SEC", "10")),
            loadgen_runs_dir=runs_dir,
            loadgen_payloads_dir=payloads_dir,
            enable_safe_actions=os.getenv("ENABLE_SAFE_ACTIONS", "false").lower() in ("true", "1", "yes"),
            k8s_actions_token=os.getenv("K8S_ACTIONS_TOKEN", "").strip(),
            actions_audit_path=audit_path,
            viewer_rate_limit_rpm=int(os.getenv("VIEWER_RATE_LIMIT_RPM", "120")),
            recordings_dir=rec_dir,
        )
