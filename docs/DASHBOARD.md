# Live Cluster Dashboard Architecture & Operations (`docs/DASHBOARD.md`)

This document specifies the design, least-privilege RBAC configuration, token management, allocation mathematics, and empirical footprint of the custom K3s ML Cluster Dashboard (`00_D9_DASHBOARD_ADDENDUM.md`).

---

## 1. Run Modes & Least-Privilege Architecture

The FastAPI backend (`dashboard/backend/app.py`) operates in two strict modes selected by `DASHBOARD_MODE`:
- **`controller` mode:** Intended for the operator laptop on the local LAN (`127.0.0.1:8080`). Provides full unmasked cluster state and telemetry streams.
- **`viewer` mode:** Strictly read-only by construction (no write/control routes registered, OpenAPI `/docs` disabled, node/pod IPv4 addresses masked as `10.13.xxx.xxx`). Safe for deployment behind a tunnel on the `ops` VM.

### Read-Only Kubernetes RBAC (`k8s/dashboard-rbac/`)
- **ServiceAccount:** `dashboard-reader` in namespace `default` (`serviceaccount.yaml`).
- **Cluster-Scoped Permissions (`ClusterRole/dashboard-cluster-reader`):** `get`, `list`, `watch` on `nodes`; `get`, `list` on `nodes.metrics.k8s.io`.
- **Namespace-Scoped Permissions (`Role/dashboard-ns-reader`, `default` only):** `get`, `list`, `watch` on `pods`, `events`, `services`, `endpoints`, `deployments.apps`, `replicasets.apps`, `horizontalpodautoscalers.autoscaling`; `get`, `list` on `pods.metrics.k8s.io`; `get` on `pods/proxy`.
- **Explicit Exclusions:** Zero permissions on `secrets`, `pods/exec`, write verbs (`create`, `patch`, `update`, `delete`), or non-project namespaces (`kube-system`). Verified in `results/dashboard/rbac_audit.txt`.

---

## 2. Token Creation & Rotation Procedure

> **Security Rule:** Bearer tokens must live exclusively in untracked `dashboard/.env` files and are never committed, logged, or returned in API payloads.

### Creating or Rotating the Bounded Token
1. Apply the RBAC manifests (one-time setup):
   ```bash
   kubectl apply -f k8s/dashboard-rbac/serviceaccount.yaml
   kubectl apply -f k8s/dashboard-rbac/readonly-role.yaml
   ```
2. Issue a time-bounded ServiceAccount token (e.g., 30 days / `720h`) and store it directly in `dashboard/.env`:
   ```bash
   # Extract cluster CA into untracked .pem file
   kubectl config view --raw -o jsonpath='{.clusters[0].cluster.certificate-authority-data}' | base64 -d > dashboard/.k3s-ca.pem
   # Write token without printing to terminal history
   TOKEN=$(kubectl create token dashboard-reader -n default --duration=720h)
   ```
3. To rotate an exposed or expiring token, run `kubectl create token dashboard-reader -n default --duration=720h`, replace `K8S_TOKEN` in `dashboard/.env`, and restart the dashboard process/container. Old short-lived tokens automatically expire without modifying cluster state.

---

## 3. Data Sources, Resolutions & Staleness Rules

| Collector | Source Endpoint | Expected Cadence | Stale Threshold (`> 2x`) |
|:---|:---|:---:|:---:|
| `k8s_watch` | K8s API watch streams (`nodes`, `pods`, `events`, `deployments`, `replicasets`, `hpas`, `services`, `endpoints`) | Real-time (30s heartbeat) | `> 60 s` |
| `metrics_server` | `/apis/metrics.k8s.io/v1beta1/{nodes,namespaces/default/pods}` | ~15 s poll (observed `20.0 s`) | `> 30 s` |
| `tf_serving_proxy` | `/api/v1/namespaces/default/pods/<pod>:8501/proxy/{v1/models/classifier,monitoring/prometheus}` | 5 s poll | `> 10 s` |
| `synthetic_probe` | `POST http://10.13.130.137:30501/v1/models/classifier:predict` (`serving_default`) | 1 s probe | `> 2 s` |

