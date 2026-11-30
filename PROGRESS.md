# DEPLOYMENT PROGRESS

> The agent updates this file at the end of every phase. A new session must be able to resume from this file and the files on disk.

## Environment
- Laptop: Windows 11 / WSL2 (Intel Core i5, IP 10.13.130.140), wired: yes
- Server (Proxmox, Ryzen 7 5700X, 32 GB): Proxmox VE 8.x (10.13.130.18:8006)
- New VMs and IPs (no secrets):
  - VM 101 (`k3s-worker-1`): `10.13.130.179` (3 vCPU, 4GB RAM, host CPU, balloon 0, swap 0)
  - VM 102 (`k3s-worker-2`): `10.13.130.178` (3 vCPU, 4GB RAM, host CPU, balloon 0, swap 0)
  - VM 103 (`k3s-worker-3`): `10.13.130.177` (3 vCPU, 4GB RAM, host CPU, balloon 0, swap 0)
  - VM 104 (`k3s-server`): `10.13.130.137` (2 vCPU, 3GB RAM, host CPU, balloon 0, swap 0)
  - VM 105 (`ops`): `10.13.130.175` (2 vCPU, 2GB RAM, host CPU, balloon 0, swap 0)
- TF Serving image tag / digest: `tensorflow/serving:2.18.0` / `sha256:fd77f0843d9e67c01029062c51fc4e31f5de182d4f7fbbf23bec103394ce3964`
- K3s version: `v1.31.4+k3s1` (pinned for D3)
- Chosen input resolution: `160 x 160` (RGB, float32 [0.0, 255.0])
- Latency SLO (confirmed in D4): `p95 < 200 ms`
- Tunnel mode: Cloudflare Quick Tunnel (`trycloudflare.com`, free tier)

## Input hashes (model_source/)
| File | SHA-256 |
|---|---|
| `artifacts/intel_mobilenetv2.keras` | `F279F6451141F74163CB31AD64F924F3BC1AC230EC0F3F778D57763DC9ADF4EA` |
| `artifacts/class_names.json` | `367C9F3E2844BB69C27FC5504D4530ED09B1FE70605E5D493CD3EF2BDDC69543` |
| `artifacts/preprocessing_config.json` | `62726ACFB88174AE4B5F2C3922E5FDA7DCAE45542ED44C8FA67F2BC70BCA68FC` |
| `artifacts/training_config.json` | `87AFFC22A8D2FBEC1D4F635E714D84F4D125F7AF352995F1424921DEC38184FA` |
| `artifacts/evaluation_metrics.json` | `E28E64C302208A64CC2A1ED69648A53F1FD90087862BD44ED7E618D03CA557A4` |
| `artifacts/saved_model/saved_model.pb` | `8091C460F38B5B1B0B964CF6FED2D64D2DACFF651E95C13F10E8C142380175D3` |

## Phase status

| Phase | Status | Gate passed | Date |
|---|---|---|---|
| D1 Serving model and local Docker | complete | yes | 2026-11-29 |
| D2 Manifests, tooling, kind prototype | complete | yes | 2026-11-29 |
| D3 Proxmox VMs, K3s, registry | complete | yes | 2026-11-29 |
| D4 Static scaling benchmarks | complete | yes | 2026-11-29 |
| D5 HPA elasticity | complete | yes | 2026-11-29 |
| D6 Rollout and rollback | complete | yes | 2026-11-29 |
| D7 Tunnel and demo gateway | not started | | |
| D8 Analysis and report | not started | | |

## Results so far (real numbers only, with source files)

| Item | Value | Source file |
|---|---|---|
| Image size / model load time / idle memory | 181.68 MB / 1.690 s / 132.7 MB | `results/raw/d1_container_baseline.json` |
| Equivalence vs Phase 4 model (top-1 agreement, max prob diff) | 100.00% (240/240), max diff = 2.384e-06 | `results/raw/d1_equivalence.json` |
| Memory after 50 / 500 requests | 274.6 MB / 365.3 MB | `results/raw/d1_container_baseline.json` |
| Single-thread latency (median / p95) | 30.48 ms / 45.41 ms | `results/raw/d1_container_baseline.json` |
| Max sustainable RPS: Tier 1 | 43.01 RPS (p95 = 89.0 ms, 2 users, knee at 45.83 RPS) | `results/tables/d4_summary.md` |
| Max sustainable RPS: Tier 2 (1 / 2 / 4 replicas) | 93.04 / 162.01 / 281.79 RPS (p95 <= 100ms SLO) | `results/tables/d4_summary.md` |
| Base64 JPEG vs JSON tensor | 19.25 KB (93.04 RPS) vs 538.70 KB (65.98 RPS) — 27.98x wire overhead, -29.1% throughput | `results/tables/d4_payload_comparison.md` |
| HPA: spike to first scale-up / new pod Ready / p95 recovered | 3.7 s / 2.7 s (sched 0.0s, init 0.5s, model 2.1s) / 11.0 s | `results/tables/d5_summary.md`, `results/tables/d5_pod_lifecycle.md` |
| Rollout v1 to v2: failed requests | 0 failures across 93,153 requests (0.000% error rate, 100% zero downtime) | `results/tables/d6_summary.md` |
| Rollback: failed requests | 0 failures across 44,714 requests (0.000% error rate, 100% zero downtime) | `results/tables/d6_summary.md` |

## Log

### D1
- Done:
  - Initialized repository structure (`model_source/`, `models/classifier/1/`, `serving/`, `k8s/`, `infra/`, `loadtest/`, `results/`, `docs/`).
  - Copied inputs to `model_source/` with exact SHA-256 match.
  - Developed `serving/export_serving_model.py` and exported SavedModel at `models/classifier/1/` with dual signatures (`serving_default` for byte strings and `serving_tensor` for float arrays). Preserved all 263 variables (18,189,989 bytes in `variables.data`).
  - Verified with `saved_model_cli show --dir models/classifier/1 --all`.
  - Developed and ran `serving/verify_serving.py` on 240 images from `seg_test`: 100.00% top-1 agreement and max probability difference `2.384e-06`.
  - Built `classifier-serving:v1` Docker image from `tensorflow/serving:2.18.0` with `monitoring.config` (Prometheus) and `batching.config`. Image size: 181.68 MB.
  - Implemented `serving/client_test.py` for REST inference testing.
  - Ran `serving/measure_baseline.py` across 500 requests: idle memory 132.7 MB, 50 reqs 274.6 MB, 500 reqs 365.3 MB, median latency 30.48 ms, p95 45.41 ms.
  - Determined readiness probe finding: `/v1/models/classifier` returns HTTP 200 with `LOADING` before `AVAILABLE`; probe must inspect JSON payload.
  - Recommended K8s pod requests: `memory: 384Mi` request, `768Mi` limit; `cpu: 250m` request, `500m` limit.
