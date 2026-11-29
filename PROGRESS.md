# DEPLOYMENT PROGRESS

> The agent updates this file at the end of every phase. A new session must be able to resume from this file and the files on disk.

## Environment
- Laptop (Kali, i5 11th gen, 16 GB), wired: 
- Server (Proxmox, Ryzen 7 5700X, 32 GB): 
- New VMs and IPs (no secrets): 
- TF Serving image tag / digest: 
- K3s version: 
- Chosen input resolution: 
- Latency SLO (confirmed in D4): 

## Input hashes (model_source/)
| File | SHA-256 |
|---|---|
| | |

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
