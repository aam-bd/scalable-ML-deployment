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
| D4 Static scaling benchmarks | in progress | | |
| D5 HPA elasticity | not started | | |
| D6 Rollout and rollback | not started | | |
| D7 Tunnel and demo gateway | not started | | |
| D8 Analysis and report | not started | | |

## Results so far (real numbers only, with source files)

| Item | Value | Source file |
|---|---|---|
| Image size / model load time / idle memory | 181.68 MB / 1.690 s / 132.7 MB | `results/raw/d1_container_baseline.json` |
| Equivalence vs Phase 4 model (top-1 agreement, max prob diff) | 100.00% (240/240), max diff = 2.384e-06 | `results/raw/d1_equivalence.json` |
| Memory after 50 / 500 requests | 274.6 MB / 365.3 MB | `results/raw/d1_container_baseline.json` |
| Single-thread latency (median / p95) | 30.48 ms / 45.41 ms | `results/raw/d1_container_baseline.json` |
| Max sustainable RPS: Tier 1 | | |
| Max sustainable RPS: Tier 2 (1 / 2 / 4 replicas) | | |
| Base64 JPEG vs JSON tensor | | |
| HPA: spike to first scale-up / new pod Ready / p95 recovered | | |
| Rollout v1 to v2: failed requests | | |
| Rollback: failed requests | | |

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
- Commands run:
- Problems:
- Next:

### D5
- Done:
- Commands run:
- Problems:
- Next:

### D6
- Done:
- Commands run:
- Problems:
- Next:

### D7
- Done:
- Commands run:
- Problems:
- Next:

### D8
- Done:
- Commands run:
- Problems:
- Next:

## Manual evidence I collected (Proxmox host CPU graphs, phone test, etc.)
- 

## Ad-hoc cluster changes not yet in manifests
- 

## Open issues
- 