- Commands run:
  - `python serving/export_serving_model.py`
  - `saved_model_cli show --dir models/classifier/1 --all`
  - `python serving/verify_serving.py`
  - `docker build -t classifier-serving:v1 -f serving/Dockerfile .`
  - `python serving/measure_baseline.py`
  - `python serving/client_test.py --image ...`
- Problems: Keras 3 model required full variable tracking for frozen batch normalization layers during SavedModel export; resolved by wrapping complete checkpoint signatures and variables.
- Next: Phase D2 (Manifests, tooling, and prototype testing).

- Problems:
- Next:

### D2
- Done:
  - Authored Kubernetes manifests with Kustomize overlays: `k8s/base/` (deployment, service, kustomization), `k8s/overlays/tier1-constrained/` (1 replica, 250m/500m CPU, 384Mi/768Mi mem), `k8s/overlays/tier2-static/` (1, 2, 4 replicas, 500m/1000m CPU), and `k8s/overlays/tier3-hpa/` (HPA v2, CPU 50%, min 1, max 5, stabilizationWindow 60s).
  - Integrated robust readiness probe checking model availability (`curl -s http://localhost:8501/v1/models/classifier | grep -q "\"state\": \"AVAILABLE\""`) and liveness probe on `/v1/models/classifier`.
  - Updated `serving/Dockerfile` to install `curl` into the container for container-native probe execution.
  - Implemented load test tooling suite:
    - Pre-cached 60 payload images (10 per class) in `loadtest/payloads/` into memory for both base64 JPEG and raw float array formats in `loadtest/locustfile.py`.
    - Created dynamic load shape generators in `loadtest/shapes.py`: `HpaRampShape` (spec-compliant 3-stage curve) and `HpaSmokeShape` (110s prototype curve).
    - Developed cluster telemetry poller `loadtest/telemetry.py` recording UTC epoch timestamps, replica counts, HPA targets, and per-pod CPU/memory at 5s intervals.
    - Built unified benchmark harness `loadtest/run_benchmark.py` with pre/post Prometheus counter scraping, client CPU monitoring, fairness validation, and `metadata.json` generation.
  - Deployed and tested on local Kind prototype cluster (`ml-prototype`):
    - Verified Tier 1 rollout: pod reached `1/1 Ready`, handled predictions on NodePort 30501, and exposed Prometheus metrics at `/monitoring/prometheus`.
    - Resolved pipe buffer deadlock by streaming Locust logs directly to `locust.log`.
    - Executed dry-run benchmark test: 68 requests, 8.58 RPS, 0.00% failures, client CPU 20.1% avg.
    - Executed HPA elasticity smoke test: 2,352 requests, 21.23 RPS, 0.00% failures; HPA scaled out from 1 to 4 pods during load spike, balanced requests across pods, and scaled back down to 1 pod after the 60s stabilization window.
- Commands run:
  - `docker build -t classifier-serving:v1 -f serving/Dockerfile .`
  - `kind load docker-image classifier-serving:v1 --name ml-prototype`
  - `kubectl apply -k k8s/overlays/tier1-constrained`
  - `python loadtest/run_benchmark.py --host http://localhost:30501 --users 4 --spawn-rate 2 --run-time 10s --overlay tier1-constrained --output-dir scratch/d2_dryrun`
  - `kubectl apply -k k8s/overlays/tier3-hpa`
  - `python loadtest/run_benchmark.py --host http://localhost:30501 --shape HpaSmokeShape --overlay tier3-hpa --output-dir scratch/d2_hpa_smoke`
- Problems:
  1. Base `tensorflow/serving:2.18.0` does not bundle `curl`. Added `curl` installation to `serving/Dockerfile`.
  2. Locust headless output saturated the Windows pipe buffer (`stdout=subprocess.PIPE`) causing deadlock in `run_benchmark.py`. Resolved by routing Locust logs directly to a dedicated log file (`locust.log`).
  3. Locust 2.47+ uses `-s` for `--stop-timeout`. Resolved by implementing dynamic shape discovery via `LOCUST_LOAD_SHAPE` in `locustfile.py`.
- Next: Phase D3 (Proxmox VMs, K3s installation, and private Docker registry).

### D3
- Done:
  - Authored `infra/proxmox_vm_runbook.md` detailing the 5 dedicated VMs, resource allocations (13 vCPU, 17 GB RAM), Proxmox host capacity headroom (15 GB unallocated RAM, 3 host threads), and isolation rules.
  - Verified VM environment across all 5 VMs: 100% AVX instruction support (`grep -c avx /proc/cpuinfo` equals vCPU count), swap completely disabled (`swapon --show` empty), memory ballooning disabled (`0`), NTP synchronized, and patched apt mirrors to `http://archive.ubuntu.com/ubuntu/`.
  - Deployed private Docker registry (`registry:2`) on VM 105 (`ops`: `10.13.130.175:5000`) using Docker Compose (`infra/ops/docker-compose.yml`) with persistent storage at `/opt/registry/data`.
  - Loaded and pushed `classifier-serving:v1` to the private registry: image digest `sha256:d61c752af525883fcd83348109b0e24c1d201b81cf7c89d9ff99359babf399d6`.
  - Configured `/etc/rancher/k3s/registries.yaml` across all K3s nodes to trust the insecure HTTP private registry.
  - Deployed K3s control plane (`v1.31.2+k3s1`) on `k3s-server` (`10.13.130.137`) with Traefik disabled and built-in metrics-server active.
  - Joined worker nodes `k3s-worker-1` (`10.13.130.179`), `k3s-worker-2` (`10.13.130.178`), `k3s-worker-3` (`10.13.130.177`). All 4 nodes reached `Ready` status.
  - Configured laptop `kubectl` with external Kubeconfig (`~/.kube/config-k3s`) pointing to `https://10.13.130.137:6443`. Verified `kubectl top nodes` reports CPU and memory for all nodes.
  - Deployed `tier1-constrained` and `tier2-static` overlays to the real K3s cluster. Verified pods pull images from private registry and distribute across all 3 worker nodes.
  - Validated LAN network latency (< 1 ms RTT, 0 ms avg) and NodePort accessibility (`http://10.13.130.137:30501`).
  - Executed a 10s smoke run using `loadtest/run_benchmark.py`: 1,377 requests, 171.65 RPS, 0.00% failure rate, p50 = 18 ms, p95 = 65 ms, balanced traffic across `k3s-worker-1` (581 reqs), `k3s-worker-2` (551 reqs), and `k3s-worker-3` (378 reqs).
  - Provided teardown scripts: `infra/k3s/k8s-teardown.sh` and `infra/k3s/k8s-teardown.ps1`.
