# Scalable, Observable TensorFlow Serving on Kubernetes (K3s)

An end-to-end production ML inference engineering project deploying a fine-tuned MobileNetV2 Intel Image Classifier (`buildings`, `forest`, `glacier`, `mountain`, `sea`, `street`) with **TensorFlow Serving 2.18.0** on a 5-VM **Proxmox VE / K3s (`v1.31.2+k3s1`)** cluster, evaluated under empirical load tests, HPA v2 autoscaling, zero-downtime rolling updates, and public **Cloudflare Quick Tunnel** exposure.

> **New to Kubernetes, Proxmox, TF Serving, or the Dashboards?**  
> Start with the **Complete Beginner-to-Expert Project Handbook**:  
> - **Interactive Responsive Web Note (Desktop & Mobile):** [docs/COMPLETE_PROJECT_GUIDE.html](docs/COMPLETE_PROJECT_GUIDE.html)  
> - **Markdown Edition:** [docs/COMPLETE_PROJECT_GUIDE.md](docs/COMPLETE_PROJECT_GUIDE.md)  
> - **Standalone Print PDF:** [docs/COMPLETE_PROJECT_GUIDE.pdf](docs/COMPLETE_PROJECT_GUIDE.pdf)

---

## 1. Research Question & SLO

> **Research Question:**  
> *How do Kubernetes CPU quotas, REST payload serialization formats, Horizontal Pod Autoscaling (HPA v2) control loops, and rolling-update lifecycle hooks quantitatively affect sustainable throughput, tail latency ($p95$), and availability ($0\%$ dropped requests) for CPU-bound TensorFlow Serving workloads on virtualized edge infrastructure?*

- **Target Latency SLO:** $p95 \le 100.0\text{ ms}$ with request failure rate $< 1.0\%$.
- **Traceability:** Every numeric claim in this README is verified in [docs/claims_check.md](docs/claims_check.md) against raw files in `results/raw/` and `results/tables/`.

---

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Public["Public Internet / Mobile Browser"]
        Client["User Browser / Mobile"]
    end

    subgraph Edge["Cloudflare Edge (Outbound TLS/QUIC Only)"]
        CF["Cloudflare Quick Tunnel<br/>(*.trycloudflare.com)"]
    end

    subgraph VM105["VM 105: ops (10.13.130.175 | 2 vCPU, 2 GB RAM)"]
        CFD["cloudflared container"]
        GW["FastAPI Demo Gateway :8000<br/>(5MB limit, Pillow check, Rate Limiter)"]
        REG["Private Docker Registry :5000<br/>(classifier-serving:v1, v2, v3)"]
    end

    subgraph K3s["Proxmox K3s Cluster (VMs 101-104 | 11 vCPU, 15 GB RAM)"]
        API["VM 104: k3s-server (10.13.130.137)<br/>Control Plane, metrics-server, HPA v2"]
        SVC["K8s Service: NodePort 30501 (REST) / 30500 (gRPC)<br/>kube-proxy L4 iptables dispatch"]
        W1["VM 101: k3s-worker-1<br/>TF Serving Pods"]
        W2["VM 102: k3s-worker-2<br/>TF Serving Pods"]
        W3["VM 103: k3s-worker-3<br/>TF Serving Pods"]
    end

    subgraph Bench["LAN Benchmark Client (Laptop)"]
        LOC["Locust Load Generator + Telemetry Poller"]
    end

    Client -->|HTTPS| CF --> CFD --> GW -->|HTTP POST /v1/models/classifier:predict| SVC
    LOC -->|LAN 1 Gbps HTTP| SVC
    SVC --> W1 & W2 & W3
    API -.->|HPA / Scheduling| W1 & W2 & W3
    REG -.->|Image Pull| W1 & W2 & W3
