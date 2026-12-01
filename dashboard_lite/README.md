# Simple Live Dashboard (`dashboard_lite/`)

A separate, standalone, easy-to-explain live dashboard (`127.0.0.1:8090`) and visitor image classifier page (`127.0.0.1:8091`) built for viva demonstrations. Leaves all existing dashboards, cluster resources, and files untouched.

## Setup
1. Copy `.env.example` to `.env` (or copy read-only `K8S_TOKEN` from `dashboard/.env` without creating a new ServiceAccount).
2. Install dependencies into the existing `.venv` (already installed in `.venv`):
   ```powershell
   .venv\Scripts\pip.exe install -r dashboard_lite\requirements.txt
   ```

## Run
From the repository root (`e:\SICIP\deployment`):
```powershell
.venv\Scripts\python.exe dashboard_lite\app.py
```
- **Dashboard:** `http://127.0.0.1:8090` (always bound to loopback `127.0.0.1` only)
- **Visitor Classifier Page:** `http://127.0.0.1:8091` (set `$env:TRY_BIND="0.0.0.0"` before running if allowing LAN visitors)
