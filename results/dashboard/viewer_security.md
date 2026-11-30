# Phase D9D Viewer Mode Security Audit (`viewer_security.md`)

**Target Mode:** `DASHBOARD_MODE=viewer` (tested with `ENABLE_SAFE_ACTIONS=true` intentionally passed in config to verify viewer-mode override ignores it completely).

## 1. Registered Route Surface Inspection

| Path | Allowed HTTP Methods |
|---|---|
| `/` | `GET` |
| `/css` | `` |
| `/js` | `` |
| `/vendor` | `` |
| `/api/snapshot` | `GET` |
| `/api/history` | `GET` |
| `/api/events` | `GET` |
| `/api/stream` | `GET` |
| `/api/health` | `GET` |

**Write/Mutating Routes Registered:** `0` (`PASS`)

## 2. Forbidden Endpoint & Method Probe Matrix (`GET`, `POST`, `PUT`, `PATCH`, `DELETE`)

| Endpoint Probed | Result Across All 5 HTTP Methods |
|---|---|
| `/docs` | `404/405 across all 5 methods` (`PASS`) |
| `/openapi.json` | `404/405 across all 5 methods` (`PASS`) |
| `/redoc` | `404/405 across all 5 methods` (`PASS`) |
| `/api/loadtest/config` | `404/405 across all 5 methods` (`PASS`) |
| `/api/loadtest/status` | `404/405 across all 5 methods` (`PASS`) |
| `/api/loadtest/start` | `404/405 across all 5 methods` (`PASS`) |
| `/api/loadtest/stop` | `404/405 across all 5 methods` (`PASS`) |
| `/api/loadtest/upload-image` | `404/405 across all 5 methods` (`PASS`) |
| `/api/loadtest/runs` | `404/405 across all 5 methods` (`PASS`) |
| `/api/actions/config` | `404/405 across all 5 methods` (`PASS`) |
| `/api/actions/audit` | `404/405 across all 5 methods` (`PASS`) |
| `/api/actions/delete-pod` | `404/405 across all 5 methods` (`PASS`) |
| `/api/actions/scale` | `404/405 across all 5 methods` (`PASS`) |
| `/api/actions/rollout-restart` | `404/405 across all 5 methods` (`PASS`) |
| `/api/actions/rollout-undo` | `404/405 across all 5 methods` (`PASS`) |
| `/api/recording/status` | `404/405 across all 5 methods` (`PASS`) |
| `/api/recording/start` | `404/405 across all 5 methods` (`PASS`) |
| `/api/recording/stop` | `404/405 across all 5 methods` (`PASS`) |
| `/api/replay/sessions` | `404/405 across all 5 methods` (`PASS`) |

## 3. Privacy, Credential & Rate-Limiting Checks

| Security Control | Verification Result |
|---|---|
| Node & Pod IPv4 Masking (`10.13.x.x` -> `10.13.xxx.xxx`) | `PASS` (0 unmasked `10.13.\d+.\d+` IPs in `/api/snapshot`, `/api/history`, `/api/events`, `/api/health`) |
| Credential Leakage Scan (`K8S_TOKEN`, `K8S_ACTIONS_TOKEN`, `DASHBOARD_CONTROLLER_TOKEN`) | `PASS` (0 matches across all API & HTML responses) |
| OpenAPI `/docs` & `/openapi.json` Disabled | `PASS` (`HTTP 404`) |
| Sliding-Window Rate Limiter (`VIEWER_RATE_LIMIT_RPM=25` test threshold) | `PASS` (`HTTP 429 Too Many Requests` triggered deterministically) |