```

### Hardware & VM Topology (`infra/proxmox_vm_runbook.md`)
Hosted on a single Proxmox VE 9.2.32 physical node (**AMD Ryzen 7 5700X**, 8 physical cores / 16 threads, **32 GB RAM**):

| VM ID | Hostname | Static IP | Role | vCPU | RAM | Ballooning / Swap |
|:---:|:---|:---:|:---|:---:|:---:|:---:|
| **104** | `k3s-server` | `10.13.130.137` | Control Plane & `metrics-server` | 2 (`host` AVX2) | 3,072 MiB | Off (`0`) / `0 MB` |
| **101** | `k3s-worker-1` | `10.13.130.179` | TF Serving Worker Node 1 | 3 (`host` AVX2) | 4,096 MiB | Off (`0`) / `0 MB` |
| **102** | `k3s-worker-2` | `10.13.130.178` | TF Serving Worker Node 2 | 3 (`host` AVX2) | 4,096 MiB | Off (`0`) / `0 MB` |
| **103** | `k3s-worker-3` | `10.13.130.177` | TF Serving Worker Node 3 | 3 (`host` AVX2) | 4,096 MiB | Off (`0`) / `0 MB` |
| **105** | `ops` | `10.13.130.175` | Registry, FastAPI Gateway, Tunnel | 2 (`host` AVX2) | 2,048 MiB | Off (`0`) / `0 MB` |

---

## 3. Empirical Results & Charts

### 3.1 Phase D1: Exported Model & Container Baseline (`results/raw/d1_*.json`)
- **Model:** MobileNetV2 (`2,265,670` total parameters), $160 \times 160 \times 3$ `float32` in $[0.0, 255.0]$ with in-model `Rescaling(1/127.5, -1.0)`, `92.50%` test accuracy (`2,775 / 3,000` on `seg_test`).
- **Dual Signatures:** `serving_default` (base64 JPEG bytes decoded inside the TF graph) and `serving_tensor` (raw float32 `[None, 160, 160, 3]`) achieved **`100.0%` top-1 agreement** across 240 images (`max_abs_diff = 2.384e-6`).
- **Container Baseline (`classifier-serving:v1`, `181.68 MB`):** Model load time **`1.69 s`** to `"state": "AVAILABLE"`; memory footprint **`132.7 MiB`** idle $\to$ **`274.6 MiB`** (50 reqs) $\to$ **`365.3 MiB`** (500 reqs); local median latency **`30.48 ms`** (p95 **`45.41 ms`**).

---

### 3.2 Phase D4: Static Scaling & Saturation Sweeps (`results/tables/d4_summary.md`)

All 94 sweep runs completed across 3 repeats per step (60 s per step, 60 s cooldown) with **`0.0%` failure rate**.

| Experiment ID | CPU Request / Limit | Replicas | Max Sustainable RPS ($p95 \le 100\text{ ms}$) | Operating Concurrency | Peak Saturated RPS | Scaling Efficiency $E(N)$ |
|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| `e1_tier1_1r` | `250m` / `500m` | 1 | **43.01 RPS** (p95: `89.0 ms`) | 2 users | 45.83 RPS (32u, p95 `900 ms`) | — |
| `e2_tier2_1r` | `500m` / `1000m` | 1 | **93.04 RPS** (p95: `84.0 ms`) | 4 users | 93.99 RPS (8u, p95 `170 ms`) | **100.0%** (`1.00`) |
| `e2_tier2_2r` | `500m` / `1000m` | 2 | **162.01 RPS** (p95: `93.0 ms`) | 8 users | 173.85 RPS (32u, p95 `310 ms`) | **87.1%** (`0.87`) |
| `e2_tier2_4r` | `500m` / `1000m` | 4 | **281.79 RPS** (p95: `97.0 ms`) | 16 users | 284.94 RPS (32u, p95 `280 ms`) | **75.7%** (`0.76`) |
| `e3_tier2_tensor` | `500m` / `1000m` | 1 | **65.98 RPS** (p95: `75.0 ms`) | 4 users | 72.51 RPS (16u, p95 `300 ms`) | — |

> *Note on optional experiments:* Request batching (`serving/batching.config`) and gRPC benchmarking were marked optional in `00_DEPLOYMENT_SPEC.md` and were not executed in this campaign.

![Throughput and Latency Scaling](results/charts/d4_throughput_latency_scaling.png)
![Latency Percentiles vs Users](results/charts/d4_latency_percentiles_vs_users.png)
![Horizontal Scaling Efficiency](results/charts/d4_scaling_efficiency.png)

---

### 3.3 Phase D4: Payload Format Comparison (`results/tables/d4_payload_comparison.md`)

| Metric | Base64 JPEG (`serving_default`) | Raw Float32 Tensor JSON (`serving_tensor`) | Overhead / Impact |
|:---|:---:|:---:|:---:|
| **Mean Wire Payload Size** | **19.25 KB** (`19,712 bytes`) | **538.70 KB** (`551,633 bytes`) | **27.98x larger** |
| **1-User p50 Latency** | `9.0 ms` | `27.0 ms` | **3.0x slower** (`+200.0%`) |
| **Max Sustainable RPS ($p95 \le 100\text{ ms}$)** | `93.04 RPS` | `65.98 RPS` | **-29.1% throughput** |
| **Peak Saturated RPS** | `93.99 RPS` | `72.51 RPS` | **-22.9% throughput** |

![Payload Comparison](results/charts/d4_payload_comparison.png)

---

### 3.4 Phase D5: Dynamic HPA Elasticity (`results/tables/d5_summary.md`)

Four 15-minute `HpaRampShape` runs (`180s` warm-up at 2 users $\to$ `360s` spike at 16 users $\to$ `360s` cooldown at 2 users) served **`627,267` total requests with `0` failures (`0.000%`)**.

| Metric | Value Across HPA Repeats ($n=3$) | Source |
|:---|:---|:---|
| **Spike to First HPA Decision ($t_{\text{spike}} \to t_{\text{decision}}$)** | **3.7 s** mean (`3.7 s`, `4.3 s`, `3.2 s`) | `results/tables/d5_summary.md` |
| **Pod Cold-Start Breakdown ($n=15$ pods)** | Scheduling: **0.0 s** \| Container Init: **0.5 s** \| Model Load & Probe: **2.1 s** \| **Total: 2.7 s** | `results/tables/d5_pod_lifecycle.md` |
| **Time to SLO Recovery ($p95 \le 100\text{ ms}$)** | **11.0 s** mean | `results/tables/d5_summary.md` |
| **Peak Replicas & Oscillation** | **5 / 5** replicas, **No oscillation** | `results/tables/d5_summary.md` |
| **Replica-Seconds Consumed ($\int R(t)dt$)** | **4,061.7** replica-sec (HPA mean) vs. **4,335.8** (`d5_static_4r`) | `results/tables/d5_static_vs_hpa.md` |

![HPA Elasticity Timeline](results/charts/d5_hpa_elasticity_timeline.png)
![Pod Startup Breakdown](results/charts/d5_pod_startup_breakdown.png)

---

### 3.5 Phase D6: Zero-Downtime Rolling Update, Rollback & Fault Isolation (`results/tables/d6_summary.md`)

Across 9 runs under ~110 RPS continuous traffic (`50%` cluster capacity), the cluster served **`192,078` requests with `0` failures (`0.000%`)**:

| Suite ($n=3$ each) | Mean Duration | Total Requests | Failed Requests | Baseline $p95$ $\to$ Transition $p95$ | Outcome |
|:---|:---:|:---:|:---:|:---:|:---|
| **R1: Rolling Update (`v1 -> v2`)** | `37.2 s` | `93,153` | **0 (0.00%)** | `48.5 ms` $\to$ `49.6 ms` | **100% Zero Downtime** |
| **R2: Instantaneous Rollback (`v2 -> v1`)** | `37.7 s` | `44,714` | **0 (0.00%)** | `61.8 ms` $\to$ `63.3 ms` | **100% Zero Downtime** |
| **R3: Broken `v3` Negative Test** | `90.7 s` | `54,211` | **0 (0.00%)** | `56.1 ms` $\to$ `57.1 ms` | **100% Quarantined (`0` reqs to `v3`)** |

![Rolling Update Timeline](results/charts/d6_rolling_update_timeline.png)

---

### 3.6 Phase D7: Public Demo Gateway & Security Audit (`docs/security_verification.md`)
- **FastAPI Demo Gateway (`demo/gateway/`)** paired with outbound **Cloudflare Quick Tunnel** (`infra/ops/docker-compose.yml`).
- **24/24 Security Boundary Checks Passed:** `GET /`, `GET /healthz`, and `POST /predict` return HTTP 200; internal routes (`/v1/models/classifier`, `/metrics`, `/api/v1/namespaces`, `/openapi.json`) return HTTP 404; ports `6443`, `8006`, `22`, `5000`, `8501`, `30501`, `8500`, `30500` are blocked; non-images return HTTP 400; `>5 MB` uploads return HTTP 413; rapid bursts trigger HTTP 429.

---

## 4. Bottleneck Analysis (Evidence-Based)

1. **CPU Limit Saturation vs. Host-Level Saturation:**
   - **Evidence:** Raising per-pod CPU limits from `500m` (`e1_tier1_1r`) to `1000m` (`e2_tier2_1r`) doubled sustainable throughput from `43.01` to `93.04 RPS`, confirming per-pod CFS quota throttling was the primary single-replica bottleneck. At 4 replicas (`e2_tier2_4r`), scaling efficiency dropped to `75.7%` (`281.79 RPS` vs `372.16 RPS` ideal) because 4 pods across 3 worker VMs (`k3s-worker-1..3`) forced 2 pods to contend on one 3-vCPU VM while all VMs shared the single 8-core Ryzen 7 5700X host.
2. **Memory Pressure & OOM Events:**
   - **Evidence:** Zero OOMKills across all experiments. On the live K3s cluster during D5 (`results/raw/d5_*/telemetry.csv`), pod memory ranged between **`124 Mi`** and **`312 Mi`** (median **`254 Mi`**), comfortably below the `768 Mi` limit. Local Docker profiling reached `365.3 MiB` after 500 requests (`results/raw/d1_container_baseline.json`). *(Note: D4 `kubectl_snapshots` recorded `401–404 Mi` from the local Kind context prior to switching `~/.kube/config` permanently to K3s for D5–D6.)* Swap (`0 MB`) and memory ballooning (`0`) were disabled.
3. **HPA Reaction Lag & Pod Cold-Start Breakdown:**
   - **Evidence:** Decision latency averaged **`3.7 s`** (driven by `metrics-server` scrape cadence and HPA controller sync loop). Pod startup across 15 pods averaged **`2.7 s`**: **`0.0 s`** scheduling + **`0.5 s`** container init (image pre-cached on nodes) + **`2.1 s`** TF Serving graph initialization and readiness polling (`"state": "AVAILABLE"`). Combined with `kube-proxy` endpoint propagation, $p95 \le 100\text{ ms}$ recovered in **`11.0 s`**.
4. **Load Distribution Across Pods (L4 Connection Pinning):**
   - **Evidence:** During steady saturation sweeps, `kube-proxy` distributed traffic across worker nodes. However, during D5 cooldown (`2` persistent keep-alive Locust users), L4 iptables connection pinning held those 2 TCP connections onto 2 pods (`results/raw/d5_static_4r/metadata.json`: `7dpps` at `1000m` and `xsjh7` at `998m` while `mttgp`/`ntfzc` idled at `7m`), keeping cluster CPU elevated and preventing full scale-in to 1 replica during active keep-alive cooldown (`PROGRESS.md` Section D5).
5. **Request Overhead & Serialization Penalty:**
   - **Evidence:** Moving JPEG decoding from server C++ graph ops (`serving_default`) to client-serialized JSON float arrays (`serving_tensor`) inflated wire payloads **`27.98x`** (`19.25 KB` $\to$ `538.70 KB`) and cut sustainable throughput by **`29.1%`** due to server-side ASCII-to-float32 JSON parsing (`results/tables/d4_payload_comparison.md`).

---

## 5. Limitations & Honest Engineering Assessment

### Strongest Points
- **Zero-Failure Resilience:** `627,267` D5 requests and `192,078` D6 rollout/rollback requests completed with `0` HTTP or TCP errors.
- **Data-Driven Readiness Guard:** Discovering TF Serving returns HTTP `200` with `"state": "LOADING"` (`d1_container_baseline.json`) led to a JSON-parsing readiness check that completely quarantined broken `v3` pods (`0` requests routed).
- **Strict Reproducibility:** Every chart and table regenerates deterministically from `results/raw/` via one script.

### Weakest Points & Constraints
- **Single Physical Hypervisor Host:** All 5 VMs run on one Ryzen 7 5700X host; multi-replica CPU, memory bus, and L3 cache contention cannot reflect physically distributed bare-metal cloud nodes.
- **CPU-Only Execution (Unused GPU):** Inference used CPU AVX2 vectorization; GPU acceleration (TensorRT / CUDA) was not available on the testbed nodes.
- **Baked-In Model Artifacts:** Model weights are packaged inside container images (`serving/Dockerfile`), coupling model updates to Docker image rebuilds and registry pushes rather than dynamic model pulling from object storage.
- **LAN Benchmark Client:** Locust ran on a laptop over 1 Gbps LAN (`< 1 ms` RTT), isolating cluster behavior but excluding WAN packet loss and jitter.
- **Small Sample of Repeats ($n=3$) & Orphan HPA Anomaly in `d5_static_4r`:** Repeats were capped at $n=3$ for tractability. Additionally, during `d5_static_4r`, a pre-existing `classifier-hpa` resource survived initial teardown (fixed in `k8s-teardown.ps1`/`.sh`) and maintained 5 replicas (`4,335.8` replica-sec) rather than 4 (`3,600` theoretical). Raw telemetry is reported verbatim without alteration.
- **Omitted Optional Experiments:** TF Serving dynamic request batching and binary gRPC benchmarking were not run.

---

## 6. How to Reproduce Every Phase

### Environment Setup
```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Phase D1: Export Model, Verify Equivalence & Build Serving Image
```powershell
python serving/export_serving_model.py
python serving/verify_serving.py
docker build -t classifier-serving:v1 -f serving/Dockerfile .
```

