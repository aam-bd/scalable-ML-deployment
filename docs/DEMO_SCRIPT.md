# Live Demonstration Script: Scalable TensorFlow Serving on K3s Kubernetes

**Presentation Target Duration:** 8 to 10 minutes (Dashboard-Centered Live Flow + Offline Replay Fallback)
**Target Audience:** Technical evaluation committee, course faculty, and peers.  
**System Under Test:** Distributed Intel Image Classification service (MobileNetV2, 6 classes) deployed on a 5-node Proxmox VE K3s Kubernetes cluster, observed live via the custom offline-first Dashboard (`controller` / `viewer` / `replay`) and exposed securely via FastAPI Demo Gateway + Cloudflare Quick Tunnel.

---

## 1. Presenter Pre-Flight Checklist

Before stepping to the podium, verify all operational components:

- [ ] **Cluster Running Model v1 & Failover/HPA Ready:**
  ```powershell
  kubectl get nodes,deploy,hpa,pods -o wide
  curl.exe -s http://10.13.130.137:30501/v1/models/classifier
  ```
- [ ] **Dashboard Controller Running Locally (`127.0.0.1:8080`, `DASHBOARD_MODE=controller`):**
  ```powershell
  $env:DASHBOARD_MODE="controller"; $env:PYTHONPATH="e:\SICIP\deployment"
  .venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8080
  ```
- [ ] **Projector Shortcut Ready:** Open `http://127.0.0.1:8080` and verify **`P`** toggles high-contrast Projector Mode cleanly at `1280x720`.
- [ ] **Offline Replay Fallback Ready (`demo_recordings/`):** Confirm 4 recorded `.jsonl` sessions exist (`01_hpa_spike`, `02_rolling_update_rollback`, `03_pod_deletion_self_heal`, `04_failover_demo`) so `DASHBOARD_MODE=replay` can run instantaneously if classroom network is isolated.
- [ ] **Public Demo Gateway (`ops` VM 105):** Verify `demo-gateway` & `cloudflared-tunnel` are `Up` and QR code / URL (`https://<active-subdomain>.trycloudflare.com`) is open on smartphone.

---

## 2. Timed Live Dashboard Demonstration Flow (8–10 Minutes)

### [0:00 - 1:30] Part 1: Cluster Architecture & Live Dashboard Overview (1.5 Minutes)
- **Visual:** Controller Dashboard full view (`Nodes`, `Live Pod Map`, `Service & Node Availability`, `Telemetry Charts`).
- **Talking Points:**
  - Point out the 4 K3s nodes, real-time `k8s_watch` resolution vs ~`20s` `metrics-server` vs `1s` NodePort probe, stacked allocation bars (`Used | Requested | Allocatable`), and read-only `dashboard-reader` RBAC isolation (`viewer` masks all IPs to `10.13.xxx.xxx` and drops write routes).
  - Briefly verify smartphone/audience upload via the public Cloudflare Tunnel Gateway (`15 ms` TF Serving inference, uncalibrated softmax disclaimer, `24/24` security checks passed).

### [1:30 - 4:00] Part 2: Built-In `DEMO LOAD` Spike & HPA Autoscaling (2.5 Minutes)
- **Action:** Apply `k8s/overlays/tier3-hpa/hpa.yaml`, scroll to **Visual Load Tester**, select `Open-Loop / Spike (15 -> 90 RPS)` with **Confirmation Modal (`>= 80 RPS`)**, click **Start Demo Load**.
- **Narration:**
  - Show live synchronized crosshairs across **Target vs Achieved RPS**, **p50/p95/p99**, **Pod CPU**, and **Replica Count**.
  - Point out HPA breaching `50%` CPU target -> scaling `1 -> 4` pods -> new pods transitioning `Pending -> ContainerCreating -> Ready` (`~2.7 s` startup) -> `p99` recovering cleanly under sustained `90 RPS`, plus live Image Classification thumbnails & confidence histogram (`DEMO LOAD` banner visible).

### [4:00 - 5:30] Part 3: Pod Self-Healing via Safe Action (1.5 Minutes)
- **Action (with opt-in `ENABLE_SAFE_ACTIONS=true`):** In **Safe Cluster Actions**, delete 1 running pod (`actionsConfirmDialog` modal).
- **Narration:** Point out the `"dashboard action"` audit event in the Event Timeline, the old pod entering `Terminating` -> fading `Ghost` tile (45s trail), and Kubernetes ReplicaSet recreating a healthy replacement within seconds with zero service outage (`Availability Strip: 100%`).

### [5:30 - 7:30] Part 4: Zero-Downtime Rolling Update & Rollback (2 Minutes)
- **Action:** Run a controlled `v1 -> v2 -> v1` rollout (`Rollout Restart` / `kubectl set image` + `Rollout Undo`).
- **Narration:** Highlight Old vs New ReplicaSet progress bars, surge pod warming up `"state": "AVAILABLE"` before terminating old `v1` pods (`maxSurge: 1`, `maxUnavailable: 0`, `preStop: sleep 10`), and instant `Rollout Undo` back to `v1` (`192,078` Phase D6 requests with `0` failures).

### [7:30 - 9:30] Part 5: Optional Node Failover / Drain Demo (2 Minutes)
- **Action:** With `k8s/overlays/demo-failover` (`3` replicas, `30s` tolerations), execute `kubectl drain k3s-worker-3 --ignore-daemonsets --delete-emptydir-data` (or stop VM 103 in Proxmox UI per `docs/DASHBOARD.md` Section 9).
- **Narration:** Watch `k3s-worker-3` flip `NodeNotReady`, evicted pod reschedule cleanly across surviving workers, and `uncordon` / VM restart restore cluster capacity.

---

## 3. Classroom Offline Fallback Flow (`REPLAY` Mode)

If the classroom lacks access to the Proxmox lab LAN (`10.13.130.x`) or Cloudflare tunnel:
1. Launch Dashboard locally in zero-dependency `REPLAY` mode:
   ```powershell
   $env:DASHBOARD_MODE="replay"; $env:ENABLE_COLLECTORS="false"; $env:PYTHONPATH="e:\SICIP\deployment"
   .venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8082
   ```
2. Open `http://127.0.0.1:8082` (`MODE: REPLAY` purple banner active) and step through the 4 saved sessions (`01_hpa_spike`, `02_rolling_update_rollback`, `03_pod_deletion_self_heal`, `04_failover_demo`) using **Play / Pause / Seek / `2x` Speed**, then finish with high-res Phase D8 charts (`results/charts/`).
