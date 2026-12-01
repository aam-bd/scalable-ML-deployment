# Chapter 10: The Full Engineering Dashboard (`dashboard/`, Port `8080`)

Before `dashboard_lite/` (`8090`) was created for quick vivas, the project built a full production-style monitoring & testing console in `dashboard/`. Think of `dashboard/` (`8080`) as an **airplane cockpit**, while `dashboard_lite/` (`8090`) is a **car speedometer**.

## Three Operating Modes (`DASHBOARD_MODE`)

| Mode | Intended User | What It Enables |
| :--- | :--- | :--- |
| **`controller`** | Operator laptop (`127.0.0.1:8080`) | Full unmasked node/pod details, 6 synchronized `uPlot` charts, Visual Load Tester (requires `DASHBOARD_CONTROLLER_TOKEN`), opt-in Safe Actions |
| **`viewer`** | Safe share / demo viewers | Read-only mode: write & loadgen routes return `404`, `/openapi.json` disabled, RFC1918 LAN IPs masked to `10.13.xxx.xxx`, IP rate-limited (`120 RPM`) |
| **`replay`** | Offline classroom / fallback | Plays 4 saved real `.jsonl` cluster recordings from `demo_recordings/` at `0.5x–5x` speed with **zero cluster connection required** |

## What Each Visual Section Shows (`dashboard/frontend/`)

1. **Header & Honesty Controls (`state.js`):** Green/Degraded/Disconnected badge, live SSE stream indicator (`2s/1s` cadence), data-source freshness warning if `k8s_watch` or `metrics-server` (`~20s` interval) goes stale, Window selector (`5m / 15m / 1h / session`), Pause (`Space`), and Projector High-Contrast Mode (`P`).
2. **Nodes, Pod Map & Allocation Bars (`allocation.py`):** Shows `Used | Requested | Allocatable` bars per VM, color+icon Pod states (`Ready`, `ContainerCreating`, `Pending`, `Terminating`, `Failed`), and a 45-second fading "ghost" outline when a Pod disappears during failover/scaling.
3. **6 Synchronized `uPlot` Charts (`charts.js`):** Node CPU %, Node Memory %, Per-Pod CPU %, Replica Count step chart with rollout markers, Synthetic Probe latency, and Per-Pod TF Serving RPS — explicitly rendering blank gaps (no fake smoothing!) across outages.

![Full Dashboard Normal State](assets/01_normal.png)

![Full Dashboard HPA Scaling Up](assets/02_scaling_up.png)

![Full Dashboard Rolling Update](assets/03_rolling_update.png)

![Full Dashboard Visual Load Tester HPA Run](assets/08_loadgen_hpa_full.png)

![Full Dashboard Offline Replay Mode](assets/10_replay_offline.png)

4. **Built-In Visual Load Tester (`dashboard/backend/loadgen/`):** Pre-caches all 60 images (`serving_default` or `serving_tensor`), supports 6 load shapes (`constant`, `ramp`, `step`, `spike`, `sine`, `custom`), caps traffic safely (`250 RPS` / `32` users / `300s`), auto-stops on `>20%` error rate (`10s`), and saves runs under `results/dashboard/runs/`.
5. **Opt-In Safe Cluster Actions (`actions.py`):** Disabled by default (`ENABLE_SAFE_ACTIONS=false`). Uses separate `dashboard-operator` ServiceAccount (`pods delete`, `deployments/scale`) to demonstrate pod self-healing or rollouts cleanly.

## Offline Recordings in `demo_recordings/`

- `01_hpa_spike.jsonl` (`81` frames, `80.2 s` live spike `1 -> 4` pods)
- `02_rolling_update_rollback.jsonl` (`84` frames, `83.5 s`)
- `03_pod_deletion_self_heal.jsonl` (`24` frames, `23.2 s`)
- `04_failover_demo.jsonl` (`54` frames, `53.4 s` — live `kubectl drain k3s-worker-3` evicting & rescheduling Ready in `32.8 s`)

---

**বাংলা সংক্ষেপ (Chapter 10):**
ফুল ড্যাশবোর্ড (`dashboard/`, পোর্ট ৮০৮০) একজন ইঞ্জিনিয়ারের জন্য তৈরি বিস্তারিত মনিটরিং সিস্টেম। এতে `controller`, নিরাপদ `viewer` এবং ইন্টারনেট/ল্যাব ছাড়াও ডেমো দেখানোর জন্য অফলাইন `replay` মোড, ৬টি সিঙ্ক করা গ্রাফ ও ভিজ্যুয়াল লোড টেস্টার রয়েছে।
