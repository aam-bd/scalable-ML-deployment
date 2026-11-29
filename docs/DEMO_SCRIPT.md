# Live Demonstration Script: Scalable TensorFlow Serving on K3s Kubernetes

**Presentation Target Duration:** 5 to 7 minutes  
**Target Audience:** Technical evaluation committee, course faculty, and peers.  
**System Under Test:** Distributed Intel Image Classification service (MobileNetV2, 6 classes) deployed on a 5-node Proxmox VE K3s Kubernetes cluster, exposed securely via FastAPI Demo Gateway and Cloudflare Quick Tunnel.

---

## 1. Presenter Pre-Flight Checklist

Before stepping to the podium, verify all operational components:

- [ ] **Cluster Running Model v1:**
  ```bash
  kubectl get deployment classifier-deployment -o wide
  curl.exe -s http://10.13.130.137:30501/v1/models/classifier
  ```
  *(Status must report `"state": "AVAILABLE"`, version `"1"`).*
- [ ] **Ops Compose Stack Active on VM 105:**
  ```bash
  ssh student@10.13.130.175 "sudo docker ps"
  ```
  *(Containers `demo-gateway`, `cloudflared-tunnel`, and `local-registry` must be `Up`).*
- [ ] **Capture Active Cloudflare Tunnel URL:**
  ```bash
  ssh student@10.13.130.175 "sudo docker logs --tail 25 cloudflared-tunnel | grep trycloudflare.com"
  ```
  *(Verify URL format: `https://<subdomain>.trycloudflare.com`).*
- [ ] **Terminal Windows Positioned on Screen:**
  - **Terminal 1 (Left):** `kubectl get pods -l app=classifier-serving -w -o wide`
  - **Terminal 2 (Right Top):** `kubectl get hpa classifier-hpa -w`
  - **Browser Window (Right Bottom):** Demo Gateway Web UI loaded.
- [ ] **Mobile Device Ready:**
  - Smartphone disconnected from campus Wi-Fi, connected to cellular data (LTE/5G) with Demo Gateway URL bookmarked or QR code generated.
- [ ] **Offline Fallback Assets Ready:**
  - Local directory containing pre-generated charts (`results/charts/`) and pre-computed benchmark tables (`results/tables/`).

---

## 2. Timed Live Demonstration Sequence

### [0:00 - 1:00] Part 1: Architecture & Topology Overview (1 Minute)
- **Visual:** Project topology diagram from report or slide deck.
- **Talking Points:**
  - *"Today we are presenting an end-to-end production-grade deployment of an Intel Image Classification MobileNetV2 model."*
  - *"Rather than deploying on a single monolithic server, our system runs on a 5-node virtualized cluster on Proxmox VE: 1 control plane node (`k3s-server`), 3 dedicated worker nodes (`k3s-worker-1..3`), and 1 operations node (`ops`)."*
  - *"We engineered dual serving signatures in the SavedModel: `serving_default` accepting base64-encoded JPEGs, and `serving_tensor` accepting raw float32 tensors. In Phase D4, our empirical benchmarks proved that base64 JPEG is 28x smaller on the wire and delivers 29% higher throughput by shifting JPEG decoding into C++ TensorFlow ops on the server."*
  - *"The service is exposed publicly via an outbound Cloudflare Quick Tunnel, ensuring zero open inbound ports on our network."*

---

### [1:00 - 3:00] Part 2: Interactive Public Web Demo (2 Minutes)
- **Visual:** Switch projector to Demo Gateway Web UI (`https://<active-subdomain>.trycloudflare.com`).
- **Live Action:**
  1. **Laptop Upload:**
     - Drag and drop `loadtest/payloads/forest_20448.jpg` onto the drop zone.
     - Click **Classify Image**.
     - Point out the instant classification:
       - **Class:** `FOREST`
       - **Confidence:** `99.9%`
       - **Latency Breakdown:** TF Serving inference took **~15 ms**, total round-trip gateway latency **~18 ms**.
  2. **Softmax Calibration Note:**
     - Highlight the warning banner on the UI:
       > *"Notice our disclaimer: this 99.9% is an uncalibrated softmax score, not a true Bayesian posterior probability. While the model is highly confident, softmax outputs can be overconfident on out-of-distribution inputs."*
  3. **Live Audience / Smartphone Test:**
     - Provide the public URL or display a QR code on screen.
     - Demonstrate from a smartphone connected via cellular LTE/5G.
     - Snap a photo or upload an image of a street, building, or forest.
     - Observe live response rendered on the phone within milliseconds.
  4. **Security Boundary Demonstration:**
     - Attempt to upload an invalid file (e.g., a `.txt` or `.exe` file renamed to `.jpg`).
     - Show the instant rejection: `HTTP 400 Bad Request` with an alert: *"Invalid or corrupted image file"*.
     - Mention:
       > *"Our automated security verification suite probed 24 distinct attack vectors: internal Kubernetes APIs, SSH ports, Proxmox management interfaces, and metrics endpoints are 100% blocked through the tunnel. Furthermore, oversized payloads (>5MB) and rapid bursts are throttled by our in-memory rate limiter."*

