# Presentation Outline (`docs/PRESENTATION_OUTLINE.md`)

**Target Duration:** 12–15 minutes (Slides + Live Demo + Q&A)  
**Project Title:** Scalable, Observable, and Zero-Downtime TensorFlow Serving Deployment on Kubernetes (K3s)

---

## Slide-by-Slide Outline

### Slide 1: Title & Research Question
- **Title:** Production ML Inference Engineering: Scaling, Elasticity, and Zero-Downtime Upgrades on K3s Kubernetes
- **Key Message:** Deploying an ML model is only half the engineering challenge; this project empirically measures how container CPU limits, payload serialization, horizontal autoscaling, and rolling update strategies govern real-world tail latency ($p95 \le 100\text{ ms}$) and availability.
- **Visual:** Clean system title card with core research question and technology stack badges (TensorFlow Serving 2.18, K3s v1.31.2, Proxmox VE, Locust, FastAPI, Cloudflare Tunnel).

### Slide 2: Real-World Problem & System Objectives
- **Title:** From Trained Checkpoint to Resilient Inference Service
- **Key Message:** Naive Flask/Python model wrappers suffer from GIL contention, slow serialization, and downtime during updates. We bridge this gap using C++ TensorFlow Serving inside orchestrated Kubernetes clusters.
- **Visual:** 4 Core Engineering Pillars: (1) Predictable Latency SLO ($p95 \le 100\text{ ms}$), (2) Horizontal Scalability, (3) Elastic Autoscaling (HPA v2), (4) Zero-Downtime Model Lifecycle & Secure Edge Access.

### Slide 3: Model Architecture & Dual Serving Signatures
- **Title:** MobileNetV2 Classifier & Signature Design
- **Key Message:** Exported `intel_mobilenetv2.keras` (`2.27M` params, `92.50%` test accuracy on 6 Intel natural scene classes) with dual SavedModel signatures (`serving_default` base64 JPEG vs. `serving_tensor` float32) verified at `100.0%` top-1 parity.
- **Visual / Demo Artifact:** Architecture diagram of `serving_default` (in-graph `tf.io.decode_jpeg` + `tf.image.resize` + `Rescaling`) vs `serving_tensor`, backed by `results/raw/d1_equivalence.json`.

### Slide 4: Proxmox VE & K3s Cluster Topology
- **Title:** Isolated 5-VM Virtualized Kubernetes Testbed
- **Key Message:** Dedicated 5-VM Proxmox layout (`k3s-server`, 3 workers, `ops` node; `13 vCPU`, `17 GB` RAM) with zero swap, memory ballooning disabled, AVX2 passthrough, and local private registry (`10.13.130.175:5000`).
- **Visual:** Proxmox cluster screenshot (`results/raw/host_cpu/e3_tier2_tensor_cpu.png`) + Mermaid topology diagram.

### Slide 5: Static Scaling & Saturation Knee (Phase D4)
- **Title:** Identifying the Latency Knee Across CPU Tiers & Replicas
- **Key Message:** Raising per-pod CPU from Tier 1 (`250m/500m`) to Tier 2 (`500m/1000m`) more than doubles sustainable SLO throughput (`43.01` -> `93.04 RPS`); scaling to 4 replicas reaches `281.79 RPS` at `p95 = 97.0 ms` with `0.0%` failures.
- **Chart:** `results/charts/d4_throughput_latency_scaling.png` and `results/charts/d4_latency_percentiles_vs_users.png`.

### Slide 6: Horizontal Scaling Efficiency & Host Contention
- **Title:** Why 4 Replicas Don't Scale 4.0x on 3 Physical VMs
- **Key Message:** Horizontal scaling efficiency drops from `100.0%` (1R) to `87.1%` (2R) and `75.7%` (4R) because placing 4 pods onto 3 worker VMs forces 2 pods to share 3 vCPUs on one node alongside kube-proxy dispatch overhead.
- **Chart:** `results/charts/d4_scaling_efficiency.png`.

### Slide 7: Payload Serialization Overhead (Base64 JPEG vs. Raw Tensor)
- **Title:** The Hidden Tax of Raw Float JSON Payloads
- **Key Message:** Sending $160\times160\times3$ float32 arrays over REST JSON expands payloads by `27.98x` (`19.25 KB` -> `538.70 KB`), cuts sustainable throughput by `29.1%` (`93.04` -> `65.98 RPS`), and triples low-load p50 latency (`9.0` -> `27.0 ms`).
- **Chart:** `results/charts/d4_payload_comparison.png`.

