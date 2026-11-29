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
- TF Serving image tag / digest: `tensorflow/serving:2.18.0` (to be finalized in D1)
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
| D1 Serving model and local Docker | not started | | |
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
| Image size / model load time / idle memory | | |
| Equivalence vs Phase 4 model (top-1 agreement, max prob diff) | | |
| Max sustainable RPS: Tier 1 | | |
| Max sustainable RPS: Tier 2 (1 / 2 / 4 replicas) | | |
| Base64 JPEG vs JSON tensor | | |
| HPA: spike to first scale-up / new pod Ready / p95 recovered | | |
| Rollout v1 to v2: failed requests | | |
| Rollback: failed requests | | |

## Log

### D1
- Done:
- Commands run:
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