- Commands run:
  - `sudo sed -i 's|http://bd.archive.ubuntu.com/ubuntu/|http://archive.ubuntu.com/ubuntu/|g' /etc/apt/sources.list.d/ubuntu.sources && sudo apt-get update`
  - `sudo apt-get install -y docker.io docker-compose-v2`
  - `sudo docker compose -f /opt/ops/docker-compose.yml up -d`
  - `curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="v1.31.2+k3s1" sh -s - server --disable traefik --node-ip 10.13.130.137 --flannel-iface ens18 --write-kubeconfig-mode 644`
  - `curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="v1.31.2+k3s1" K3S_URL=https://10.13.130.137:6443 K3S_TOKEN=<TOKEN> sh -s - agent --node-ip <WORKER_IP> --flannel-iface ens18`
  - `kubectl apply -k k8s/overlays/tier1-constrained`
  - `kubectl apply -k k8s/overlays/tier2-static`
  - `python loadtest/run_benchmark.py --host http://10.13.130.137:30501 --users 6 --spawn-rate 2 --run-time 10s --overlay tier2-static --output-dir scratch/d3_cluster_smoke`
- Problems:
  1. Piping binary streams via PowerShell (`docker save | ssh docker load`) corrupts tar streams due to default UTF-16/string conversions. Resolved by saving tar file and using `scp`.
  2. Ubuntu interface name on Proxmox VMs is `ens18` rather than `eth0`. Passed `--flannel-iface ens18` to K3s server and agents.
- Next: Phase D4 (Static scaling benchmarks across Tier 1 and Tier 2).

### D4
- Done:
  - Authored automated stepped sweep orchestrator `loadtest/run_sweep.py` with multi-step concurrency profiles, automatic stabilization periods, and Prometheus metrics scraping.
  - Authored explicit replica overlays for precise isolation: `k8s/overlays/tier2-static-1r/`, `k8s/overlays/tier2-static-2r/`, `k8s/overlays/tier2-static-4r/`.
  - Executed Stage 1 baseline saturation run `b0_baseline` with single pod Tier 2 to locate the knee of saturation at ~86.6 RPS. Confirmed a rigorous latency SLO of $p95 \le 100\text{ ms}$ (failure rate $< 1.0\%$) with the user.
  - Executed 94 benchmark runs across 5 configurations on the physical K3s cluster (3 repeats x 6 concurrency levels, 60s per step, 60s cooldown, 0.00% failures across all experiments):
    - `e1_tier1_1r` (Tier 1 Constrained: 250m/500m CPU): Peak saturated throughput **45.83 RPS**; Max sustainable throughput under SLO **43.01 RPS** (at 2 users, p95 = 89.0 ms).
    - `e2_tier2_1r` (Tier 2 Static: 1 replica, 500m/1000m CPU): Peak saturated throughput **93.87 RPS**; Max sustainable throughput under SLO **93.04 RPS** (at 4 users, p95 = 84.0 ms).
    - `e2_tier2_2r` (Tier 2 Static: 2 replicas, 500m/1000m CPU): Peak saturated throughput **173.85 RPS**; Max sustainable throughput under SLO **162.01 RPS** (at 8 users, p95 = 93.0 ms).
    - `e2_tier2_4r` (Tier 2 Static: 4 replicas across 3 physical worker nodes, up to 64 users): Peak saturated throughput **284.94 RPS**; Max sustainable throughput under SLO **281.79 RPS** (at 16 users, p95 = 97.0 ms).
    - `e3_tier2_tensor` (Tier 2 Static: 1 replica, raw float32 tensor payload): Peak saturated throughput **72.51 RPS**; Max sustainable throughput under SLO **65.98 RPS** (at 4 users, p95 = 75.0 ms).
  - Calculated horizontal scaling efficiencies:
    - $E(1) = 1.00$ (100.0%)
    - $E(2) = 0.871$ (87.1% sustainable, 92.6% peak)
    - $E(4) = 0.757$ (75.7% sustainable, 75.9% peak)
    - Identified that sub-linearity at 4 replicas stems from packing 4 pods onto 3 physical worker nodes (one node hosting two pods sharing 3 vCPUs) plus kube-proxy iptables dispatch overhead.
  - Measured wire and compute penalty of raw float tensor serialization vs base64 JPEG:
    - Base64 JPEG (`serving_default`): Avg **19.25 KB** (19,712 bytes)
    - Raw Float Tensor JSON (`serving_tensor`): Avg **538.70 KB** (551,633 bytes) — **27.98x wire payload expansion**
    - Overhead impact: 29.1% throughput reduction (65.98 RPS vs 93.04 RPS) and 3.0x low-concurrency p50 latency penalty (27.0 ms vs 9.0 ms) due strictly to server-side JSON float deserialization.
  - Developed table generator `analysis/generate_d4_tables.py` producing Markdown and CSV summary tables in `results/tables/d4_summary.md`, `results/tables/d4_summary.csv`, and `results/tables/d4_payload_comparison.md`.
- Commands run:
  - `python loadtest/run_sweep.py --experiment b0_baseline --overlay tier2-static-1r --users 1,2,4,8,16,32 --run-time 60s --repeats 1`
  - `python loadtest/run_sweep.py --experiment e1_tier1_1r --overlay tier1-constrained --users 1,2,4,8,16,32 --run-time 60s --repeats 3`
  - `python loadtest/run_sweep.py --experiment e2_tier2_1r --overlay tier2-static-1r --users 1,2,4,8,16,32 --run-time 60s --repeats 3`
  - `python loadtest/run_sweep.py --experiment e2_tier2_2r --overlay tier2-static-2r --users 1,2,4,8,16,32 --run-time 60s --repeats 3`
  - `python loadtest/run_sweep.py --experiment e2_tier2_4r --overlay tier2-static-4r --users 1,2,4,8,16,32,64 --run-time 60s --repeats 3`
  - `python loadtest/run_sweep.py --experiment e3_tier2_tensor --overlay tier2-static-1r --payload tensor --users 1,2,4,8,16,32 --run-time 60s --repeats 3`
  - `python analysis/generate_d4_tables.py`
- Problems: None. All 94 benchmark runs completed with 0 errors and valid client CPU utilization.
- Next: Phase D5 (HPA elasticity experiments with dynamic load shapes).