### Phase D2: Laptop Kind Prototype
```powershell
kind create cluster --name ml-prototype
kind load docker-image classifier-serving:v1 --name ml-prototype
kubectl apply -k k8s/overlays/tier1-constrained
python loadtest/run_benchmark.py --host http://localhost:30501 --users 4 --spawn-rate 2 --run-time 15s --overlay tier1-constrained --output-dir scratch/d2_dryrun
```

### Phase D3: Proxmox K3s Cluster & Private Registry
Follow [infra/proxmox_vm_runbook.md](infra/proxmox_vm_runbook.md) to verify VMs 101–105, start the private registry via `infra/ops/docker-compose.yml` on VM 105, and install K3s `v1.31.2+k3s1` with `--flannel-iface ens18`.

### Phase D4: Static Scaling Benchmarks & Payload Sweep
```powershell
python loadtest/run_sweep.py --exp-id e1_tier1_1r --overlay tier1-constrained --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3
python loadtest/run_sweep.py --exp-id e2_tier2_1r --overlay tier2-static-1r --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3
python loadtest/run_sweep.py --exp-id e2_tier2_2r --overlay tier2-static-2r --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3
python loadtest/run_sweep.py --exp-id e2_tier2_4r --overlay tier2-static-4r --user-steps 1,2,4,8,16,32,64 --step-duration 60s --repeats 3
python loadtest/run_sweep.py --exp-id e3_tier2_tensor --overlay tier2-static-1r --payload-format tensor --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3
```

