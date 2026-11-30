# Phase D9D Final Review: Cross-Mode Footprint & Timed Demo Rehearsal

## 1. Backend Footprint Across All 3 Run Modes (`results/dashboard/footprint_modes.json`)

Measured with `psutil.Process` via `/api/health` on identical code paths:

| Mode | Configuration | Resident Memory (RSS) | CPU (%) | Cluster Collectors Active | Safety Limit (`< 250 MB`) |
|---|---|---:|---:|:---:|:---:|
| **`replay`** | `DASHBOARD_MODE=replay`, `ENABLE_COLLECTORS=false` | **65.23 MB** | **0.0%** | No (0 cluster connections) | PASS |
| **`viewer`** | `DASHBOARD_MODE=viewer`, `ENABLE_SAFE_ACTIONS=false`, rate limit `120 RPM` | **73.35 MB** | **1.0%** | Yes (`k8s_watch`, `metrics`, `tf_serving`, `probe`) | PASS |
| **`controller`** | `DASHBOARD_MODE=controller`, 60-image `PayloadPool` pre-cached in RAM | **108.83 MB** | **0.8%** | Yes (+ LoadGen + Recorder) | PASS |

*(Initial D9A baseline prior to pre-caching 60 tensor payloads in controller mode measured `67.03 MB` RSS; `replay` mode remains at `65.23 MB` RSS).*

---

## 2. Offline Replay Verification (`demo_recordings/`)

All 4 live cluster sessions replay offline in `DASHBOARD_MODE=replay` with `ENABLE_COLLECTORS=false`:

| Session ID | Scenario Demonstrated | Frames | Recorded Duration | Size (KB) |
|---|---|---:|---:|---:|
| `01_hpa_spike` | Open-loop `DEMO LOAD` spike (`15 -> 90 RPS`) driving HPA `1 -> 4` scale-out | 81 | 80.2 s | 5,214.3 |
| `02_rolling_update_rollback` | Zero-downtime rollout (`v1 -> v2`) + Safe Action `Rollout Undo` (`v2 -> v1`) | 84 | 83.5 s | 6,946.8 |
| `03_pod_deletion_self_heal` | Safe Action `delete_pod` -> `Terminating` -> ReplicaSet recreation | 24 | 23.2 s | 1,965.9 |
| `04_failover_demo` | `demo-failover` (`3` replicas, `30s` tolerations) `kubectl drain k3s-worker-3` -> reschedule -> `uncordon` | 54 | 53.4 s | 833.2 |

---

## 3. Timed Demo Script Rehearsal (`docs/DEMO_SCRIPT.md`)

Measured end-to-end execution timings of each live step recorded against the K3s cluster:

| Segment | Planned Slot | Measured Execution Time | Observed Result / Outcome |
|---|---:|---:|---|
| **Part 1:** Overview & Public Gateway | 1:30 | ~1:00 | Live nodes, `100%` availability strips, read-only audit ready |
| **Part 2:** `DEMO LOAD` HPA Spike | 2:30 | `80.2 s` (`01_hpa_spike` / `100.0 s` D9C spike) | HPA scales `1 -> 4` at `199%` CPU; `p99` drops `696 -> 109 ms`, `0` errors |
| **Part 3:** Safe Action Pod Deletion | 1:30 | `23.2 s` (`03_pod_deletion_self_heal`) | `"dashboard action"` logged, ghost tile visible, replacement `Ready` cleanly |
| **Part 4:** Rolling Update & Rollback | 2:00 | `83.5 s` (`02_rolling_update_rollback`) | Surge pods ready before `v1` drain; instant `Rollout Undo` back to `v1` |
| **Part 5:** Node Drain Failover | 2:00 | `53.4 s` (`04_failover_demo`) | `drain` completed in `31.09 s`, replacement `Ready` at `32.8 s`, `100%` probe availability (`11.57–13.74 ms`), `uncordon` restored |
| **Total Live Active Demo Time** | **9:30** | **~5:00 runtime + 3:30 narration (~8:30 total)** | Fits comfortably inside 8–10 minute podium window |

### Simplifications & Lessons Noted
1. **Default Safe Actions Off (`ENABLE_SAFE_ACTIONS=false`):** Keep safe actions strictly off by default in `.env`; only export `K8S_ACTIONS_TOKEN` into an ephemeral shell session when presenting Parts 3 & 4 live, or use `kubectl` CLI + watch-only `controller`.
2. **Pre-Warming HPA/Rollout Overlays:** Applying `tier3-hpa` ahead of stepping up eliminates waiting 15s for initial `metrics-server` scrape during Part 2.
3. **2x Replay Fallback:** If classroom network drops, `REPLAY` mode at `2x` speed steps through all 4 recorded sessions (`240.3 s` total raw footage) in ~2 minutes of crisp narration.
4. **Honest Proxmox Constraint:** Planned `kubectl drain` failover (`31.09 s` eviction + `Ready` at `32.8 s`, `100%` probe uptime) was executed and timed live; abrupt VM stop (`Proxmox UI -> Stop`) relies on Kubernetes' `~40 s` `node-monitor-grace-period` + configured `30 s` `tolerationSeconds` (`~70 s` total) and stays strictly manual for operator safety.