Each source transitions to `"disconnected"` upon 2 or more consecutive request/stream failures while preserving cached state and automatically reconnecting with exponential backoff (`1s -> 2s -> 4s ... -> 30s`).

---

## 4. Allocation Mathematics (`dashboard/backend/allocation.py`)

### Unit Normalization
- **CPU (`parse_cpu_millicores`):**
  - `"500m"` $\to 500.0\text{ m}$
  - Whole/decimal cores (`"3"`, `"2.5"`) $\to \text{val} \times 1000.0\text{ m}$
  - Nanocores (`"250000n"` from `metrics-server`) $\to \text{val} / 10^6\text{ m}$
  - Microcores (`"1500u"`) $\to \text{val} / 10^3\text{ m}$
- **Memory (`parse_memory_mib`):**
  - Binary SI (`Ki`, `Mi`, `Gi`, `Ti`) normalized to MiB ($\text{Ki} / 1024$, $\text{Mi} \times 1$, $\text{Gi} \times 1024$).
  - Decimal SI (`k`, `M`, `G`) converted via $10^{3k} / 1024^2$.

### Effective Pod & Node Accounting
Following Kubernetes scheduler semantics:
$$\text{EffectivePodResource} = \max\left(\sum_{c \in \text{containers}} R(c),\; \max_{ic \in \text{initContainers}} R(ic)\right)$$

For each node $n$, aggregating strictly across scheduled pods where $\text{phase} \notin \{\text{Succeeded}, \text{Failed}\}$:
- `requests_cpu_m` $= \sum_{p \in \text{pods}(n)} \text{EffectiveRequestCPU}(p)$
- `limits_cpu_m` $= \sum_{p \in \text{pods}(n)} \text{EffectiveLimitCPU}(p)$
- `requests_cpu_pct` $= \frac{\text{requests\_cpu\_m}}{\text{allocatable\_cpu\_m}} \times 100$
- `used_cpu_pct` $= \frac{\text{used\_cpu\_m}}{\text{allocatable\_cpu\_m}} \times 100$

---

## 5. SQLite History Retention & Downsampling

`SQLiteHistoryStore` (`dashboard/backend/store.py`) persists `metrics_history` and append-only `events_log` using WAL mode:
- **Retention:** Rows older than `24 hours` (`86,400 s`) are pruned automatically.
- **Downsampling:** High-resolution metrics (`1s` probe, `5s` TF Serving, `15s` metrics-server) older than `1 hour` (`3,600 s`) are aggregated into `60-second` bucket averages (`resolution_sec = 60`).

---

## 6. Empirical Footprint & Validation Summary (Phase D9A–D9D)

Measured in `results/dashboard/footprint.json`, `results/dashboard/data_validation.md`, and `results/dashboard/loadgen_validation.md`:
- **Backend Memory Footprint:** **`67.03 MB` RSS** (well below the `250 MB` limit) and **`1.7%` CPU**.
- **`k3s-server` Control Plane Impact:** Averaged `23.2 m` CPU without dashboard polling vs. `111.0 m` (`5%`–`6%` of 2 vCPU) with all watch streams, `metrics-server` polling, and 5s `pods/proxy` scraping active (`+87.8 m` delta).
- **Accuracy vs. `kubectl`:** Node allocatable, pod CPU/memory requests (`500m`/`384Mi`) and limits (`1000m`/`768Mi`), and `metrics-server` usage matched `kubectl describe node` and `kubectl top` exactly within the observed `20.0 s` metrics refresh window.

---

## 7. Opt-In Safe Cluster Actions (`actions-role.yaml`, OFF by Default)

