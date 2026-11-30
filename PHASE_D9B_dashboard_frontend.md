# Phase D9B: Dashboard UI

You are starting Phase D9B of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `00_D9_DASHBOARD_ADDENDUM.md`
3. `PROGRESS.md` (confirm D9A is complete; if not, stop and tell me)

Write a short plan (including the layout and the chart library you will vendor) and wait for my approval. Do only this phase.

## Tasks

1. **Tech.** Static HTML/JS served by the backend. No build step unless you justify it. Vendor a small chart library (for example uPlot or Chart.js) locally. No CDN, no external fonts. It must work offline.
2. **Header.** Cluster status, mode (CONTROLLER, VIEWER or REPLAY), connection state, last update time, and the metrics resolution per source.
3. **Nodes.** One card per node: Ready or NotReady, pod count, and CPU and memory shown as a stacked bar: used, requested, allocatable.
4. **Pod map.** Pods as tiles grouped by node, with state shown by color **and** icon (Pending, ContainerCreating, Running, Ready, Terminating, Failed). Tooltip: name, image tag, model version, CPU and memory use, requests and limits, restarts, age. Animate pods appearing and disappearing, and keep a short ghost trail of removed pods so rescheduling is visible.
5. **Workload panel.** Deployment replicas (desired, current, ready, updated), HPA current CPU vs target with min and max markers, the last scaling event, and rollout progress as old vs new ReplicaSet counts.
6. **Charts** with a time-window selector (5 min, 15 min, 1 h, session) and pause: node CPU and memory, per-pod CPU, replica count as a step chart with scale events and rollout markers, synthetic probe latency, and request share per pod.
7. **Availability.** An uptime strip for the service (from the probe) and for each node, plus the current availability percentage over the selected window.
8. **Event timeline.** Readable event lines (Scheduled, Pulled, Started, Killing, Unhealthy, ScalingReplicaSet, SuccessfulRescale, NodeNotReady) with filters, linked to the charts by time.
9. **Details.** Clicking a node or pod opens a detail panel with its history.
10. **Presentation mode.** One key press switches to a large-font, high-contrast layout with only the essential panels, readable on a projector at 1280x720 and 1920x1080.
11. **Honesty features.** Stale badges, a disconnected banner, and timestamps. Nothing is interpolated or smoothed.
12. **Verification.** Render and check these scenarios from recorded fixtures: normal, scaling up, rolling update, node NotReady, backend disconnected. Capture screenshots into `results/dashboard/screenshots/` with a headless browser if available; if not, say so and I will check by hand. Then confirm live behavior on the real cluster by scaling 1 to 4 and back, and a rolling update, both through the manifests.

## Do NOT

- Add the load tester or any action buttons (D9C and D9D).
- Use any external network resource.
- Show node IPs or tokens in the page source of viewer mode.

## Gate

All five scenarios render correctly, the live scale and rollout tests update the UI correctly, the page works with the laptop's internet disconnected, and `PROGRESS.md` is updated.
