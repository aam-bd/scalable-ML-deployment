# Phase D2: Manifests, load test tooling and laptop prototype (kind)

You are starting Phase D2 of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `PROGRESS.md` (confirm D1 is complete; if not, stop and tell me)

Write a short plan and wait for my approval. Do only this phase. Do not install system packages without telling me first.

## Purpose

Debug everything on the laptop first (Docker + `kind`), so the Proxmox phase only has to move working files. **Numbers from this phase are for debugging only and never appear in final results.**

## Tasks

1. **Prerequisites check.** Verify `docker`, `kubectl`, `kind` are installed and report versions. If something is missing, tell me what and how you propose to install it, and wait.
2. **kind cluster.** Create a config with a NodePort mapping to the laptop. Install metrics-server (kind needs the kubelet insecure-TLS argument; document it as a kind-only difference). Load `classifier-serving:v1` into the cluster.
3. **Manifests with Kustomize** in `k8s/`:
   - `base/`: Deployment (pinned image, `resources` from the D1 measurements, readiness and liveness probes, `terminationGracePeriodSeconds`, `preStop` sleep), Service (NodePort).
   - Readiness must only pass when the model is actually **AVAILABLE** (use what you learned in D1 about the status endpoint while loading; if the HTTP endpoint answers 200 during loading, use a check that inspects the model state). Document the probe design.
   - `overlays/tier1-constrained`, `tier2-static` (replica count as a parameter), `tier3-hpa` (autoscaling/v2, CPU 50%, min 1, max 5, `behavior.scaleDown.stabilizationWindowSeconds: 60`).
4. **Load test tooling** in `loadtest/`:
   - `locustfile.py`: default path REST with base64 JPEG (`serving_default`), selectable alternative for `serving_tensor`. Pre-encode all payloads **once at startup** (at least 50 images copied into `loadtest/payloads/`, used only as payloads) so Locust does not spend CPU encoding. Support running with several worker processes.
   - `shapes.py`: a Locust `LoadTestShape` for the HPA ramp (parameters from environment variables).
   - `telemetry.py`: every 5 seconds write a CSV with UTC epoch timestamp, ready and desired replicas, HPA current CPU %, per pod CPU and memory (from `kubectl top`), using Unix timestamps so it can be aligned with Locust history.
   - `run_benchmark.py`: the harness described in the spec (creates `results/raw/<run_id>/` with `metadata.json`, Locust CSVs, telemetry CSV, per-pod request counts before and after via the TF Serving monitoring endpoint, a `kubectl top` snapshot). Keep it generic so D4, D5, D6 only change parameters.
5. **Smoke tests on kind.** Deploy tier1, send a short Locust run, and confirm the harness produces all files. Deploy tier3 and run a short, aggressive ramp to confirm the HPA scales up and down at least once. Confirm requests reach more than one pod (use per pod request counts).
6. **Scripts**: `make`-style helpers or shell scripts to create, reset and delete the kind cluster.
7. Update `PROGRESS.md` (probe design, any kind-vs-real differences, files created).

## Do NOT

- Touch the Proxmox server or any VM.
- Save prototype measurements into `results/` as if they were real results (use a clearly named `scratch/` folder that is git-ignored).
- Start D3.

## Gate

Manifests apply cleanly, pods become Ready only after the model is AVAILABLE, the harness and telemetry produce complete output, an HPA scale-out and scale-in event was observed on kind, and `PROGRESS.md` is updated.
