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

## 6. Empirical Footprint & Validation Summary (Phase D9A)

Measured in `results/dashboard/footprint.json` and `results/dashboard/data_validation.md`:
- **Backend Memory Footprint:** **`67.03 MB` RSS** (well below the `250 MB` limit) and **`1.7%` CPU**.
- **`k3s-server` Control Plane Impact:** Averaged `23.2 m` CPU without dashboard polling vs. `111.0 m` (`5%`–`6%` of 2 vCPU) with all watch streams, `metrics-server` polling, and 5s `pods/proxy` scraping active (`+87.8 m` delta).
- **Accuracy vs. `kubectl`:** Node allocatable, pod CPU/memory requests (`500m`/`384Mi`) and limits (`1000m`/`768Mi`), and `metrics-server` usage matched `kubectl describe node` and `kubectl top` exactly within the observed `20.0 s` metrics refresh window.
