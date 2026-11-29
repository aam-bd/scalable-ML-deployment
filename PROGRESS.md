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
| D2 Manifests, tooling, kind prototype | not started | | |
| D3 Proxmox VMs, K3s, registry | not started | | |
| D4 Static scaling benchmarks | not started | | |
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
- Commands run:
- Problems:
- Next:

### D3
- Done:
- Commands run:
- Problems:
- Next:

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