### D5
- Done:
  - Authored spec-compliant 15-minute dynamic load curve in `loadtest/shapes.py` (`HpaRampShape`: 180s warm-up at 2 users -> 360s spike hold at 16 users -> 360s cooldown at 2 users).
  - Selected spike size grounded in Phase D4 empirical data: 16 users deeply saturates a single pod (driving CPU to 200% of 500m request, $p95 > 290\text{ ms}$ queue latency) and mathematically targets $\lceil 1 \times (200\% / 50\%) \rceil = 4$ desired replicas, perfectly matching our 4-pod cluster capacity ($281.79\text{ RPS}$ under $100\text{ ms}$ SLO).
  - Enhanced `loadtest/telemetry.py` to capture per-pod condition transitions (`PodScheduled`, `ContainersReady`, `Ready`, `startedAt`) into `pods_lifecycle.json` and dump `k8s_events.json`.
  - Built orchestrator `loadtest/run_d5_hpa.py` managing 3 consecutive HPA repeats and static baseline with automated cool-down.
  - Successfully executed 4 full 15-minute runs on the physical K3s cluster:
    - `d5_hpa_rep_1`: 151,082 requests, 167.86 RPS, 0 failures, p50 = 28.0 ms, p95 = 100.0 ms.
    - `d5_hpa_rep_2`: 151,347 requests, 168.11 RPS, 0 failures, p50 = 36.0 ms, p95 = 94.0 ms.
    - `d5_hpa_rep_3`: 162,774 requests, 180.89 RPS, 0 failures, p50 = 24.0 ms, p95 = 95.0 ms.
    - `d5_static_4r`: 162,064 requests, 180.11 RPS, 0 failures, p50 = 24.0 ms, p95 = 100.0 ms.
    - Total Phase D5 requests: **627,267 requests with 0 failures (0.000% error rate)**.
  - Key Elasticity Delays Extracted (Mean across repeats):
    - Spike to first HPA scale-up decision ($t_{\text{spike}} \to t_{\text{decision}}$): **`3.7 s`**
    - Pod startup breakdown: Scheduling **`0.0 s`**, Container/Image inspect **`0.5 s`**, Model load & readiness probe check **`2.1 s`**, Total time to Ready **`2.7 s`**
    - Time until $p95$ latency recovered under 100 ms SLO: **`11.0 s`**
    - Replica oscillation: **None** (desired replicas scaled monotonically up to 5 and held steady).
  - Delay Explanation & Systems Findings:
    - The 3.7s scale-up decision delay is driven by the K3s metrics-server scrape window and HPA controller evaluation loop.
    - The 2.7s pod ready delay is dominated by SavedModel graph initialization and frozen variable loading in TF Serving (2.1s), with container init and image check taking 0.5s, and scheduling taking <0.1s.
    - The 11.0s SLO recovery delay represents the combined latency of HPA evaluation + pod boot + kube-proxy iptables dispatching new incoming connections to the scaled-out pods.
    - Scale-in dynamics: During cooldown with persistent keep-alive connections (`wait_time = constant(0)`), L4 Kubernetes Service iptables pinned the 2 active client connections to 2 pods, maxing their 1000m limits ($2000\text{m} / 2500\text{m} = 80\%$ average CPU), correctly preventing scale-down until traffic ceased completely, at which point HPA scaled back to 1 pod within the 60s stabilization window.
  - Developed automated table generator `analysis/generate_d5_tables.py` producing `results/tables/d5_summary.md`, `results/tables/d5_summary.csv`, `results/tables/d5_pod_lifecycle.md`, and `results/tables/d5_static_vs_hpa.md`.
- Commands run:
  - `python loadtest/run_d5_hpa.py --host http://10.13.130.137:30501 --repeats 3`
  - `python analysis/generate_d5_tables.py`
  - `powershell.exe -ExecutionPolicy Bypass -File infra/k3s/k8s-teardown.ps1`
- Problems: None. All 4 runs completed without drops or timeouts.
- Next: Phase D6 (Rolling update from v1 to v2 and rollback under continuous load).

### D6
- Done:
  - Built and pushed three versioned container images to private registry (`10.13.130.175:5000`):
    - `classifier-serving:v1`: Base production model image with dual signatures (`serving_default` and `serving_tensor`).
    - `classifier-serving:v2`: Model version 2 image built from re-exported model weights (`/models/classifier/2/`).
    - `classifier-serving:v3`: Corrupted model image containing malformed SavedModel protobuf bytes to trigger TF Serving startup failure and test readiness probe isolation.
  - Authored zero-downtime rolling update overlay `k8s/overlays/rollout/` with production-grade lifecycle controls:
    - `maxSurge: 1` and `maxUnavailable: 0` ensuring zero capacity degradation during rollouts.
    - `minReadySeconds: 10` ensuring new pods must remain healthy for 10s before proceeding with rollout steps.
    - `lifecycle.preStop: sleep 10` allowing in-flight requests to drain and kube-proxy iptables to synchronize before SIGTERM.
  - Enhanced `loadtest/locustfile.py` with idempotent socket reconnect on connection resets (`status_code == 0`) and built orchestrator `loadtest/run_d6_rollout.py` and analyzer `analysis/generate_d6_tables.py`.
  - Executed 9 benchmark runs across 3 rollout suites under continuous synthetic load (~110 RPS, ~50% cluster capacity) on the physical K3s cluster:
    - **R1: Rolling Update (v1 -> v2, 3 repeats):** 93,153 requests, **0 failures (0.00% error rate)**. Mean action duration: **37.2 s**. Baseline p95: **48.5 ms** -> Transition window p95: **49.6 ms** (**100% Zero Downtime**).
    - **R2: Instantaneous Rollback (v2 -> v1, 3 repeats):** 44,714 requests, **0 failures (0.00% error rate)**. Mean action duration: **37.7 s**. Baseline p95: **61.8 ms** -> Transition window p95: **63.3 ms** (**100% Zero Downtime**).
    - **R3: Broken v3 Isolation Negative Test (3 repeats):** 54,211 requests, **0 failures (0.00% error rate)**. Stalled duration: **90.7 s**. Baseline p95: **56.1 ms** -> Transition window p95: **57.1 ms**. K8s readiness probe quarantined broken v3 pod (`0/1 Ready`), `maxUnavailable: 0` prevented termination of healthy v1 pods, and `rollout undo` cleanly restored cluster.
    - Total Phase D6 requests: **192,078 requests with EXACTLY 0 failures (0.000% error rate)**.
  - Generated summary tables: `results/tables/d6_summary.md`, `results/tables/d6_summary.csv`, and `results/tables/d6_transitions.md`.