Write permissions are isolated from `dashboard-reader` inside `k8s/dashboard-rbac/actions-role.yaml`:
- **ServiceAccount / Role:** `dashboard-operator` bound strictly in namespace `default` to `Role/dashboard-safe-actions` (`pods`: `get, list, delete`; `deployments` & `deployments/scale`: `get, list, patch, update`; `replicasets`: `get, list`).
- **Explicit Exclusions:** Zero permissions on `nodes` (`drain`/`cordon`), `secrets`, `pods/exec`, or `kube-system`. Verified in `results/dashboard/actions_rbac_audit.txt`.
- **Opt-In Activation:** `ENABLE_SAFE_ACTIONS` defaults to `false`. Actions appear in UI and API routes (`/api/actions/*`) **only** when `DASHBOARD_MODE=controller`, `ENABLE_SAFE_ACTIONS=true`, and both `DASHBOARD_CONTROLLER_TOKEN` and `K8S_ACTIONS_TOKEN` (from `dashboard-operator`) are set in untracked `dashboard/.env`.
- **Audit Log & Guardrails:** Every action requires a `<dialog>` confirmation, scales only within `[1, 5]` (displaying an inline warning if `classifier-hpa` is active), appends to `results/dashboard/actions_audit.jsonl`, and injects a `"dashboard action"` event in the timeline.

---

## 8. How to Run All 3 Modes (`controller`, `viewer`, `replay`)

1. **Controller Mode (Laptop on Local LAN):**
   ```powershell
   $env:DASHBOARD_MODE="controller"
   $env:PYTHONPATH="e:\SICIP\deployment"
   .venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8080
   ```
2. **Viewer Mode (`ops` VM or Read-Only Compose Profile):**
   ```bash
   cd dashboard
   docker compose --profile viewer up -d --build
   ```
   - Disables `/docs`, `/openapi.json`, `/api/loadtest/*`, `/api/actions/*`, `/api/recording/*`, `/api/replay/*`.
   - Masks node, pod, registry (`10.13.xxx.xxx`), and event RFC1918 IPv4 literals and enforces sliding-window per-IP rate limiting (`VIEWER_RATE_LIMIT_RPM=120` -> HTTP `429`).
3. **Offline Replay Mode (Zero Cluster Connection Required):**
   ```powershell
   $env:DASHBOARD_MODE="replay"
   $env:ENABLE_COLLECTORS="false"
   $env:PYTHONPATH="e:\SICIP\deployment"
   .venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8082
   ```
   Or via Docker Compose: `docker compose --profile replay up -d`. Open `http://127.0.0.1:8082`, select a saved `.jsonl` session from `demo_recordings/` (or load a local `.jsonl` file), and use **Play / Pause / Scrubber / `0.5x–5x` Speed**.

---

## 9. Failover Demo Overlay & Node Failure / Drain Instructions (Operator Steps)