---

### [3:00 - 5:00] Part 3: Live Autoscaling (HPA) Demonstration (2 Minutes)
- **Visual:** Split screen showing Terminal 1 (`kubectl get pods -w`) and Terminal 2 (`kubectl get hpa -w`).
- **Live Action:**
  1. Point out current steady-state baseline: 1 pod running on `k3s-worker-1` at ~1% CPU utilization.
  2. In a third terminal, initiate a short synthetic load burst on the LAN:
     ```bash
     python loadtest/run_benchmark.py --host http://10.13.130.137:30501 --users 16 --spawn-rate 8 --run-time 45s --overlay tier3-hpa
     ```
  3. **Narrate Events as They Unfold:**
     - **T+0s:** 16 concurrent users begin generating inference requests (~160 RPS).
     - **T+4s:** Target CPU utilization jumps from 1% to >180% (exceeding the 50% target threshold). HPA calculates:
       $$\lceil 1 \times (180\% / 50\%) \rceil = 4 \text{ replicas}$$
     - **T+5s to T+8s:** Watch Kubernetes schedule 3 new pods across `k3s-worker-2` and `k3s-worker-3`.
       - *PodScheduled:* `< 0.1 s`
       - *Container Init:* `0.5 s`
       - *TF Serving Model Graph Load & Readiness Probe:* `2.1 s`
       - *Total Time to Ready:* **`2.7 s`**
     - **T+11s:** All pods transition to `1/1 Running`. Kube-proxy distributes load evenly across all 3 physical worker nodes, and 95th percentile latency recovers to `< 100 ms` SLO.
  4. Conclude HPA demo:
     > *"In Phase D5, we evaluated 627,267 requests across multiple repeats. The cluster maintained a 0.000% error rate with zero oscillation during dynamic load transitions."*

---

### [5:00 - 6:00] Part 4: Zero-Downtime Guarantee & Rolling Updates (1 Minute)
- **Visual:** Project summary table from `results/tables/d6_summary.md`.
- **Talking Points:**
  - *"A critical requirement in ML production deployment is continuous availability during model upgrades."*
  - *"In Phase D6, we tested rolling updates from Model v1 to v2 and instantaneous rollbacks under continuous 110 RPS load (~50% cluster capacity)."*
  - *"By configuring `maxSurge: 1`, `maxUnavailable: 0`, `minReadySeconds: 10`, and a `preStop: sleep 10` drain hook, our cluster served 192,078 requests across 9 benchmark runs with EXACTLY 0 failures (0.000% error rate)."*
  - *"When we injected a deliberately broken model (corrupted protobuf weights), Kubernetes readiness probes quarantined the failing pod at `0/1 Ready`. The 3 healthy v1 pods continued serving 100% of the live workload with zero disruption, proving complete fault isolation."*

---

## 3. Network Boundaries & Remote Access Note

> [!NOTE]
> **Classroom LAN vs WAN Connectivity:**
> - If the presentation takes place on a network separated from the Proxmox lab (e.g. campus Wi-Fi vs home lab router), direct LAN IP addresses (`10.13.130.x`) will not be routable.
> - **The Public Cloudflare Tunnel URL works globally from any internet connection** and does not require local network access.
> - If terminal access to `kubectl` is required from an external network, a private zero-trust overlay network (such as **Tailscale** or **WireGuard**) provides direct secure mesh connectivity between the presentation laptop and the K3s control plane without exposing public ports.

---

## 4. Fallback Contingency Plan (Offline Defense)

If the presentation room experiences Wi-Fi loss, institutional firewall blocks, or Cloudflare edge outages:

1. **Step 1: Switch to Pre-Generated High-Resolution Charts:**
   - Display `results/charts/d4_saturation_curves.png` showing the 94-run static scaling saturation knee.
   - Display `results/charts/d5_hpa_elasticity.png` illustrating the 15-minute dynamic load curve, replica expansion, and latency recovery.
   - Display `results/charts/d6_rolling_update.png` demonstrating flat transition latency during container replacement.
2. **Step 2: Reference Verified Summary Tables:**
   - Open `results/tables/d4_summary.md` (horizontal scaling efficiency: 87.1% at 2 pods, 75.7% at 4 pods).
   - Open `results/tables/d5_summary.md` (627k requests, 0 failures, 2.7s pod ready delay).
   - Open `results/tables/d6_summary.md` (192k requests, 0 failures, 100% zero downtime).
3. **Step 3: Point to Audit Evidence:**
   - Show `docs/security_verification.md` confirming 24/24 automated security tests passed.
