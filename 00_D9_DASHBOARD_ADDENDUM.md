# D9 Addendum: Live cluster dashboard and visual load tester

> Read together with `00_DEPLOYMENT_SPEC.md`. Where this addendum is stricter, follow this addendum. Phases: D9A, D9B, D9C, D9D.

## 1. Goal

Build a small custom dashboard that shows, live, how the K3s cluster serves the model: node and pod resource use, allocation vs usage, pod scheduling and rescheduling, autoscaling and rollouts, service up/down, and a built-in load tester whose results are visualized next to the cluster's reaction.

Non-goals: replacing Locust for benchmarks, controlling Proxmox or VMs, installing Prometheus/Grafana, any cluster-wide admin access.

## 2. Architecture

```text
Browser (laptop / classroom screen)
   | HTTP + server-sent events
   v
Dashboard app (FastAPI backend + static HTML/JS frontend), two run modes:
  controller mode : monitor + load tester + optional safe actions. LAN or localhost only, token required.
  viewer mode     : monitor only. Write and control routes are NOT registered. Safe to put behind the tunnel.
   |  Kubernetes API (read-only ServiceAccount token, kept server-side)
   |  NodePort (synthetic probe, demo load)
   v
K3s cluster (TF Serving pods, HPA, metrics-server)
```

Default placement: controller mode on the laptop (separate machine from the cluster, so the load generator does not steal server CPU), viewer mode on the ops VM (Docker Compose).

## 3. Data sources and their honest limits

| Data | Source | Resolution |
|---|---|---|
| Nodes, pods, events, deployments, replicasets, HPA | Kubernetes watch streams | Real time |
| Node and pod CPU / memory | metrics-server (`metrics.k8s.io`) | About 15 s. Show this on screen. |
| Per-pod TF Serving model state and request counters | TF Serving monitoring endpoint through the API server pod proxy | Polled every 5 s |
| Service availability and latency | Synthetic probe through the NodePort, 1 request per second | 1 s |
| Allocation | Computed: allocatable, sum of requests, sum of limits, used | Same as the sources above |

## 4. Rules (apply to all D9 phases)

1. **Do not change earlier results.** Do not modify benchmark overlays, raw results or charts from D4 to D8. New manifests go in new files or overlays.
2. **Least privilege.** A dedicated ServiceAccount with a read-only Role (get/list/watch on nodes, pods, events, deployments, replicasets, HPAs, services, endpoints; read `metrics.k8s.io`; `pods/proxy` get limited to the project namespace). No secrets access, no cluster-admin, no exec, no Proxmox access. Verify with `kubectl auth can-i --list --as=system:serviceaccount:<ns>:<sa>` and save the output.
3. **Viewer mode is read-only by construction.** The control, load-test and action routes must not exist in viewer mode (test it by listing all routes and trying every method). Mask node IPs. Rate-limit. Credentials never reach the browser.
4. **Demo load is not a benchmark.** Label every dashboard load run "DEMO LOAD" in the UI and exports. Never use its numbers in the benchmark chapters of the report (only in the validation section against Locust).
5. **Load safety.** Hard caps from environment variables (max RPS, max users, max duration, default 5 minutes), one active test at a time, a stop button that always works, automatic stop if the error rate stays above 20% for 10 seconds, confirmation above a configurable RPS.
6. **Offline first.** All JS, CSS and fonts vendored locally. No CDN. It must work with no internet.
7. **No fake data.** Never smooth, invent or simulate values. Show source timestamps, a "stale" badge when data is older than twice its expected interval, and a clear "disconnected" state. The only non-live data allowed is replay mode, which must be labeled "REPLAY" everywhere.
8. **Low footprint.** Measure the dashboard's own CPU and memory and the extra load on the Kubernetes API server (compare k3s-server CPU with and without it). Target under 250 MB for the backend.
9. **Secrets.** Tokens only in untracked `.env` files. Never log them or show them in the UI.
10. **Scope and progress.** Do only the current phase. Add D9 rows to `PROGRESS.md` in D9A and update at the end of each phase.

## 5. Added repository structure

```text
dashboard/
├── backend/        # app.py, collectors/, store.py, loadgen/, actions.py, auth.py, replay.py, tests/
├── frontend/       # index.html, js/, css/, vendor/
├── Dockerfile
└── docker-compose.yml     # profiles: controller, viewer
k8s/dashboard-rbac/        # serviceaccount.yaml, readonly-role.yaml, actions-role.yaml (optional, off by default)
k8s/overlays/demo-failover/
results/dashboard/         # data validation, load tester validation, footprint, recordings
demo_recordings/           # recorded sessions for replay mode
docs/DASHBOARD.md
```