`k8s/overlays/demo-failover/` configures `replicas: 3`, `topologySpreadConstraints` across `kubernetes.io/hostname`, and **`tolerationSeconds: 30`** for `node.kubernetes.io/not-ready` and `node.kubernetes.io/unreachable` (vs Kubernetes' default **`300 s` / 5 minutes**) so pod eviction and rescheduling complete live inside a classroom demonstration.

> **Important Rule:** Always execute Proxmox VM shutdowns and `kubectl drain`/`uncordon` manually from Proxmox UI / terminal while watching the dashboard. Never expose hypervisor actions in the dashboard backend.

### Procedure A: Planned Maintenance (`kubectl drain` & `uncordon`)
1. Apply the failover overlay and confirm pods spread across workers:
   ```powershell
   kubectl apply -k k8s/overlays/demo-failover
   kubectl get pods -l app=classifier-serving -o wide
   ```
2. Pick one worker hosting a pod (e.g., `k3s-worker-3`) and start recording in the dashboard (`04_failover_demo`), then drain cleanly:
   ```powershell
   kubectl drain k3s-worker-3 --ignore-daemonsets --delete-emptydir-data
   ```
3. Watch in the dashboard: `Service NodePort Probe` stays `100%`, evicted pod transitions `Terminating -> Ghost`, replacement schedules onto a surviving node, and transitions `ContainerCreating -> Ready`.
4. Restore scheduling afterward:
   ```powershell
   kubectl uncordon k3s-worker-3
   ```
   **Measured Live Rehearsal (`demo_recordings/04_failover_demo.jsonl`, `54` frames):**
   - `T+0.0 s`: `kubectl drain k3s-worker-3 --ignore-daemonsets --delete-emptydir-data --force` issued while 3 pods ran across `k3s-server` (`2vhxj`), `k3s-worker-1` (`87ds7`), and `k3s-worker-3` (`p85tp`).
   - `T+31.09 s`: Drain completed (`p85tp` evicted with `preStop` drain hook); replacement pod `hzb9b` scheduled onto healthy `k3s-worker-2`.
   - `T+32.80 s`: Deployment reached `3/3 Ready` with `100%` `synthetic_probe` availability (`11.57–13.74 ms` NodePort latency, `0` dropped probes).
   - `T+40 s+`: `kubectl uncordon k3s-worker-3` restored scheduling cleanly.

### Procedure B: Unplanned Node Loss (Proxmox UI VM Stop & Restart)
1. Ensure `demo-failover` overlay (`tolerationSeconds: 30`) is active and the dashboard is open + recording.
2. In **Proxmox VE Web UI (`https://10.13.130.18:8006`)**, select **VM 103 (`k3s-worker-3`) -> Stop** (simulates abrupt host power loss).
3. Observe exact cluster timeline on the dashboard:
   - **`T+0 s`:** VM stops; existing `1/1` pods on surviving workers (`k3s-worker-1`, `k3s-worker-2`) continue serving traffic.
   - **`T+40 s` (`node-monitor-grace-period`):** Node `k3s-worker-3` flips `Ready -> NodeNotReady` (banner + `NodeNotReady` marker).
   - **`T+70 s` (`+30 s` `tolerationSeconds`):** Node lifecycle controller marks pod on `k3s-worker-3` `Terminating`, ReplicaSet spawns replacement on a healthy worker, and pod reaches `Ready` (~`2.7 s` startup).
4. In **Proxmox VE Web UI**, click **Start** on **VM 103 (`k3s-worker-3`)** and verify all 4 nodes return `Ready`.

---

## 10. Troubleshooting & Honest Limitations

- **Troubleshooting:**
  - *401 on Load Test / Actions:* Ensure `DASHBOARD_CONTROLLER_TOKEN` in `.env` matches the Controller Token field in the UI (`sessionStorage`).
  - *503 on Actions:* Set `ENABLE_SAFE_ACTIONS=true` and populate `K8S_ACTIONS_TOKEN` from `kubectl create token dashboard-operator -n default`.
  - *SSE Shows Gaps / `STALE`:* Real outages or API disconnects inject explicit `null` gaps (`spanGaps: false`); check K3s API reachability and `metrics-server` health.
- **Limitations:**
  - **Demo Load != Formal Benchmark:** Browser-driven `DEMO LOAD` shares the laptop LAN and single-process event loop; use headless Phase D4–D6 Locust sweeps for reproducible saturation research.
  - **Metrics Resolution:** `metrics-server` refreshes on ~`15–20 s` windows, whereas `k8s_watch` streams sub-second and `synthetic_probe` ticks every `1 s`.
  - **L4 Keep-Alive Stickiness:** With HTTP keep-alive ON, new HPA or replacement pods receive less traffic until existing pooled connections recycle or new requests arrive.
  - **Single Hypervisor Testbed:** VMs share one Proxmox physical host, so VM stop tests simulate node-level K8s control-plane eviction behavior cleanly while sharing underlying host memory/CPU.
