# Chapter 7: Automatic Scaling Under Spikes (`HPA` Elasticity)

Running `4` pods 24 hours a day wastes electricity and CPU when only 1 or 2 people visit the site. Running `1` pod all day crashes latencies during a sudden rush. **HPA (Horizontal Pod Autoscaler)** solves this automatically (`k8s/overlays/tier3-hpa/hpa.yaml`).

## Our HPA Configuration Rules

- **Range:** `minReplicas: 1`, `maxReplicas: 5`
- **Trigger Target:** Average Pod CPU utilization **`50%`** of requested CPU (`500m`)
- **Scale-Down Cooldown:** `stabilizationWindowSeconds: 60` (waits 60 seconds after CPU drops before deleting extra pods so minor dips do not cause rapid pod flapping)

## Phase D5 15-Minute Spike Experiment (`results/tables/d5_*.md`)

`loadtest/run_d5_hpa.py` tested a 900-second curve across **3 HPA repeats + 1 static baseline** (`627,267` total requests, **`0` failures / `0.000%` error rate**):
- **Minutes 0–3:** Warm-up at `2` concurrent users (`1` Pod handles it easily)
- **Minutes 3–9:** Sudden spike to `16` concurrent users (single Pod CPU jumps near `200%` of its `500m` request)
- **Minutes 9–15:** Cooldown back to `2` concurrent users

### Measured Elasticity Timeline & Pod Startup Speed

| Metric (Mean Across 3 HPA Repeats) | Measured Value | What Happens Behind the Scenes |
| :--- | :---: | :--- |
| **Spike to HPA Decision** | **`3.7 s`** (`3.2–4.3 s`) | `metrics-server` + HPA controller detect high CPU and ask for `5` replicas |
| **New Pod Total Boot (`15` pods)** | **`2.7 s`** average | Scheduling `0.0 s` + Container init `0.5 s` + SavedModel load & probe `2.1 s` |
| **Latency `p95 <= 100 ms` Recovery** | **`11.0 s`** | Combined time for HPA decision + Pod boot + traffic spreading across new Pods |
| **Replica Oscillation** | **`None`** | Scaled cleanly `1 -> 5` with zero flapping |
| **Compute Cost Savings vs Static Baseline** | **`-6.3%`** (`4,061.7` vs `4,335.8` replica-sec) | Used fewer Pod-seconds overall (with temporary `11s` latency spike during boot) |

![HPA Elasticity Timeline](assets/d5_hpa_elasticity_timeline.png)

![Pod Startup Phase Breakdown](assets/d5_pod_startup_breakdown.png)

## Why Did HPA Not Always Drop All the Way to `1` Pod Immediately During Cooldown?

Look closely at `results/tables/d5_summary.md` and `PROGRESS.md` (an important real-world finding!):
Even after traffic dropped back to `2` users, Locust kept **persistent HTTP keep-alive TCP connections** open (`wait_time = constant(0)`). Because Kubernetes NodePort (`iptables`) routes at the **L4 TCP connection** level, those 2 long-lived TCP streams stayed pinned onto 2 Pods at high CPU (`~80%` average across 2.5 effective CPU requests), keeping HPA from shrinking all the way to `1` until the active stream ended. Once connections closed cleanly, HPA returned to `1` pod after the 60s window.

---

**বাংলা সংক্ষেপ (Chapter 7):**
HPA (`CPU 50%`, ১ থেকে ৫ Pod) ট্রাফিক হঠাৎ বাড়লে গড়ে মাত্র `3.7` সেকেন্ডে সিদ্ধান্ত নেয়, `2.7` সেকেন্ডে নতুন Pod তৈরি করে এবং `11.0` সেকেন্ডের মধ্যে `p95` ল্যাটেন্সি আবার ১০০ ms-এর নিচে নামিয়ে আনে। এতে মোট ৬,২৭,২৬৭টি রিকোয়েস্টের একটিও ব্যর্থ হয়নি এবং প্রায় ৬.৩% রিসোর্স সাশ্রয় হয়েছে।