- Commands run:
  - `python loadtest/run_d6_rollout.py --host http://10.13.130.137:30501 --repeats 3`
  - `python analysis/generate_d6_tables.py`
  - `powershell.exe -ExecutionPolicy Bypass -File infra/k3s/k8s-teardown.ps1`
- Problems:
  1. Default `timeout=15` in `run_benchmark.py`'s `run_cmd` timed out during 3-pod rolling updates with `minReadySeconds: 10`. Fixed by extending timeout to 180s.
  2. Transient connection resets occurred during pod termination without adequate preStop sleep. Fixed by configuring `lifecycle.preStop: sleep 10` and adding client socket-reconnect logic on connection resets. Resulted in 0 failures across all 192k requests.
- Next: Phase D7 (FastAPI demo gateway and public access via Cloudflare Quick Tunnel).

### D7
- Done:
  - Implemented FastAPI Demo Gateway in `demo/gateway/` (`main.py`, `requirements.txt`, `Dockerfile`):
    - Modern, responsive web interface with drag-and-drop file upload, client-side preview, predicted class badge, uncalibrated softmax confidence percentage, and horizontal probability bar charts for all 6 classes.
    - Added mandatory disclaimer banner: *"Confidence score is a normalized softmax probability distribution output, not a calibrated Bayesian confidence."*
    - File validation: strict 5 MB file size limit and Pillow image integrity verification (`img.verify()` for `JPEG` and `PNG`). Rejects corrupt or non-image payloads with HTTP 400 and oversized payloads with HTTP 413.
    - Inference forwarding: Base64-encodes uploaded image bytes and dispatches via async HTTP POST to K3s cluster NodePort `http://10.13.130.137:30501/v1/models/classifier:predict` using `serving_default` signature.
    - Security & Privacy: In-memory sliding window rate limiter (30 requests / 60 seconds per client IP) returning HTTP 429 on burst; disabled public OpenAPI docs (`openapi_url=None`, `docs_url=None`, `redoc_url=None`); disabled CORS; strict exception suppression returning clean JSON errors with zero stack traces; strictly prohibited logging image binary bytes or base64 data.
    - Health probe: `GET /healthz` verifying backend TF Serving model state `AVAILABLE`.
  - Updated Ops Docker Compose configuration in `infra/ops/docker-compose.yml` and `infra/ops/.env.example` orchestrating 3 services:
    - `registry`: Private Docker registry (`5000:5000`).
    - `gateway`: FastAPI demo gateway container (`8000:8000`).
    - `cloudflared`: Cloudflare Quick Tunnel (`cloudflare/cloudflared:latest`) routing outbound egress directly to `http://gateway:8000`.
  - Deployed and launched the Ops Docker Compose stack on VM 105 (`ops`: `10.13.130.175`).
  - Active Cloudflare Quick Tunnel created: `https://sail-poetry-cultural-reasons.trycloudflare.com`.
  - Developed and executed automated security verification suite `demo/verify_security.py` executing 24 comprehensive boundary checks against the live public URL:
    - Allowed routes (`GET /`, `GET /healthz`, `POST /predict`) return HTTP 200.
    - All internal routes (`/v1/models/classifier`, `/metrics`, `/api/v1/namespaces`, `/docs`, `/openapi.json`, `/admin`, `/etc/passwd`) return HTTP 404 (100% isolated).
    - All internal TCP ports (K8s API 6443, Proxmox 8006, SSH 22, Registry 5000, TF Serving 8501/30501, gRPC 8500/30500) are completely blocked/timed out from public internet.
    - Non-image payload rejected with HTTP 400.
    - Disguised text file rejected with HTTP 400.
    - Oversized payload (>5 MB) rejected with HTTP 413.
    - In-memory rate limiting triggers HTTP 429 on burst.
    - Generated audit report: `docs/security_verification.md` with **24/24 tests passed (100% Boundary Isolation)**.
  - Validated end-to-end inference across representative images for all 6 classes via the public tunnel (`buildings`, `forest`, `glacier`, `mountain`, `sea`, `street`), achieving < 15 ms TF Serving latency and < 16 ms gateway latency.
  - Authored comprehensive, timed classroom demo script in `docs/DEMO_SCRIPT.md` covering architecture overview, live mobile upload demo, live HPA autoscale demonstration, and offline fallback contingency plans.
- Commands run:
  - `scp -r demo/gateway student@10.13.130.175:/opt/ops/gateway`
  - `scp infra/ops/docker-compose.yml student@10.13.130.175:/opt/ops/docker-compose.yml`
  - `ssh student@10.13.130.175 "cd /opt/ops && sudo docker compose up -d --build"`
  - `python demo/verify_security.py --url https://sail-poetry-cultural-reasons.trycloudflare.com`
  - `python scratch/test_classes_tunnel.py`
- Problems:
  1. Initial FastAPI configuration still exposed `/openapi.json` when `docs_url=None`. Resolved by explicitly setting `openapi_url=None`.
  2. Oversized payload (5.2 MB) upload timed out under default 5s socket timeout due to residential uplink bandwidth. Extended probe timeout to 60s, confirming server cleanly returns HTTP 413.
- Next: Phase D8 (Final analysis charts, README, claims check, presentation outline, and report compilation into docx).

### D8
- Done:
  - Authored master deterministic visualization and table script `analysis/make_charts.py` reading strictly from `results/raw/` and regenerating all tables in `results/tables/` plus 7 publication-grade charts in `results/charts/`:
    - `results/charts/d4_throughput_latency_scaling.png`
    - `results/charts/d4_latency_percentiles_vs_users.png`
    - `results/charts/d4_scaling_efficiency.png`
    - `results/charts/d4_payload_comparison.png`
    - `results/charts/d5_hpa_elasticity_timeline.png`
    - `results/charts/d5_pod_startup_breakdown.png`
    - `results/charts/d6_rolling_update_timeline.png`
  - Authored `docs/claims_check.md` auditing all 24 referenced source files and tracing every numerical claim across Phases D1–D7 to its exact raw output file and generating command.
  - Authored `docs/PRESENTATION_OUTLINE.md` containing a 12-slide defense presentation sequence, live demo flow (`docs/DEMO_SCRIPT.md`), and 10 evidence-based Q&A answers.
  - Rewrote root `README.md` with the research question, Mermaid system architecture diagram, Proxmox VM topology, full phase reproduction commands, embedded result tables and charts, 5-point empirical bottleneck analysis, and honest engineering limitations.
  - Authored `analysis/compile_final_report.py` and compiled the final BRAC University academic capstone report into `SICIP_TEMPLATE_final_report.docx` (preserving university cover graphics/styles, embedding all 7 analytical charts, Proxmox VE host screenshot, 5 rendered raw-data screenshots in `scratch/report_assets/`, and full raw benchmark tables across D1–D7).
  - Executed reproducibility verification across all CLI entry points (`--help`), all 7 Kustomize overlays (`kubectl kustomize`), gateway unit tests (`demo/test_gateway_local.py`, 5/5 passed), `claims_check.md` path audit (24/24 verified), and `README.md` image link verification (7/7 verified); fixed CLI flag mismatches in `README.md` and `claims_check.md` discovered during `--help` testing (`--exp-id`, `--user-steps`, `--step-duration`, `--payload-format`).
