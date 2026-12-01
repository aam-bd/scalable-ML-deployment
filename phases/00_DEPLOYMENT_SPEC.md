# Deployment Spec: Scalable ML Model Serving with Kubernetes and TensorFlow Serving

> Shared spec for every deployment phase (D1 to D8). Put it in the project root. Fill in the **Environment** section before Phase D1.

## 1. Objective and research question

Take the trained, exported Intel Image Classification model (MobileNetV2) and deploy it as a scalable, observable inference service on a self-built Kubernetes cluster. The model is a fixed black box. The deliverable is the **measured behavior of the deployment**.

Research question:

> How do resource limits, replica count and autoscaling affect the throughput, latency and reliability of an ML inference service, and does a model update keep the service available?

## 2. Inputs (read-only)

From the training project (Phase 4 output):

- `artifacts/saved_model/` (raw 0-255 float input, preprocessing inside the model)
- `artifacts/intel_mobilenetv2.keras`
- `artifacts/class_names.json`, `artifacts/preprocessing_config.json`
- Optional for the rollout demo: a second model (for example the Phase 5 scratch model in `artifacts/alt_scratch/`)

Copy them into `model_source/` in this project and record SHA-256 hashes in `PROGRESS.md`. **Never modify the originals.**

## 3. Environment (fill in before D1)

- Laptop: Windows 11 / WSL2 (Intel Core i5 / control machine), IP `10.13.130.140`. Role: control machine, load generator, presentation. Connected by Ethernet: yes
- Server: Proxmox VE (`10.13.130.18:8006`) on AMD Ryzen 7 5700X (8 cores / 16 threads), 32 GB RAM, RTX 3050 (not used for this project)
- Existing VMs: VMs 106 to 113 (student VMs). Do **not** touch VMs other than the ones listed below.
- Subnet and IPs of the new VMs: `10.13.130.0/24`:
  - VM 101 (`k3s-worker-1`): `10.13.130.179` (3 vCPU, 4 GB RAM, CPU type host, ballooning off, swap off)
  - VM 102 (`k3s-worker-2`): `10.13.130.178` (3 vCPU, 4 GB RAM, CPU type host, ballooning off, swap off)
  - VM 103 (`k3s-worker-3`): `10.13.130.177` (3 vCPU, 4 GB RAM, CPU type host, ballooning off, swap off)
  - VM 104 (`k3s-server`): `10.13.130.137` (2 vCPU, 3 GB RAM, CPU type host, ballooning off, swap off)
  - VM 105 (`ops`): `10.13.130.175` (2 vCPU, 2 GB RAM, CPU type host, ballooning off, swap off)
- SSH user and key for the new VMs: user `student`, public key `~/.ssh/id_ed25519.pub` configured on all 5 VMs (never commit keys)
- Domain on Cloudflare for a named tunnel: `none, use quick tunnel` (free tier trycloudflare.com quick tunnel)
- Chosen input resolution from training: `160 x 160` (from `artifacts/training_config.json`)
- Latency SLO used for "max sustainable RPS": `p95 < 200 ms` (to be confirmed after D4 baseline)

## 4. Target architecture

```text
Laptop (Kali, wired LAN)
  Locust + telemetry script + kubectl + browser
        |  LAN (benchmarks always use this path)
        v
Proxmox server
  Ops VM      : private registry, cloudflared, demo gateway (Docker Compose)
  K3s server  : control plane, metrics-server
  Workers x3  : TF Serving pods (custom image with baked model)
  Service (NodePort) + HPA (autoscaling/v2, CPU)

Public audience -> Cloudflare Tunnel -> demo gateway only (never the cluster directly)
```

### New VMs (starting sizes, adjust after measuring)

| VM | vCPU | RAM | Role |
|---|---|---|---|
| k3s-server | 2 | 3 GB | K3s control plane |
| k3s-worker-1, -2, -3 | 3 each | 4 GB each | TF Serving pods |
| ops | 2 | 2 GB | registry, cloudflared, demo gateway |

Proxmox settings for the new VMs: CPU type **host** (TensorFlow needs AVX, the default `kvm64` hides it), memory ballooning off, swap off on K3s nodes, static IPs.

## 5. Hard rules (apply to every phase)

1. **Inputs are read-only.** Never modify or overwrite the training project's artifacts.
2. **Infrastructure safety.**
   - Touch only the new VMs listed above. Never stop, modify, snapshot or delete any other VM.
   - Never run commands on the Proxmox host. VM creation and Proxmox settings are done by me from a runbook you write.
   - Ask for explicit approval before any destructive command (delete, wipe, reset, force).
   - Never put secrets (SSH keys, tunnel tokens, kubeconfig) in the repo, logs or reports. Use `.env` files listed in `.gitignore`.
   - Do not expose anything to the public internet except the demo gateway, through the tunnel.
