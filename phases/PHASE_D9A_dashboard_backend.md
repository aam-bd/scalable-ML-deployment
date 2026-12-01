# Phase D9A: Dashboard backend, read-only access and data validation

You are starting Phase D9A of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `00_D9_DASHBOARD_ADDENDUM.md` (stricter rules for D9)
3. `PROGRESS.md` (confirm D1 to D8 are complete and the cluster is healthy on `v1`; if not, stop and tell me)

Write a short plan and wait for my approval before executing. Do only this phase. Add the D9 rows to `PROGRESS.md`.

## Tasks

1. **Read-only access.** Create `k8s/dashboard-rbac/` (ServiceAccount, read-only Role and bindings as in the addendum). Create a token for the dashboard (document how and how to rotate it), store it only in an untracked `.env`, and save the `kubectl auth can-i --list` output to `results/dashboard/rbac_audit.txt`.
2. **Collectors** (`dashboard/backend/collectors/`), each with automatic reconnect and backoff:
   - Kubernetes watches for nodes, pods, events, deployments, replicasets, HPAs.
   - metrics-server polling for node and pod usage (record the observed update interval, do not assume it).
   - Per-pod TF Serving model state and request counters through the API server pod proxy, every 5 s.
   - Synthetic probe through the NodePort once per second using a small fixed payload (`serving_default`), recording latency and success.
3. **State and history.** Normalize into one in-memory state model, and store history in SQLite (retention 24 h, with downsampling for older data). Keep an append-only event log. Every record carries its source timestamp.
4. **Allocation model.** Per node: allocatable CPU and memory, sum of pod requests, sum of limits, current usage. Per pod: request, limit, usage. Document the formulas in `docs/DASHBOARD.md`.
5. **API.** `GET /api/snapshot`, `GET /api/history?metric=&window=`, `GET /api/events`, `GET /api/stream` (server-sent events), `GET /api/health`. Every payload includes data timestamps and the resolution of each source. No write routes in this phase.
6. **Failure behavior.** If the Kubernetes API or metrics-server is unreachable, report a clear "disconnected" or "stale" state per source, keep serving what is known, and reconnect automatically. The backend must not crash.
7. **Packaging.** `Dockerfile` and `docker-compose.yml` with `controller` and `viewer` profiles (only the monitoring parts exist in this phase). A minimal page that shows the raw stream is enough to verify the data.
8. **Validation** (record in `results/dashboard/data_validation.md`, using real commands): compare the backend's node allocation numbers, pod requests, replica counts and usage against `kubectl describe node`, `kubectl get pods -o wide` and `kubectl top`. Then change the cluster **through the manifests** (scale 1 to 4 and back, one rolling update) and confirm the backend reports each change and the matching events, with the measured delay for each.
9. **Footprint.** Measure the backend's CPU and RAM, and the k3s-server CPU with and without the dashboard polling. Save to `results/dashboard/footprint.json`.
10. **Tests.** Unit tests for the allocation math and state normalization using recorded fixtures from the real cluster (save the fixtures).

## Do NOT

- Add any write access, action or load generator.
- Change anything in earlier overlays or results.
- Start the UI work (that is D9B).

## Gate

The read-only audit exists, the data validation matches `kubectl` within the metrics resolution, the backend survives a simulated API disconnect, the footprint is measured, and `PROGRESS.md` is updated.
