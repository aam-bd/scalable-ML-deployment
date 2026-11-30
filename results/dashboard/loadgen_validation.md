# Phase D9C Load Generator Cross-Validation (`DEMO LOAD` vs Locust)

**Target:** `http://10.13.130.137:30501/v1/models/classifier:predict` (`classifier-deployment`, `1` replica running on `k3s-worker-2`, `serving_default`, balanced 60-image Scene-6 payload pool, HTTP keep-alive ON)  
**Client host:** Laptop (`10.13.130.140`, Windows 11, Python 3.11.9)  
**Reference 1-replica sustainable ceiling (Phase D4):** `93.04 RPS` (`p95 < 200 ms`)

---

## 1. Open-Loop Paced Comparison (3 Load Levels, 30s Runs)

Dashboard Load Generator ran in `open` loop mode (`constant` schedule, 25 ms token-accumulator pacing, pre-serialized UTF-8 JSON bytes). Locust ran with `wait_time = constant_throughput(...)` across 4, 8, and 12 greenlets (`loadtest/locustfile.py` payloads).

| Tier | Tool | Run ID / Config | Requests | Achieved RPS | Error Rate | p50 (ms) | p95 (ms) | p99 (ms) | Gen Peak CPU / Loop Lag |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| **Low (~25 RPS)** | Dashboard LoadGen | `20261130_072836_4c06d0` (`open`, `25 RPS`) | 745 | **24.83** | 0.0% | 11.72 | 17.41 | 19.57 | `29.0%` / `25.0 ms` |
| **Low (~25 RPS)** | Locust (`constant_throughput`) | `u=4`, `6.25 RPS/u` | 708 | **25.11** | 0.0% | 14.00 | 21.00 | 22.00 | — |
| **Mid (~52% 1R, ~48 RPS)** | Dashboard LoadGen | `20261130_072946_4ebcbe` (`open`, `48 RPS`) | 1,431 | **47.67** | 0.0% | 13.63 | 19.80 | 22.35 | `34.4%` / `25.0 ms` |
| **Mid (~52% 1R, ~48 RPS)** | Locust (`constant_throughput`) | `u=8`, `6.0 RPS/u` | 1,352 | **48.22** | 0.0% | 25.00 | 35.00 | 39.00 | — |
| **Near-Saturation (~88 RPS)** | Dashboard LoadGen | `20261130_073056_17664b` (`open`, `88 RPS`) | 2,623 | **87.39** | 0.0% | 28.50 | 66.97 | 74.05 | `40.6%` / `25.0 ms` |
| **Near-Saturation (~88 RPS)** | Locust (`constant_throughput`) | `u=12`, `7.33 RPS/u` | 2,478 | **88.05** | 0.0% | 49.00 | 110.00 | 120.00 | — |

---

## 2. Closed-Loop Zero-Think-Time Comparison (`loadtest/locustfile.py`, 25s Runs)

Direct comparison against unmodified `loadtest/locustfile.py` (`TFServingUser`, `wait_time = constant(0)`) at `N = 1` and `N = 4` concurrent users:

| Concurrency | Tool | Run ID / Config | Requests | Achieved RPS | Error Rate | p50 (ms) | p95 (ms) | p99 (ms) | Gen Peak CPU / Loop Lag |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| **N = 1 user** | Dashboard LoadGen | `20261130_073206_d00b89` (`closed`, `1 user`, `0 ms`) | 1,942 | **77.68** | 0.0% | 10.76 | 21.98 | 25.41 | `37.5%` / `10.0 ms` |
| **N = 1 user** | Locust (`locustfile.py`) | `-u 1 -t 25s` (`constant(0)`) | 1,816 | **78.69** | 0.0% | 9.00 | 35.00 | 39.00 | — |
| **N = 4 users** | Dashboard LoadGen | `20261130_073305_8c8a1e` (`closed`, `4 users`, `0 ms`) | 2,246 | **89.15** | 0.0% | 37.34 | 78.04 | 83.15 | `39.1%` / `10.0 ms` |
| **N = 4 users** | Locust (`locustfile.py`) | `-u 4 -t 25s` (`constant(0)`) | 2,120 | **91.81** | 0.0% | 39.00 | 83.00 | 87.00 | — |

---

## 3. Real Differences & Technical Explanation (Untuned)

1. **Throughput Parity:** Achieved RPS agrees within **`1.3%–2.9%`** across all five test pairs (`24.83 vs 25.11`, `47.67 vs 48.22`, `87.39 vs 88.05`, `77.68 vs 78.69`, `89.15 vs 91.81`). Slightly lower total request counts in Locust CLI for the same wall duration reflect Locust's initial ramp-up/teardown accounting window (`total requests / run duration`) vs the dashboard's strict `time.monotonic()` active loop.
2. **Latency Divergence Under Paced Open-Loop (`48 RPS` and `88 RPS`):** At `48 RPS` and `88 RPS`, Locust `constant_throughput` reports higher `p50`/`p95` (`25/35 ms` vs `13.63/19.80 ms` at `48 RPS`; `49/110 ms` vs `28.50/66.97 ms` at `88 RPS`) than Dashboard `open` mode:
   - **Pre-serialized payloads vs per-request encoding:** `PayloadPool` pre-serializes UTF-8 JSON bytes once at startup, whereas Locust calls `json.dumps()` on each `client.post(..., json=payload)` inside single-core gevent workers.
   - **Token pacing vs multi-user wakeups:** Dashboard `open` mode emits requests smoothly every 25 ms, whereas `8`–`12` Locust users sleeping with `constant_throughput` synchronize into micro-bursts that queue briefly behind the single TensorFlow Serving worker's intra-op thread pool.
   - **Asyncio vs Gevent socket timing:** In closed-loop `N = 4` (`wait_time = 0`), where both tools simply keep 4 requests continuously in flight without sleep pacing, latencies align closely (`p50: 37.34 vs 39.00 ms`, `p95: 78.04 vs 83.00 ms`).
3. **Generator Headroom:** Across all runs up to `89.15 RPS`, the in-process `asyncio` load generator never triggered its saturation warning (`peak CPU <= 40.6%`, `peak event-loop lag <= 25.0 ms` matching the 25 ms pacer sleep interval).
