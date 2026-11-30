# Phase D9D: Safe actions, failover demo, viewer mode, replay and documentation

You are starting Phase D9D (final) of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `00_D9_DASHBOARD_ADDENDUM.md`
3. `PROGRESS.md` (confirm D9C is complete; if not, stop and tell me)

Write a short plan and wait for my approval. Do only this phase. Ask before every step that changes cluster permissions or exposes anything publicly.

## Tasks

1. **Optional safe actions** (controller mode only, token required, **off by default**, a separate Role in `k8s/dashboard-rbac/actions-role.yaml` limited to the project namespace): delete one pod (self-healing demo), scale the Deployment within 1 to 5 (warn on screen that an active HPA will override a manual scale), trigger a rollout restart, rollout undo. Each needs a confirmation, is written to an audit log, and appears in the event timeline as a "dashboard action". No exec, no node drain or cordon, no other resources. Save the `kubectl auth can-i --list` output for this Role.
2. **Failover demo overlay** (`k8s/overlays/demo-failover/`, new overlay, nothing else changed): 3 or 4 replicas, `topologySpreadConstraints` to spread pods across workers, and a short `tolerationSeconds` (about 30 s) for the not-ready and unreachable node taints so pods are rescheduled quickly. Document that the default is about 5 minutes and why the demo uses a shorter value.
3. **Node-failure and drain demo notes.** Write step-by-step instructions (in `docs/DASHBOARD.md`) for **me** to run: stop one worker VM from the Proxmox UI and start it again afterwards, and `kubectl drain` and `uncordon` from the terminal. The dashboard only watches. You must not run any Proxmox or VM-level command. Record the measured timeline (NotReady, eviction, new pod Ready, service availability) from a rehearsal that I run while the dashboard is open; I will tell you when it is done.
4. **Viewer mode.** Compose profile `viewer` on the ops VM. Verify by script that every control, load-test and action route is absent (list all routes and try every HTTP method), that node IPs are masked, that rate limiting works, and that no credential appears in any response. With my approval, add a second tunnel route (a separate quick tunnel or hostname) pointing **only** at the viewer. Record the result in `results/dashboard/viewer_security.md`. Never expose controller mode.
5. **Session recording and replay.** Record the live stream to a file, and add a replay player in the same UI, clearly labeled "REPLAY" with play, pause and speed controls. Record at least four sessions with me: an HPA spike, a rolling update with rollback, a pod deletion, and the failover demo. Save them in `demo_recordings/`. Replay must work without any cluster connection.
6. **Documentation.**
   - `docs/DASHBOARD.md`: architecture, data sources and their resolution, permissions, how to run each mode, troubleshooting, limitations.
   - Update `docs/DEMO_SCRIPT.md` with an 8 to 10 minute dashboard-centered flow (cluster overview, load spike with HPA reaction, pod deletion, rolling update, optional node failover) and a fallback flow using replay mode if the classroom network cannot reach the server.
   - Update `docs/PRESENTATION_OUTLINE.md` with the dashboard slides and an honest limitations slide (demo load is not a benchmark, metrics resolution, single host).
   - Add a dashboard section to `README.md` and update `docs/claims_check.md` for every new numeric claim.
7. **Final review.** Run the footprint measurement again with all modes. Run a full rehearsal of the demo script with timing and note what to simplify. Report anything that did not work.

## Do NOT

- Run commands on Proxmox or any VM, or stop any VM yourself.
- Enable actions by default or expose controller mode anywhere.
- Change the benchmark overlays, raw results or earlier charts.

## Gate

The viewer security test passes, the actions Role is audited and off by default, the four recordings replay offline, the documentation and demo script exist, the rehearsal is timed, and `PROGRESS.md` is updated.
