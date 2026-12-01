# Chapter 13: How to Run Everything (Exact Copy-Paste Commands)

Every command below comes directly from tested scripts and project runbooks (`e:\SICIP\deployment` as working directory on Windows PowerShell).

## 1. Run the Simple Live Dashboard + Visitor Classifier (`dashboard_lite/`)

```powershell
# Runs 127.0.0.1:8090 (Dashboard) + 127.0.0.1:8091 (Visitor Classifier)
.venv\Scripts\python.exe dashboard_lite\app.py
```

To allow other devices on your lab Wi-Fi/LAN to visit the **Classifier Page** (`:8091`) while keeping the **Dashboard** (`:8090`) private to your laptop:

```powershell
$env:TRY_BIND="0.0.0.0"
.venv\Scripts\python.exe dashboard_lite\app.py
# Open http://127.0.0.1:8090 on your laptop
# Share http://<YOUR-LAPTOP-IP>:8091 with visitors
```

## 2. Run the Full Engineering Dashboard (`dashboard/`, Port `8080`)

**Controller Mode (Live cluster + Visual Load Tester):**

```powershell
$env:DASHBOARD_MODE="controller"; $env:PYTHONPATH="e:\SICIP\deployment"
.venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8080
# Open http://127.0.0.1:8080 (Press P for Projector Mode, Space to Pause)
```

**Offline Replay Mode (Zero cluster connection needed, great backup!):**

```powershell
$env:DASHBOARD_MODE="replay"; $env:ENABLE_COLLECTORS="false"; $env:PYTHONPATH="e:\SICIP\deployment"
.venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8082
# Open http://127.0.0.1:8082 and pick 01_hpa_spike .. 04_failover_demo
```

## 3. Check Live Cluster Status Manually (Read-Only `kubectl`)

```powershell
kubectl get nodes -o wide
kubectl get deploy,hpa,svc,pods -o wide
kubectl top nodes
kubectl top pods -l app=classifier-serving
curl.exe -s http://10.13.130.137:30501/v1/models/classifier
```

## 4. Check or Restart Public Cloudflare Quick Tunnel (on VM 105 `ops`)

```bash
ssh student@10.13.130.175
sudo docker compose -f /opt/ops/docker-compose.yml ps
sudo docker logs cloudflared-tunnel 2>&1 | grep -i trycloudflare.com
```
*(Remember: `--tail 30` may miss the startup URL line printed earlier; omit `--tail 30` to see the exact `https://...trycloudflare.com` URL!)*

## 5. Run Automated Tests & Benchmarks (When Needed)

```powershell
# Unit & offline checks for Simple Live Dashboard:
.venv\Scripts\python.exe -m pytest dashboard_lite\test_lite.py -v

# Unit & safety checks for Full Dashboard:
.venv\Scripts\python.exe -m pytest dashboard\backend\tests -v

# Demo Gateway unit tests:
.venv\Scripts\python.exe demo\test_gateway_local.py

# Regenerate all Phase D4/D5/D6 summary charts & tables from raw CSVs:
.venv\Scripts\python.exe analysis\make_charts.py
```

*(Note: Individual Locust sweep scripts in `loadtest/` such as `run_sweep.py`, `run_d5_hpa.py`, and `run_d6_rollout.py` mutate cluster overlays during experiments—never run them right before a live class demo without re-checking active replicas!)*

---

**বাংলা সংক্ষেপ (Chapter 13):**
এই অধ্যায়ে সিম্পল ড্যাশবোর্ড (`8090`/`8091`), ফুল ড্যাশবোর্ড (`8080` বা অফলাইন `replay`), রিড-অনলি `kubectl` কমান্ড, `ops` সার্ভারের Cloudflare লিংক বের করার কমান্ড এবং ইউনিট টেস্ট চালানোর নির্ভুল কমান্ড এক জায়গায় দেওয়া আছে।
