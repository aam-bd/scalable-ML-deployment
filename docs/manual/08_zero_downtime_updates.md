# Chapter 8: Zero-Downtime Model Updates & Safety Rollback

Updating an AI model in production should never show users an error screen—not even for 1 second. Phase D6 (`k8s/overlays/rollout/deployment.yaml` and `loadtest/run_d6_rollout.py`) proved zero-downtime deployment across **192,078 live requests with `0` failures (`0.000%` error rate)**.

## Four Safety Settings That Protect Active Users

| Setting in `k8s/overlays/rollout/deployment.yaml` | Value | Plain Meaning |
| :--- | :---: | :--- |
| **`maxSurge`** | `1` | Start `1` extra new Pod *before* stopping any old Pod |
| **`maxUnavailable`** | `0` | **Never** let working capacity drop below `3` Ready Pods |
| **`minReadySeconds`** | `10` | New Pod must stay healthy for `10 s` before Kubernetes touches the next old Pod |
| **`lifecycle.preStop`** | `sleep 10` | Before stopping an old Pod, wait `10 s` so finishing requests complete while `iptables` stops sending new traffic |

## Three Phase D6 Experiments (`results/tables/d6_summary.md`)

Continuous `~110 RPS` (~50% of cluster capacity) ran nonstop while executing:

1. **R1 — Rolling Update (`v1 -> v2`, 3 repeats):**
   - `93,153` requests, mean rollout duration `37.2 s`, `0` failures (`0.00%`).
   - Baseline `p95`: `48.5 ms` -> Transition `p95`: `49.6 ms` (**practically unchanged**).
2. **R2 — Instant Rollback (`v2 -> v1`, 3 repeats):**
   - `44,714` requests, mean rollback duration `37.7 s`, `0` failures (`0.00%`).
   - Baseline `p95`: `61.8 ms` -> Transition `p95`: `63.3 ms`.
3. **R3 — Broken `v3` Negative Safety Test (3 repeats):**
   - Deployed `classifier-serving:v3` (intentionally corrupted model file).
   - Over `90.7 s` (`54,211` requests), Kubernetes created the broken `v3` Pod, its Readiness Probe noticed the model never became `"AVAILABLE"`, `maxUnavailable: 0` refused to delete any healthy `v1` Pod, and **`0` user requests ever reached the broken Pod** (`0` failures)! Running `rollout undo` removed the stalled `v3` Pod cleanly.

![Rolling Update Timeline](assets/d6_rolling_update_timeline.png)

---

**বাংলা সংক্ষেপ (Chapter 8):**
মডেল আপডেট (`v1 -> v2`), রোলব্যাক (`v2 -> v1`), এমনকি নষ্ট ইমেজ (`v3`) দিলেও `maxUnavailable: 0`, `minReadySeconds: 10`, এবং `preStop: sleep 10`-এর কারণে ১,৯২,০৭৮টি রিকোয়েস্টের একটিও ফেইল করেনি। নষ্ট `v3` Pod কখনোই ইউজার ট্রাফিক পায়নি।