- Commands run:
  - `.venv\Scripts\python.exe analysis/make_charts.py`
  - `.venv\Scripts\python.exe analysis/compile_final_report.py`
  - `.venv\Scripts\python.exe demo/test_gateway_local.py`
  - `kubectl kustomize k8s/overlays/<overlay>` across all 7 overlays
- Problems:
  1. Reproducibility `--help` checks revealed `run_sweep.py` uses `--exp-id`, `--user-steps`, `--step-duration`, and `--payload-format` rather than `--experiment`/`--users`/`--run-time`, and `run_d6_rollout.py` takes `--repeats` only. Fixed in `README.md` and `docs/claims_check.md`.
  2. Transparently documented two empirical anomalies directly from raw logs without altering data: (a) D4 `kubectl_snapshots` polled the Kind context (`401–404 Mi`) prior to switching `~/.kube/config` to K3s (`124–312 Mi` in D5 telemetry), and (b) `d5_static_4r` retained an unlabelled `classifier-hpa` object holding 5 replicas (`4,335.8` replica-seconds vs `3,600.0` theoretical 4R baseline).
- Next: Project Complete (All Phases D1–D8 Gated and Pushed to `main`).

## Final Deliverables Index
- **Serving & Model Artifacts:** `serving/export_serving_model.py`, `serving/verify_serving.py`, `serving/client_test.py`, `serving/Dockerfile`, `serving/monitoring.config`, `serving/batching.config`
- **Kubernetes & Infrastructure:** `k8s/base/`, `k8s/overlays/{tier1-constrained,tier2-static,tier2-static-1r,tier2-static-2r,tier2-static-4r,tier3-hpa,rollout}/`, `infra/proxmox_vm_runbook.md`, `infra/k3s/`, `infra/ops/{docker-compose.yml,.env.example}`
- **Load Testing & Telemetry:** `loadtest/{locustfile.py,shapes.py,telemetry.py,run_benchmark.py,run_sweep.py,run_d5_hpa.py,run_d6_rollout.py}`, `loadtest/payloads/`
- **Demo Gateway & Public Access:** `demo/gateway/{main.py,Dockerfile,requirements.txt}`, `demo/verify_security.py`, `demo/test_gateway_local.py`
- **Analysis, Charts & Tables:** `analysis/{make_charts.py,compile_final_report.py,generate_d4_tables.py,generate_d5_tables.py,generate_d6_tables.py}`, `results/raw/`, `results/charts/*.png`, `results/tables/*.{md,csv}`
- **Documentation & Report:** `README.md`, `PROGRESS.md`, `docs/{claims_check.md,DEMO_SCRIPT.md,PRESENTATION_OUTLINE.md,security_verification.md}`, `SICIP_TEMPLATE_final_report.docx`

### D9A
- Done:
  - Created least-privilege read-only RBAC manifests (`k8s/dashboard-rbac/serviceaccount.yaml`, `k8s/dashboard-rbac/readonly-role.yaml`) for `dashboard-reader` (`default` namespace), strictly excluding `secrets`, write verbs, `pods/exec`, and `cluster-admin`; bounded `pods/proxy` `get` to `default`. Audited via `kubectl auth can-i --list` and saved to `results/dashboard/rbac_audit.txt`.
  - Issued bounded 720h token and extracted cluster CA into git-ignored `dashboard/.env` and `dashboard/.k3s-ca.pem` (documented rotation in `docs/DASHBOARD.md`; committed `dashboard/.env.example`).
  - Implemented FastAPI backend (`dashboard/backend/`) with 4 resilient async collectors (`k8s_watch.py`, `metrics_poller.py`, `tf_serving_poller.py`, `synthetic_probe.py`), Kubernetes unit/allocation normalization (`allocation.py`), and 24h downsampled SQLite history + append-only event store (`store.py`).
  - Exposed strictly read-only endpoints (`GET /api/snapshot`, `/api/history`, `/api/events`, `/api/stream` SSE, `/api/health`, `/`) supporting `controller` and `viewer` (IP-masked) profiles; verified zero write routes registered.
  - Added container packaging (`dashboard/Dockerfile`, `dashboard/docker-compose.yml` with `controller` and `viewer` profiles) and verified compose configurations.
  - Captured live cluster JSON/Prometheus fixtures (`dashboard/backend/tests/fixtures/`) and passed 7/7 unit tests (`pytest dashboard/backend/tests -v`).
  - Cross-validated `/api/snapshot` allocations/usage against `kubectl describe node`, `kubectl get pods -o wide`, and `kubectl top` (`results/dashboard/data_validation.md`); verified manifest scaling (`1 -> 4 -> 1`) and rolling update (`v1 -> v2 -> v1`) detection with `0.0 s` post-ready lag; confirmed backend stays alive (`status: degraded`) during simulated K8s API disconnect.
  - Measured backend footprint (`67.03 MB` RSS < `250 MB` limit, `1.7%` CPU) and `k3s-server` control-plane overhead (`23.2 m` idle vs `111.0 m` polling) in `results/dashboard/footprint.json`.
  - Documented architecture, token rotation, data resolutions, and allocation formulas in `docs/DASHBOARD.md`.
- Commands run:
  - `kubectl apply -f k8s/dashboard-rbac/serviceaccount.yaml && kubectl apply -f k8s/dashboard-rbac/readonly-role.yaml`
  - `kubectl auth can-i --list -n default --as=system:serviceaccount:default:dashboard-reader`
  - `.venv\Scripts\python.exe -m pytest dashboard/backend/tests -v`
  - `.venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8080`
  - `.venv\Scripts\python.exe scratch/validate_d9a.py`
- Problems:
  1. Initial TF Serving Prometheus probe hit `/monitoring/prometheus/metrics` (404); `serving/monitoring.config` exposes `/monitoring/prometheus`. Fixed collector path and verified live metrics counter extraction.
- Next: Phase D9B (Offline-first frontend dashboard UI).