### Slide 8: Dynamic HPA Elasticity Under Spike Load (Phase D5)
- **Title:** Automated Elastic Scale-Out & Cost-Latency Trade-Off
- **Key Message:** Across `627,267` requests (`0.000%` error rate), HPA reacted to traffic spikes in `3.7 s`, recovered under the `100 ms` SLO in `11.0 s` with zero oscillation, and revealed L4 iptables connection pinning during cooldown.
- **Chart:** `results/charts/d5_hpa_elasticity_timeline.png`.

### Slide 9: Pod Cold-Start Decomposition
- **Title:** Anatomy of a `2.7 s` Pod Startup
- **Key Message:** Across 15 newly spawned pods, Kubernetes scheduling took `0.0 s`, container init took `0.5 s`, and TF Serving SavedModel loading + JSON readiness probe (`"state": "AVAILABLE"`) dominated at `2.1 s`.
- **Chart:** `results/charts/d5_pod_startup_breakdown.png`.

### Slide 10: Zero-Downtime Rolling Updates & Fault Quarantine (Phase D6)
- **Title:** Upgrading & Rolling Back Live Models With Zero Dropped Requests
- **Key Message:** Combining `maxSurge: 1`, `maxUnavailable: 0`, `minReadySeconds: 10`, and `preStop: sleep 10` served `192,078` requests with `0` failures (`0.000%`); a corrupted `v3` model was quarantined at `0/1 Ready` (`0` requests served) while `v1` carried 100% of live traffic.
- **Chart:** `results/charts/d6_rolling_update_timeline.png`.

### Slide 11: Secure Public Demo Gateway & Cloudflare Tunnel (Phase D7)
- **Title:** Exposing Inference Without Exposing Infrastructure
- **Key Message:** A FastAPI gateway enforces 5 MB size limits, Pillow JPEG/PNG verification, in-memory IP rate limiting, and zero stack-trace leaks over an outbound Cloudflare Quick Tunnel (`24/24` security boundary checks passed).
- **Visual:** `docs/security_verification.md` summary table (`0` open inbound ports; K8s API, Proxmox, SSH, TF Serving unreachable).

### Slide 12: Live K3s Observability Dashboard & Visual Load Tester (Phases D9A–D9C)
- **Title:** Real-Time Kubernetes & TensorFlow Serving Cockpit (Offline-First)
- **Key Message:** Built a custom `67.03 MB` FastAPI + vendored `uPlot` dashboard unifying real-time K8s watch streams, `20s` `metrics-server` telemetry, `5s` TF Serving pod counters, and `1s` NodePort health with zero interpolation across outages (`+87.8 m` control-plane overhead).
- **Visual:** `results/dashboard/screenshots/08_loadgen_hpa_full.png` showing controller-only `DEMO LOAD` safety-capped spike testing (`250 RPS` cap, `>20%` auto-stop) driving HPA `1 -> 4` scale-out and `p99` recovery (`696 -> 109 ms`).

### Slide 13: Hardened Modes, Failover Overlay & Offline Session Replay (Phase D9D)
- **Title:** Security Separation (`controller` / `viewer` / `replay`) & Fast Node Failover
- **Key Message:** Read-only `viewer` mode removes all control/load-test/action endpoints (`404/405`), masks cluster/registry IPs (`10.13.xxx.xxx`), and enforces `120 RPM` rate limiting; opt-in `actions-role.yaml` remains off by default; `demo-failover` overlay cuts node-loss eviction toleration from `300 s` to `30 s`; recorded `.jsonl` sessions replay offline at `0.5x–5x`.
- **Visual:** `results/dashboard/screenshots/09_viewer_no_loadgen.png` & live `REPLAY` bar.

### Slide 14: Limitations, Honest Assessment & Live Demonstration
- **Title:** Engineering Constraints, Measurement Nuances & Live Demo
- **Key Message:** Transparent assessment: (1) `DEMO LOAD` shares the browser laptop asyncio loop and is explicitly labeled non-benchmark; (2) `metrics-server` (`~20s`) lags behind `1s` probes; (3) single Proxmox hypervisor host introduces shared CPU contention under 4-pod sweeps; (4) `viewer` mode masks internal IPs rather than proxying arbitrary K8s state.
- **Live Demo:** Execute `docs/DEMO_SCRIPT.md` (Controller dashboard + live `DEMO LOAD` HPA spike + safe pod deletion + rollout/failover, or instant `REPLAY` offline fallback).

---

## Q&A Preparation List (Likely Evaluator Questions & Evidence-Based Answers)

1. **Q: Why did you choose TensorFlow Serving in C++ instead of a standard FastAPI + `tf.keras` Python server?**  
   **A:** Python servers contend on the Global Interpreter Lock (GIL) and pay Python JSON/NumPy conversion costs per worker. C++ TF Serving provides multi-threaded Graph execution, concurrent request handling, and native `tf.io.decode_jpeg` inside the SavedModel (`30.48 ms` local median latency, up to `281.79 RPS` sustainable on 4 CPU pods).