3. **Pinned versions.** Pin the TF Serving image tag (matching the TensorFlow major.minor used for export), K3s version and Python packages. Never use `latest`. Record image digests.
4. **Everything as code.** Cluster changes go through manifests in `k8s/` (Kustomize overlays). No ad-hoc `kubectl edit` or `patch`. If you must, record it in `PROGRESS.md` and then put it in the manifests.
5. **Benchmark rules.**
   - Benchmarks run over the wired LAN from the laptop. **Never** benchmark through the Cloudflare tunnel.
   - Change one variable at a time. Keep the same payload set, image, and node placement across compared runs.
   - Discard a warm-up period, repeat every configuration at least 3 times, report the median and the spread, and report outliers instead of deleting them.
   - Before each run, make sure no other load is active on the server (other VMs idle) and the laptop's CPU stays below 80% during the run (otherwise the generator is the bottleneck and the run is flagged).
   - Record a `metadata.json` per run (git commit, image digest, overlay, replicas, resources, signature, Locust args, date, node info).
   - Numbers from the laptop `kind` prototype are for debugging only and **never** appear in the final results.
6. **Honesty.** Never invent or estimate numbers. Every figure in a report comes from a file in `results/` produced by a command that actually ran. Failed or invalid runs are recorded and explained, not hidden. Claim "zero downtime" only if measured failures were zero in all repeats.
7. **Scope.** Do only what the current phase asks. Do not start the next phase.
8. **Progress log.** Read `PROGRESS.md` at the start of each phase and update it at the end (what was done, commands run, key numbers with source files, problems, next step).

## 6. Experiment design

### Resource tiers (same model, same image)

| Tier | Mode | Replicas | CPU request / limit | HPA |
|---|---|---|---|---|
| 1 | Resource-constrained | 1 | 250m / 500m | off |
| 2 | Resource-available (static) | 1, 2, 4 | 500m / 1000m | off |
| 3 | Elastic | 1 to 5 | 500m / 1000m | on, 50% CPU, scale-down window 60 s |

Memory request/limit are set from the measured TF Serving footprint in D1 (starting guess: 512Mi / 1Gi).

### Load profile for static runs (saturation sweep)

User steps `<1, 2, 4, 8, 16, 32, 64>`, 60 s per step after a 30 s warm-up, 3 repeats, 60 s cooldown between repeats. Collect RPS, p50, p95, p99, failure rate per step. "Max sustainable RPS" = highest step with p95 within the SLO and failure rate below 1%.

### Other experiments

- Payload format: base64 JPEG (`serving_default`) vs raw float tensor JSON (`serving_tensor`)
- HPA ramp: low load, spike, hold, drop, observe scale-in
- Rolling update `v1` to `v2` under constant load, then rollback; a broken `v3` as a negative test
- Optional: TF Serving request batching on/off, gRPC vs REST

## 7. Target repository structure

```text
scalable-tf-serving-k8s/
├── model_source/                 # copied inputs + hashes (read-only)
├── models/classifier/<version>/  # exported serving models (git-ignored if large)
├── serving/
│   ├── export_serving_model.py
│   ├── verify_serving.py
│   ├── client_test.py
│   ├── Dockerfile
│   ├── monitoring.config
│   └── batching.config
├── k8s/
│   ├── base/                     # deployment.yaml, service.yaml
│   └── overlays/                 # tier1-constrained, tier2-static, tier3-hpa, rollout
├── infra/
│   ├── proxmox_vm_runbook.md
│   ├── k3s/                      # install scripts, registries.yaml
│   └── ops/                      # docker-compose for registry, gateway, cloudflared
├── loadtest/
│   ├── locustfile.py
│   ├── shapes.py                 # HPA ramp shape
│   ├── payloads/                 # sample images
│   ├── run_benchmark.py
│   └── telemetry.py
├── demo/gateway/                 # FastAPI demo gateway
├── analysis/make_charts.py
├── results/{raw,charts,tables}/
├── docs/                         # DEMO_SCRIPT.md, PRESENTATION_OUTLINE.md, claims_check.md
├── PROGRESS.md
├── requirements.txt
└── README.md
```

## 8. Definition of done (whole project)

A verified serving image runs on the Proxmox K3s cluster. Tier 1, Tier 2 and Tier 3 experiments are measured with repeats. A rolling update and rollback are measured under load. A public demo URL works through the tunnel without exposing anything else. Charts and the README are generated from raw results, every claim traces to a file, and the limitations (single physical host, CPU only, baked-in model) are stated openly.