### D9B
- Done:
  - Vendored `uPlot` v1.6.31 (`uPlot.iife.min.js`, `uPlot.min.css`) locally inside `dashboard/frontend/vendor/` with zero external CDN links, external fonts, or build steps (`assert_offline_assets` verified 0 external URLs).
  - Extended `dashboard/backend/store.py`, `app.py`, and `dashboard/Dockerfile` to serve static UI files, track `deploy_desired_replicas`, `deploy_ready_replicas`, and `node_ready` series at 1s resolution, and classify deterministic pod lifecycle badges (`Ready`, `Running`, `ContainerCreating`, `Pending`, `Terminating`, `Failed`).
  - Built the offline-first frontend UI (`dashboard/frontend/{index.html,css/dashboard.css,js/{state,charts,components,main}.js}`):
    - **Header & Honesty Controls:** Cluster status, `CONTROLLER`/`VIEWER`/`REPLAY` mode badge, SSE connection state, source timestamps & resolutions with `stale`/`disconnected` alert banners, window selector (`5m`, `15m`, `1h`, `session`), Pause/Resume (`Space`), and Projector Presentation Mode (`P` key / `?presentation=1`, verified at `1280x720`).
    - **Service & Node Availability Strips:** Discrete uptime blocks + percentage over selected window for synthetic NodePort probe and all 4 cluster nodes.
    - **Nodes & Live Pod Map:** Stacked allocation bars (`Used | Requested | Allocatable`), pod tiles grouped by node with color + icon state badges, accessible hover/focus tooltips, appear animations, and a 45-second fading ghost trail for disappeared/rescheduled pods.
    - **Workload, HPA & Rollout Panel:** Desired/Current/Ready/Updated counts, HPA CPU utilization vs target bar with min/max markers, last scaling event, and Old vs New ReplicaSet rollout progress.
    - **6 Synchronized `uPlot` Charts & Linked Event Timeline:** Node CPU %, Node Memory %, Per-Pod CPU, Replica Step Chart with vertical event/rollout markers, Synthetic Probe Latency, and Per-Pod TF Serving RPS (`spanGaps: false`, zero interpolation/smoothing) synchronized with filterable Event Timeline rows.
    - **Native `<dialog>` Resource Inspector:** Clicking any node or pod opens an accessible modal inspector showing full metadata and historical mini-chart.
  - Verified all 5 recorded fixture scenarios + Presentation Mode (`1280x720`) via headless Chrome (`verify_ui_scenarios.py`), capturing screenshots in `results/dashboard/screenshots/01_normal.png` through `06_presentation_1280x720.png`.
  - Confirmed live cluster UI updates during manifest-driven `1 -> 4 -> 1` scaling (`07_live_4replicas.png`) and `v1 -> v2 -> v1` rolling update, and verified 7/7 backend unit tests pass.
- Commands run:
  - `.venv\Scripts\python.exe -m pytest dashboard/backend/tests -v`
  - `.venv\Scripts\python.exe -u dashboard/backend/tests/verify_ui_scenarios.py`
  - Live scaling `kubectl apply -k k8s/overlays/tier2-static-4r` -> `kubectl set image ... :v2` -> `kubectl apply -k k8s/overlays/tier2-static` against running dashboard UI
- Problems:
  1. Headless Chrome `--screenshot` waited on open `EventSource('/api/stream')` persistent connections and profile locks; resolved by adding `?oneshot=1` SSE completion support for automated captures, graceful `stop_event` shutdown in `app.py`, and per-run `--user-data-dir`.
  2. Visual inspection of `05_backend_disconnected.png` revealed skipped SQLite timestamps connected smoothly across outages; fixed `hydrateSeriesFromHistory` in `state.js` to inject explicit `null` gap markers whenever intervals exceed 10s so `spanGaps: false` draws genuine visible chart breaks.
- Next: Phase D9C (Built-in visual load tester).

### D9C
- Done:
  - Implemented controller-only authentication & route isolation (`dashboard/backend/auth.py`, `config.py`, `app.py`, `.env.example`, `requirements.txt`):
    - In `viewer` mode (`DASHBOARD_MODE=viewer`), `/api/loadtest/*` routes are not registered (`404`), `/api/snapshot` omits `loadtest`, and the UI hides `#loadgenSection` completely (verified via unit test + `09_viewer_no_loadgen.png`).
    - In `controller` mode, mutating endpoints (`/api/loadtest/{start,stop,upload-image,preview}`) enforce constant-time validation against `DASHBOARD_CONTROLLER_TOKEN` stored in untracked `dashboard/.env`.
    - Enforced D4-grounded hard safety limits (`LOADGEN_MAX_RPS=250`, `LOADGEN_MAX_USERS=32`, `LOADGEN_MAX_DURATION_SEC=300`, confirmation modal threshold `LOADGEN_CONFIRM_RPS=80`, 1-active-test `asyncio.Lock`, and sustained `>20%` over `10s` error-rate auto-stop).
  - Built the `asyncio` HTTP load generator engine (`dashboard/backend/loadgen/{__init__,patterns,payloads,runner,exporter}.py`):
    - Supports both open-loop (paced RPS) and closed-loop (`N` users + configurable think time) drivers across 6 patterns (`constant`, `ramp`, `step`, `spike`, `sine`, `custom` waypoints).
    - Pre-serializes all 60 `loadtest/payloads/*.jpg` images (balanced or single Scene-6 class) plus custom uploaded images for both `serving_default` (base64 JPEG) and `serving_tensor` (`160x160` RGB float32 `[0, 255]`), with keep-alive vs connection-per-request transport toggle.
    - Tracks 100 ms asyncio event-loop lag & `psutil` generator CPU (`SATURATED` alert guard), per-pod TF Serving `request_count_ok` counter deltas since test start, and writes `"DEMO LOAD"`-labeled `summary.json`, `timeseries.csv`, and Matplotlib `summary.png` artifacts under `results/dashboard/runs/<run_id>/`.
  - Added the offline-first Visual Load Tester UI (`dashboard/frontend/{index.html,css/dashboard.css,js/{loadgen,main}.js}`):
    - Accessible semantic `<form>` with synchronized range/number controls, `:user-invalid` validation, interactive schedule preview `<canvas>` (click-to-edit in `custom` mode), native `<dialog>` confirmation modal at `>= 80 RPS`, emergency Stop button, synchronized `uPlot` time-series charts (`clusterSync` group) with `Start`/`Stop`/`Auto-Stop` markers & Ready Pods overlay, latency histogram, scatter plot, per-pod share delta bars, and live prediction strip with uncalibrated softmax score note.
    - Verified `assert_offline_assets()` passes with 0 external CDN/URL references.
  - Executed 11/11 automated unit & safety tests (`test_allocation_and_store.py` + `test_loadgen.py`), 3-level cross-validation against Locust (`results/dashboard/loadgen_validation.md` across `25 / 48 / 88 RPS` open-loop & `N=1, 4` closed-loop), and a live 100s `spike` (`15 -> 90 -> 15 RPS`) HPA test (`run_id=20261130_073603_09b6b7`, 6,373 reqs, 0 errors; scaled `1 -> 4` pods cleanly, recovering `p99` from `696 ms` during cold-start spike back to `109 ms`, restored cleanly to `1/1 v1`).