2. **Q: Why does `serving_default` (base64 JPEG) outperform `serving_tensor` (raw floats) so dramatically?**  
   **A:** Measured directly in `results/tables/d4_payload_comparison.md`: raw JSON float serialization inflates payloads `27.98x` (`19.25 KB` to `538.70 KB`) and forces the server to parse `76,800` ASCII floats per image, reducing sustainable RPS by `29.1%` (`93.04` to `65.98 RPS`) and tripling 1-user p50 latency (`9.0 ms` to `27.0 ms`).

3. **Q: Why check `"state": "AVAILABLE"` in the readiness probe instead of a standard HTTP `200` `httpGet`?**  
   **A:** Recorded in `results/raw/d1_container_baseline.json`: TF Serving returns HTTP `200` on `/v1/models/classifier` immediately on boot while `"state": "LOADING"`. An `httpGet` probe would route live traffic before weights finish loading (~`1.69–2.1 s`), causing inference errors.

4. **Q: Why didn't 4 replicas achieve 4x the throughput of 1 replica (`372 RPS` vs `281.79 RPS`, `75.7%` efficiency)?**  
   **A:** Two empirical factors: (1) our cluster has 3 worker VMs (`3 vCPU` each), so deploying 4 replicas forces 2 pods onto one node sharing 3 vCPUs (and all VMs share 1 physical Ryzen 7 5700X CPU); (2) `kube-proxy` iptables adds dispatch overhead as endpoints grow.

5. **Q: Why didn't HPA scale all the way back down to 1 replica during the 360 s cooldown window in Phase D5?**  
   **A:** Verified in `results/raw/d5_hpa_rep_2/telemetry.csv` and `PROGRESS.md`: Locust clients use persistent HTTP keep-alive connections (`wait_time=constant(0)`). Kubernetes Service iptables operates at L4 (connection-level), pinning the 2 active client TCP connections to 2 pods and holding cluster CPU above scale-in thresholds until traffic stops completely. In real production, an L7 ingress (Envoy/NGINX) or gRPC load balancer solves L4 pinning.

6. **Q: How did you achieve `0` failures out of `192,078` requests during rolling updates and rollbacks?**  
   **A:** Three coordinated Kubernetes settings in `k8s/overlays/rollout/deployment.yaml`: `maxUnavailable: 0` (never terminate old pods before new ones are Ready), `minReadySeconds: 10`, and `lifecycle.preStop: sleep 10` (gives `kube-proxy` time to remove the terminating pod from iptables before SIGTERM closes existing keep-alive sockets), plus an idempotent client reconnect guard on `status_code == 0`.

7. **Q: What happened in the negative test (`v3` broken model), and how do you know zero requests hit it?**  
   **A:** In `results/raw/r3_broken_rep_1/metadata.json`, the broken `v3` surge pod (`658b955d99-bz8xd`) logged `0` requests served across a `90.7 s` quarantine window while the 3 healthy `v1` pods served `23,186` requests with `0` failures. Because the readiness probe failed, Kubernetes withheld it from Service Endpoints.

8. **Q: Why did `d5_static_4r` consume `4,335.8` replica-seconds instead of `3,600` (`4 x 900s`)?**  
   **A:** Full transparency: as verified in `results/raw/d5_static_4r/telemetry.csv`, the `classifier-hpa` object lacked the `app=classifier-serving` label and survived the initial teardown, scaling the deployment to `5` replicas (`4,335.8` replica-seconds) during that baseline run. We fixed `k8s-teardown.ps1`/`.sh` immediately after discovering it and report the exact measured raw telemetry without altering data.

9. **Q: Could an attacker reach the Kubernetes API, Proxmox UI, or TF Serving directly through your public URL?**  
   **A:** No. As verified in `docs/security_verification.md` (`24/24` checks passed), `cloudflared` establishes an outbound-only tunnel directly to the FastAPI gateway (`http://gateway:8000`). Direct paths like `/v1/models/classifier` and `/openapi.json` return `404`, and ports `6443`, `8006`, `22`, `5000`, `8501`, `30501` are unreachable from the public hostname.

10. **Q: What does "softmax confidence is not a calibrated probability" mean for users of the demo gateway?**  
    **A:** Softmax forces logits across 6 known classes to sum to `1.0`. Even on an out-of-distribution image (e.g. a cat or blank wall), softmax can assign high confidence (`>90%`) to the closest visual match. Temperature scaling or OOD detection would be required for calibrated decision thresholds.