### Phase D5: Dynamic HPA Elasticity
```powershell
python loadtest/run_d5_hpa.py --host http://10.13.130.137:30501 --repeats 3
```

### Phase D6: Rolling Updates & Failure Isolation
```powershell
python loadtest/run_d6_rollout.py --repeats 3
```

### Phase D7: Demo Gateway & Cloudflare Quick Tunnel
```bash
# On Ops VM (10.13.130.175)
cd /opt/ops && sudo docker compose up -d --build
# Verify security boundaries from laptop
python demo/verify_security.py --url https://<active-subdomain>.trycloudflare.com
```

### Phase D8: Regenerate All Charts & Summary Tables from Raw Data
```powershell
python analysis/make_charts.py
```

---

## 7. Live Cluster Dashboard, Visual Load Tester & Offline Replay (Phase D9)

An offline-first FastAPI + vendored `uPlot` dashboard provides live Kubernetes & TensorFlow Serving telemetry across three isolated modes (see [docs/DASHBOARD.md](docs/DASHBOARD.md)):

- **Controller Mode (`DASHBOARD_MODE=controller`):** Unmasked LAN monitoring, real-time pod map & 45s ghost trail, synchronized `uPlot` telemetry (`spanGaps: false`), safety-capped Visual Load Tester (`DEMO LOAD`, `<= 250 RPS`, Locust cross-validated in [results/dashboard/loadgen_validation.md](results/dashboard/loadgen_validation.md)), opt-in safe cluster actions (`ENABLE_SAFE_ACTIONS=false` default, separate `actions-role.yaml`), and session recorder.
- **Viewer Mode (`DASHBOARD_MODE=viewer`):** Strictly read-only (`0` write/load-test/action routes, `/docs` & `/openapi.json` disabled), RFC1918 IP masking (`10.13.xxx.xxx`), and sliding-window IP rate limiting ([results/dashboard/viewer_security.md](results/dashboard/viewer_security.md)).
- **Offline Replay Mode (`DASHBOARD_MODE=replay`):** Zero-cluster playback of recorded `.jsonl` sessions in `demo_recordings/` (HPA spike, rolling update + rollback, pod deletion, failover) with `REPLAY` badge, scrubber, and `0.5x–5x` speed controls.

![Dashboard Visual Load Tester & HPA Reaction](results/dashboard/screenshots/08_loadgen_hpa_full.png)