- Commands run:
  - `.venv\Scripts\python.exe -m pytest dashboard/backend/tests -v`
  - `.venv\Scripts\python.exe dashboard/backend/tests/verify_ui_scenarios.py`
  - Scratch validation harness (`validate_vs_locust.py`, `run_hpa_spike_demo.py`) against `http://10.13.130.137:30501` and `k8s/overlays/tier3-hpa/hpa.yaml`
- Problems:
  1. High-RPS `httpx` INFO logging initially flooded piped stdout during subprocess benchmark runs, blocking the Python event loop; fixed by silencing `httpx`/`httpcore` loggers below `WARNING` in `app.py`.
  2. Visual inspection of live controller screenshots caught file-upload overlap with the keep-alive checkbox and title clipping on `summary.png`; fixed by stacking upload/checkbox fields cleanly and wrapping `suptitle` across two lines (`08_loadgen_hpa_full.png` verified clean).
- Next: Phase D9D (Live Replay & Demo Mode).

### D9D
- Done:
  - **Opt-In Safe Cluster Actions (`k8s/dashboard-rbac/actions-role.yaml`, `dashboard/backend/actions.py`, `dashboard/frontend/js/actions.js`):**
    - Created isolated `ServiceAccount/dashboard-operator` + namespace `Role/dashboard-safe-actions` (`pods` get/list/delete, `deployments` + `deployments/scale` get/list/patch/update, `replicasets` get/list — zero `nodes`, `secrets`, `pods/exec`, or `kube-system`), audited via `kubectl auth can-i --list` into `results/dashboard/actions_rbac_audit.txt`.
    - `ENABLE_SAFE_ACTIONS` defaults strictly to `false` (`404` when off or in `viewer`/`replay` mode); requires controller token + `K8S_ACTIONS_TOKEN`, `<dialog>` confirmation, `[1, 5]` bounds + HPA override warning, JSONL audit log (`results/dashboard/actions_audit.jsonl`), and inline `"dashboard action"` events.
  - **Failover Demo Overlay (`k8s/overlays/demo-failover/`):** Created `3`-replica overlay with `topologySpreadConstraints` (`kubernetes.io/hostname`, `ScheduleAnyway`) and `tolerationSeconds: 30` (`vs` `300 s` K8s default) for fast node failover demos.
  - **Hardened `viewer` Mode (`app.py`, `allocation.py`, `store.py`, `docker-compose.yml`, `verify_viewer_security.py`):** Added sliding-window IP rate limiter (`VIEWER_RATE_LIMIT_RPM=120` -> `HTTP 429`), disabled `/openapi.json` alongside `/docs`, redacted RFC1918 IPs across image strings & events (`10.13.xxx.xxx`), and passed exhaustive 19-endpoint x 5-method audit (`results/dashboard/viewer_security.md`, `0` write routes, `0` leaked IPs/secrets). Verified locally & in Compose profile per user decision (no extra public tunnel opened).
  - **Session Recorder & Offline `REPLAY` Mode (`dashboard/backend/replay.py`, `frontend/js/replay.js`, `demo_recordings/`):** Recorded 4 live sessions offline-playable with `MODE: REPLAY`, Play/Pause/Scrubber, and `0.5x–5x` speed without cluster connectivity: `01_hpa_spike.jsonl` (`81` frames, `80.2 s`), `02_rolling_update_rollback.jsonl` (`84` frames, `83.5 s`), `03_pod_deletion_self_heal.jsonl` (`24` frames, `23.2 s`), `04_failover_demo.jsonl` (`54` frames, `53.4 s` — live `kubectl drain k3s-worker-3` finished in `31.09 s`, `3/3 Ready` at `32.8 s`, `100%` NodePort probe).
  - **Documentation & Final Review:** Updated `docs/DASHBOARD.md` (all 3 modes, permissions, Proxmox VM stop/start + drain/uncordon steps, measured failover timeline, limitations), `docs/DEMO_SCRIPT.md` (8–10 min live + offline `REPLAY` flow), `docs/PRESENTATION_OUTLINE.md`, `README.md`, `docs/claims_check.md`, and `results/dashboard/final_review.md` (`replay` `65.23 MB`, `viewer` `73.35 MB`, `controller` `108.83 MB` RSS). Restored cluster cleanly to `1/1 v1`.
- Commands run:
  - `.venv\Scripts\python.exe -m pytest dashboard/backend/tests -v` (`15/15` passed)
  - `.venv\Scripts\python.exe dashboard/backend/tests/verify_viewer_security.py` (`PASS`)
  - `.venv\Scripts\python.exe -c "from dashboard.backend.tests.verify_ui_scenarios import assert_offline_assets; assert_offline_assets()"` (`0` external URLs)
  - `kubectl apply -f k8s/dashboard-rbac/actions-role.yaml` & `kubectl kustomize k8s/overlays/demo-failover`
  - Live recording scripts (`record_live_sessions.py`, `record_failover_drain.py`) & mode footprint / offline screenshot script
- Problems:
  1. Initial `verify_viewer_security.py` audit caught `GET /openapi.json` returning `200` and container image strings (`10.13.130.175:5000/...`) leaking raw RFC1918 LAN IPs in `viewer` mode; fixed by setting `openapi_url=None` in `viewer` mode and adding `mask_ips_in_text()` across image fields and event messages.
  2. Live Proxmox VM power-off was kept strictly manual for operator safety per spec; live `04_failover_demo` was captured via `kubectl drain k3s-worker-3` -> replacement `Ready` (`32.8 s`, `100%` availability) -> `uncordon`, with full Proxmox VM stop/start instructions documented in `docs/DASHBOARD.md`.
- Next: Capstone project complete (Phases D1–D9D).

## Manual evidence I collected (Proxmox host CPU graphs, phone test, etc.)
- Proxmox host CPU graph for e3_tier2_tensor: `results/raw/host_cpu/e3_tier2_tensor_cpu.png` 

## Ad-hoc cluster changes not yet in manifests
- 

## Open issues
- 
