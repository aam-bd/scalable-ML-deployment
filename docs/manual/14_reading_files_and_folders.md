# Chapter 14: Complete Map of Project Files and Folders

If you open `e:\SICIP\deployment` for the first time, here is what every single directory does—so nothing looks mysterious.

| Folder / File | Plain English Role | Must-Know Files Inside |
| :--- | :--- | :--- |
| **`model_source/`** (`artifacts/` copy) | Original trained MobileNetV2 checkpoint (`keras` + `saved_model`) & exact accuracy logs | `class_names.json`, `evaluation_metrics.json`, `training_config.json` |
| **`serving/`** | Turns `.keras`/SavedModel into a TensorFlow Serving Docker container (`v1`) with monitoring | `export_serving_model.py`, `verify_serving.py`, `Dockerfile`, `monitoring.config`, `client_test.py` |
| **`models/classifier/1/`** | Exported dual-signature SavedModel copied directly into the Docker image | `saved_model.pb`, `variables/` |
| **`k8s/`** | All Kubernetes YAML manifests (base deployment, NodePort `:30501`, 7 overlays, RBAC roles) | `base/`, `overlays/{tier1-constrained, tier2-static*, tier3-hpa, rollout, demo-failover}/`, `dashboard-rbac/` |
| **`infra/`** | Proxmox 5-VM spec, K3s install scripts, registry trust YAML, VM 105 Ops compose stack | `proxmox_vm_runbook.md`, `k3s/`, `ops/docker-compose.yml` |
| **`loadtest/`** | Python + Locust benchmarking harness, dynamic traffic shapes, 60 test JPGs, telemetry poller | `locustfile.py`, `shapes.py`, `telemetry.py`, `run_sweep.py`, `run_d5_hpa.py`, `run_d6_rollout.py`, `payloads/` |
| **`demo/`** | Public FastAPI safety gateway (`demo/gateway/main.py`) + 24 security boundary tests | `gateway/main.py`, `verify_security.py`, `test_gateway_local.py` |
| **`analysis/`** | Deterministic Python scripts converting raw telemetry CSVs into Markdown tables, PNG charts, `.docx` | `make_charts.py`, `generate_d4_tables.py`, `generate_d5_tables.py`, `generate_d6_tables.py`, `compile_final_report.py` |
| **`results/`** | Persisted raw experiment logs (`results/raw/`), clean tables (`results/tables/`), D4–D6 PNG charts (`results/charts/`), dashboard audits | `charts/*.png`, `tables/*.md`, `dashboard/{rbac_audit.txt, viewer_security.md, loadgen_validation.md, screenshots/}` |
| **`dashboard/`** | Full Engineering Dashboard (`8080`, `controller`/`viewer`/`replay`, SQLite history, uPlot, LoadGen, Safe Actions) | `backend/{app.py, store.py, allocation.py, auth.py, loadgen/, collectors/}`, `frontend/`, `tests/` |
| **`demo_recordings/`** | 4 saved real `.jsonl` cluster telemetry recordings for zero-cluster offline `REPLAY` mode | `01_hpa_spike.jsonl` .. `04_failover_demo.jsonl` |
| **`dashboard_lite/`** | Standalone Simple Live Dashboard (`8090`) + Visitor Classifier (`8091`) designed for crisp viva demos | `app.py`, `static/{index.html,style.css,app.js}`, `classifier_page/index.html`, `payloads/`, `test_lite.py` |
| **`docs/`** | Security audit, claims traceability (`claims_check.md`), viva script (`DEMO_SCRIPT.md`), and this `docs/manual/` | `manual/{00..15.md, manual.html, manual.pdf, assets/}`, `DASHBOARD.md`, `PRESENTATION_OUTLINE.md` |
| **Root `.md` docs (`PHASE_D1..D10`, `00_DEPLOYMENT_SPEC.md`, `PROGRESS.md`, `README.md`)** | Step-by-step engineering specifications, build log, and capstone overview | `00_DEPLOYMENT_SPEC.md`, `PROGRESS.md`, `README.md`, `SICIP_TEMPLATE_final_report.docx` |

*(Note: Anything not listed under a real folder path—for example Kubernetes container log streaming via `pods/log` under `dashboard-reader`—is intentionally absent by RBAC least-privilege design.)*

---

**বাংলা সংক্ষেপ (Chapter 14):**
এই অধ্যায়ে পুরো প্রজেক্ট ফোল্ডারের প্রতিটি ডিরেক্টরি (`serving/`, `k8s/`, `infra/`, `loadtest/`, `demo/`, `analysis/`, `results/`, `dashboard/`, `dashboard_lite/`, `docs/`) কী কাজ করে তার তালিকা দেওয়া হয়েছে।
