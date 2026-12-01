# Chapter 6: How Load, Speed (`RPS`), Percentiles (`p50`/`p95`/`p99`), and Scaling Work

## Understanding `p50`, `p95`, and `p99` Visually

Why do cloud engineers avoid reporting only "average latency"? Imagine 99 visitors get an answer in `15 ms`, and 1 stuck visitor waits `3,000 ms`—the average looks fine (`~45 ms`), hiding a broken tail!

![p50 p95 p99 Percentiles Explained](assets/diagram_04_percentiles_p50_p95_p99.svg)

Sort **100 consecutive responses** from fastest (#1) to slowest (#100):
- **`p50` (Median):** Response #50. Half of requests are faster, half are slower.
- **`p95` (95th Percentile):** Response #95. Our **SLO target** in Phase D4 benchmarks (`p95 <= 100.0 ms`, `< 1%` failures) means at least 95 out of 100 images must finish within `100 ms` (note: D1/PROGRESS baseline originally planned `p95 < 200 ms`, tightened in D4 to `p95 <= 100.0 ms`).
- **`p99` (99th Percentile):** Response #99. Captures queueing spikes and cold starts.

## Static Scaling Benchmark Results (`results/tables/d4_summary.md`)

In Phase D4, `loadtest/run_sweep.py` drove Locust concurrency from `1` up to `32–64` simulated users (`60s` per step, `3` repeats, `94` total runs across 5 setups) on the physical K3s cluster with **0.0% request failures**:

| Setup | CPU Budget / Pod | Pods (Replicas) | Max Sustainable Speed (`p95 <= 100 ms`) | Peak Saturated Speed (`> 100 ms` p95) | Scaling Efficiency `E(N)` |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **`e1_tier1_1r`** | `250m / 500m` | 1 | **`43.01 RPS`** (`2` users, `p95 = 89.0 ms`) | `45.83 RPS` (`32` users) | — |
| **`e2_tier2_1r`** | `500m / 1000m` | 1 | **`93.04 RPS`** (`4` users, `p95 = 84.0 ms`) | `93.99 RPS` (`8` users) | `100.0% (1.00)` |
| **`e2_tier2_2r`** | `500m / 1000m` | 2 | **`162.01 RPS`** (`8` users, `p95 = 93.0 ms`) | `173.85 RPS` (`32` users) | **`87.1% (0.87)`** |
| **`e2_tier2_4r`** | `500m / 1000m` | 4 | **`281.79 RPS`** (`16` users, `p95 = 97.0 ms`) | `284.94 RPS` (`32` users) | **`75.7% (0.76)`** |
| **`e3_tier2_tensor`** | `500m / 1000m` | 1 (Raw Floats) | **`65.98 RPS`** (`4` users, `p95 = 75.0 ms`) | `72.51 RPS` (`16` users) | `-29.1%` vs JPEG |

### Measured D4 Charts

![Throughput vs Latency Scaling](assets/d4_throughput_latency_scaling.png)

![Latency Percentiles vs Users](assets/d4_latency_percentiles_vs_users.png)

![Horizontal Scaling Efficiency](assets/d4_scaling_efficiency.png)

![Base64 JPEG vs Raw Tensor Payload Comparison](assets/d4_payload_comparison.png)

## Why 4 Pods Do Not Give 4.00x Speed (`E(4) = 75.7%`)

Adding replicas tripled sustainable capacity (`93.04 -> 281.79 RPS`), not quite 4x, for two real systems reasons measured in the project:
1. **Hardware packing (4 Pods on 3 Workers):** We only have `3` worker VMs (`k3s-worker-1..3`), so putting `4` Pods forces one VM to host `2` Pods sharing its `3 vCPUs`.
2. **Packet dispatch & serialization:** NodePort + `kube-proxy` `iptables` + JSON text parsing create small per-request CPU overhead before TensorFlow even begins matrix multiplication.

---

**বাংলা সংক্ষেপ (Chapter 6):**
গড় সময়ের বদলে `p50` (মাঝারি), `p95` (স্লো ৫% ধরা), ও `p99` দিয়ে আসল স্পিড মাপা হয়। আমাদের ক্লাস্টারে ১টি Pod `p95 <= 100 ms` শর্তে সর্বোচ্চ `93.04 RPS` এবং ৪টি Pod `281.79 RPS` দিতে পারে। ৩টি Worker-এ ৪টি Pod বসাতে হয় বলে স্কেলিং দক্ষতা ৭৫.৭% হয়।
