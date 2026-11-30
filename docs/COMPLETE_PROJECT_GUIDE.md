# Complete Beginner-to-Expert Project Handbook (`SICIP` Scalable ML Deployment)

> **Who is this guide for?** Anyone holding this repository (`e:\SICIP\deployment`) who wants to understand **every piece of the project from scratch** — even with zero background in Kubernetes, Proxmox, TensorFlow Serving, Load Testing, or the Frontend UIs. Every technical term stays in standard English, explained simply with everyday analogies, real diagrams, screenshots, charts, exact code locations, and step-by-step instructions on how to run and safely customize everything.

---

## Table of Contents
1. [The Big Picture: What Does This Project Do?](#1-the-big-picture-what-does-this-project-do)
2. [Complete A-to-Z Glossary (Terms, Stack & Metrics)](#2-complete-a-to-z-glossary-terms-stack--metrics)
3. [System Architecture & Hardware/VM Topology](#3-system-architecture--hardwarevm-topology)
4. [Both Frontends Explained Button-by-Button](#4-both-frontends-explained-button-by-button)
5. [Empirical Findings & Charts Tour (Phases D1–D9D)](#5-empirical-findings--charts-tour-phases-d1d9d)
6. [How the Codebase Fits Together (File Map)](#6-how-the-codebase-fits-together-file-map)
7. [How to Run Every Mode & Experiment](#7-how-to-run-every-mode--experiment)
8. [Safe Customization & Tweaking Cookbook](#8-safe-customization--tweaking-cookbook)

---

## 1. The Big Picture: What Does This Project Do?

Imagine you trained a deep-learning image classifier (`MobileNetV2`, `2.27M` parameters, **`92.50%`** test accuracy) that looks at a photo and classifies it into one of **6 natural scene categories**:
`buildings`, `forest`, `glacier`, `mountain`, `sea`, `street`.

Training a model in a Jupyter notebook is only the first 10% of the job. If you wrap it in a naive Python Flask script and 100 users upload photos simultaneously:
- Python's Global Interpreter Lock (GIL) creates traffic jams.
- If the server runs out of CPU, **tail latency** explodes from `15 ms` to seconds.
- If you push an upgraded model (`v2`) or a broken model (`v3`), active requests crash.
- If you expose it directly to the public internet, attackers could probe your cluster or crash it.

This capstone project solves all of those problems end-to-end across **9 engineering phases (D1–D9D)**:
- **Fast C++ Serving (`TensorFlow Serving 2.18.0`):** Moves image decoding & neural network execution out of Python into compiled multi-threaded C++ inside Docker.
- **Distributed Orchestration (`K3s Kubernetes` on `Proxmox VE`):** Runs the model across a 5-VM virtualized cluster that automatically clones more servers during traffic spikes (**HPA**), upgrades models with **zero dropped requests**, and quarantines broken versions before a single user sees them.
- **Secure Public Edge (`Demo Gateway + Cloudflare Quick Tunnel`):** Lets anyone on a smartphone test the model over HTTPS with zero open firewall ports (`24/24` security boundary probes passed).
- **Custom Offline-First Observability Cockpit (`Live Dashboard + Visual Load Tester + Replay`):** Lets an operator watch every node, pod, CPU bar, latency percentile, live synthetic `DEMO LOAD` spike, and recorded failover session in real time — or **completely offline** in `REPLAY` mode.

### Verified Headline Outcomes
| Metric / Achievement | Measured Value | Where Verified |
|---|---|---|
| Model Accuracy & Parity | `92.50%` accuracy; `100.0%` top-1 parity between signatures | `model_source/evaluation_metrics.json`, `results/raw/d1_equivalence.json` |
| Static Peak Throughput (`p95 <= 100 ms`) | **`281.79 RPS`** on 4 pods (`p95 = 97.0 ms`, `0.0%` err) | `results/tables/d4_summary.md` |
| Input Format Speedup | `serving_default` JPEG beats `serving_tensor` by **`+41%`** throughput (`93.04` vs `65.98 RPS`) and **`27.98x`** smaller wire size | `results/tables/d4_payload_comparison.md` |
| Dynamic Autoscaling (Phase D5) | **`627,267`** requests served with **`0` failures (`0.000%`)**; `11.0 s` SLO recovery | `results/tables/d5_summary.md` |
| Zero-Downtime Upgrades (Phase D6) | **`192,078`** requests during `v1->v2->v1` & broken `v3` tests, **`0` errors**, `0` hits on broken `v3` | `results/tables/d6_summary.md` |
| Security Boundary Verification | **`24/24`** edge gateway probes passed; **`0`** write routes / **`0`** leaked IPs in `viewer` dashboard | `docs/security_verification.md`, `results/dashboard/viewer_security.md` |

---

## 2. Complete A-to-Z Glossary (Terms, Stack & Metrics)

If you encounter an unfamiliar acronym anywhere in the project, look it up here.

### A. Machine Learning & Model Serving Terms
- **TensorFlow Serving (`TF Serving`):** An official high-performance C++ HTTP/gRPC server built specifically to run trained TensorFlow models in production without Python runtime overhead. We pin `tensorflow/serving:2.18.0`.
- **SavedModel:** TensorFlow's portable directory format (`artifacts/saved_model/`) containing model weights AND custom preprocessing math (`serving_default` and `serving_tensor`).
- **Signature (`serving_default` vs `serving_tensor`):** Think of a signature as a named "API door" into the model:
  - **`serving_default`:** Accepts a compact **base64-encoded JPEG string** (`19.25 KB` average). TensorFlow itself decodes and resizes the JPEG inside C++ ops.
  - **`serving_tensor`:** Expects the client to decode the image into a raw JSON array of `160 x 160 x 3 = 76,800` floating-point numbers (`538.70 KB`, **`27.98x` larger**!). Parsing 76,800 text floats slows throughput by `29.1%`.
- **Softmax Score vs. Calibrated Probability:** The model's final layer turns 6 raw logits into 6 numbers adding up to `1.0` (e.g., `0.997` for `forest`). Even though UI strips show `"99.7%"`, raw neural-network softmax scores are **uncalibrated** — an unfamiliar out-of-distribution photo (like a selfie) can still get a confident-looking `92%` guess. That is why **both frontends display an explicit uncalibrated softmax disclaimer**.
- **Cold Start (`2.7 s`):** Time from Kubernetes deciding to start a new TF Serving pod until it is allowed to serve live users (`0.0 s` scheduling + `0.5 s` container init + `2.1 s` loading SavedModel weights into RAM).

![Serving Signatures Comparison](assets/02_serving_signatures.svg)

### B. Virtualization, Containers & Kubernetes Terms
- **Hypervisor (`Proxmox VE`):** Software installed on a physical computer (our AMD Ryzen 7 5700X server) that slices one physical machine into **5 isolated Virtual Machines (VMs)** (`101–105`).
- **Container (`Docker` / `containerd`) vs. VM:** A VM emulates an entire separate computer with its own Linux kernel. A container packages just one app + its libraries (`tf-serving:v1`) and boots in `< 1 second` inside a VM.
- **Private Container Registry (`10.13.130.175:5000`):** A local warehouse on VM `105` storing our built Docker images (`classifier-serving:v1`, `v2`, `v3`) so worker nodes pull images over LAN in ~`3.5 s` instead of downloading from the internet.
- **Kubernetes (`K8s`) & `K3s`:** Kubernetes is the "air-traffic controller" for containers across multiple machines. **`K3s`** is an official lightweight CNCF distribution of Kubernetes (single binary, low RAM footprint, `v1.31.2+k3s1`) using standard Kubernetes APIs (`kubectl`, Deployments, HPAs, RBAC).
- **Control Plane (`k3s-server`) vs. Worker Nodes (`k3s-worker-1..3`):** `k3s-server` runs the brain (API Server `:6443`, Scheduler, Controller Manager, `metrics-server`). Worker nodes do the heavy lifting of running inference pods.
- **Pod:** The smallest deployable unit in Kubernetes — a lightweight wrapper around our `tf-serving` container, holding its own virtual IP (e.g., `10.42.3.30`) and resource boundaries.
- **Deployment & ReplicaSet:** Instead of starting individual pods manually, a **Deployment** declares *"Keep N healthy replicas of `tf-serving:v1` running."* Behind the scenes, it manages a **ReplicaSet** (one per model revision) that automatically creates replacements if a pod crashes or gets deleted.
- **Service & `NodePort` (`:30501`):** Pods get temporary IPs that change whenever pods restart. A Kubernetes **Service** provides one stable front door (`http://10.13.130.137:30501/v1/models/classifier:predict`) that load-balances requests across whichever pods are currently **`Ready`**.
- **`kube-proxy` & L4 Connection Pinning:** `kube-proxy` configures Linux `iptables` rules to distribute new **TCP connections (Layer 4)** randomly across Ready pods. *Crucial subtlety:* Because HTTP Keep-Alive reuses an open TCP socket across thousands of requests, long-lived keep-alive connections stick ("pin") to the first pod they picked! Unchecking **HTTP Keep-Alive Pool** in our Dashboard Load Tester demonstrates this immediately.
- **Millicores (`m`), `requests` vs. `limits`:**
  - `1000m` = `1.0` full CPU core; `500m` = half a CPU core (`0.5 vCPU`).
  - **`requests` (`500m CPU`, `384Mi RAM`):** Guaranteed minimum resources reserved by the scheduler when placing a pod on a node.
  - **`limits` (`1000m CPU`, `768Mi RAM`):** Hard ceiling. If a pod tries to use `> 1000m` CPU, Linux throttles it (raising latency). If it exceeds `768Mi` RAM, it gets killed (`OOMKilled`).
- **Readiness Probe vs. Liveness Probe vs. `preStop` Hook:**
  - **Liveness Probe:** Checks if TF Serving is alive; restarts the container if wedged.
  - **Readiness Probe:** **The critical ML guard!** TF Serving responds HTTP `200 OK` *while still `"state": "LOADING"` weights*. Our custom `exec` readiness probe parses JSON and succeeds ONLY when `"state": "AVAILABLE"`. That quarantined broken `v3` at `0/1 Ready` with `0` failed requests.
  - **`preStop: sleep 5/10`:** Delays pod shutdown briefly when Kubernetes terminates a pod so `kube-proxy` finishes removing it from iptables before sockets close (`0.000%` rolling update drops).
- **HPA (`HorizontalPodAutoscaler`):** Watches pod CPU every ~15s via `metrics-server` and automatically calculates:
  $$\text{Desired Replicas} = \left\lceil \text{Current Replicas} \times \frac{\text{Current CPU \%}}{\text{Target CPU \%}} \right\rceil$$
  Our `tier3-hpa` targets **`50%`** (`250m` of `500m` request) within `minReplicas: 1` to `maxReplicas: 5`.
- **Rolling Update (`maxSurge: 1`, `maxUnavailable: 0`) & Rollout Undo:** Starts 1 new `v2` pod and waits until `"AVAILABLE"` *before* draining 1 old `v1` pod. `rollout undo` reverts back to the previous ReplicaSet template.
- **Node Failover, `tolerationSeconds`, `drain` & `uncordon`:**
  - `kubectl drain <node>`: Safely cordons a node (blocks new pods) and gracefully evicts existing pods onto surviving nodes. `kubectl uncordon` re-enables scheduling.
  - **`tolerationSeconds: 30`** (`k8s/overlays/demo-failover/`): Normally Kubernetes waits **`300 s` (5 minutes)** after a node dies before evicting its pods. Lowering this to **`30 s`** makes live VM-failure demos complete in ~`70 s` total.
- **Kustomize (`k8s/base/` + `k8s/overlays/`):** Keeps one shared base YAML (`k8s/base/`) and small clean patches per experiment (`tier1-constrained`, `tier2-static`, `tier3-hpa`, `rollout`, `demo-failover`) without duplicating files.
- **RBAC (`ServiceAccount`, `Role`, `ClusterRole`):** Kubernetes permission system. Our dashboard uses **`dashboard-reader`** (strictly read-only, zero write verbs, zero Secrets access) by default, keeping write permissions in a separate opt-in Role **`dashboard-operator`** (`actions-role.yaml`).

![Kubernetes Pod Lifecycle & HPA Loop](assets/03_k8s_anatomy_and_hpa.svg)

### C. Performance, Latency & Load-Testing Metrics
- **Throughput (`RPS` — Requests Per Second):** How many completed image predictions the cluster processes each second.
- **Latency (`ms` — Milliseconds):** How long one request takes from sending bytes to receiving the JSON prediction.
- **Percentiles (`p50`, `p95`, `p99`) — Why Average Lies:**
  Suppose 100 requests finish. Sort them fastest to slowest:
  - **`p50` (Median):** The 50th request. Half of users are faster, half slower (`~10–14 ms` when healthy).
  - **`p95` (Tail SLO):** The 95th request (`95%` of users experience this or faster). Our project defines Service Level Objective saturation as **`p95 <= 100 ms`**.
  - **`p99` (Worst 1% Tail):** Captures queuing spikes, GC pauses, or pod cold starts before they hurt everyone.
- **Closed-Loop vs. Open-Loop Load Testing:**
  - **Closed-Loop (`N` virtual users):** `N` simulated users send a request, wait for the reply, optionally pause (`think_time_ms`), and repeat. If the server slows down, client RPS naturally drops (`Locust` uses this by default).
  - **Open-Loop (Target RPS):** Fires requests strictly on a clock schedule (`25 RPS`, `90 RPS`) regardless of whether the server slows down — exposing real **coordinated omission / queue buildup**!
- **Auto-Stop Safety Fuse & Generator Saturation:** Our Dashboard Load Tester tracks its own Python `asyncio` **event-loop lag (ms)** and CPU % so it warns (`SATURATED`) if the laptop client bottlenecks, enforces hard caps (`250 RPS` / `32 users` / `300 s`), and stops automatically if errors stay **`> 20%` for `10 s`**.

### D. Web, Observability & Edge Security Stack
- **FastAPI & `uvicorn`:** High-speed async Python web framework powering both the Public Demo Gateway (`demo/gateway/main.py`) and the Dashboard Backend (`dashboard/backend/app.py`).
- **SSE (`Server-Sent Events` via `/api/stream`):** Lightweight one-way HTTP stream where the server pushes a fresh cluster JSON snapshot every `1.0 s` over a single persistent connection.
- **SQLite WAL & Downsampling (`dashboard.db`):** Stores `1 s` probe / `5 s` TF Serving / `15 s` node & pod metrics locally for `24 hours`, automatically averaging samples older than `1 hour` into `60 s` buckets to keep disk tiny.
- **`uPlot` & `spanGaps: false` (Data Honesty Rule):** Fast canvas charting library vendored offline (`dashboard/frontend/vendor/`). Setting `spanGaps: false` prevents fake straight lines from hiding backend disconnects or outages — real missing intervals appear as empty gaps!
- **Cloudflare Quick Tunnel (`*.trycloudflare.com`):** Outbound encrypted connection initiated from `ops` VM `cloudflared` to Cloudflare's edge, allowing global HTTPS access without opening router/firewall ports.
- **Rate Limiting (`HTTP 429`), Constant-Time Auth & IP Masking:** `demo-gateway` limits IPs to `30 req/min`; Dashboard `viewer` mode limits IPs to `120 req/min`, disables `/docs` & `/openapi.json`, drops all write endpoints (`404/405`), and masks RFC1918 LAN IPs (`10.13.130.178` -> `10.13.xxx.xxx`).

---

## 3. System Architecture & Hardware/VM Topology

All cluster workloads run on one Proxmox VE hypervisor (`10.13.130.18`, AMD Ryzen 7 5700X, 32 GB RAM) partitioned into 5 Ubuntu 26.04 VMs (`balloon=0`, `swap=0`, CPU type `host` for AVX2 vectorization) plus the operator's Windows 11 laptop (`10.13.130.140`):

| Node / Host | VM ID | LAN IP | Resources | Role in Architecture |
|---|---|---|---|---|
| `k3s-worker-1` | VM 101 | `10.13.130.179` | 3 vCPU, 4 GB | Runs `tf-serving` inference pods |
| `k3s-worker-2` | VM 102 | `10.13.130.178` | 3 vCPU, 4 GB | Runs `tf-serving` inference pods |
| `k3s-worker-3` | VM 103 | `10.13.130.177` | 3 vCPU, 4 GB | Runs `tf-serving` inference pods |
| `k3s-server` | VM 104 | `10.13.130.137` | 2 vCPU, 3 GB | K3s control plane (`:6443`), scheduler, `metrics-server`, NodePort `:30501` |
| `ops` | VM 105 | `10.13.130.175` | 2 vCPU, 2 GB | Docker Registry (`:5000`), Public Demo Gateway (`:8000`), `cloudflared` |
| Laptop | Host | `10.13.130.140` | Intel Core i5 | Runs `Locust` benchmarks, `kubectl`, Dashboard (`controller` / `replay`) |

![Full System Map](assets/01_full_system_map.svg)

> **Why host hypervisor visibility matters:** Below is the actual Proxmox VE CPU graph captured during Phase D4 (`e3_tier2_tensor`), proving that multi-VM benchmarks cleanly reflect aggregate host CPU utilization without hidden swap/balloon distortion.

![Proxmox Host CPU Evidence](../results/raw/host_cpu/e3_tier2_tensor_cpu.png)

---

## 4. Both Frontends Explained Button-by-Button

There are **two completely separate web frontends** in this project so public internet visitors never touch internal Kubernetes telemetry or controls.

---

### Frontend A: Public Demo Gateway (`demo/gateway/main.py`)
Accessed via `https://<subdomain>.trycloudflare.com` (mobile or desktop). Built as a lightweight standalone FastAPI HTML/CSS/JS app (`docs_url=None`, `openapi_url=None`).

- **Drag-and-Drop / File Upload Zone (`> 5 MB` limit):** Accepts JPEG/PNG photos from a camera or computer. Behind the scenes, Pillow validates the image header and strips malicious payloads before base64-encoding it into `serving_default`. Uploading a renamed `.txt` file triggers an immediate `HTTP 400 Bad Request` alert; exceeding 5 MB returns `HTTP 413`.
- **Classify Image Button -> Prediction Card:** Calls `POST /predict`, displaying:
  - Top predicted scene (`buildings`, `forest`, `glacier`, `mountain`, `sea`, or `street`).
  - Confidence bars for all 6 classes + **Uncalibrated Softmax Disclaimer** explaining why a high percentage is not statistical certainty.
  - TF Serving latency (`~15 ms`) vs Gateway round-trip time.
- **Security Guarantee:** Exposes **zero** cluster IPs, node names, replica counts, or logs (`24/24` boundary checks passed in `docs/security_verification.md`).

---

### Frontend B: Live Cluster Monitor, Visual Load Tester & Replay Cockpit (`dashboard/frontend/`)
Built with **zero external CDNs, zero external fonts, and zero npm build steps** (vanilla HTML5 + CSS Grid + ES Modules + vendored `uPlot` v1.6.31). Runs in **3 strict security modes**:

| Mode (`DASHBOARD_MODE`) | Purpose | IP Masking (`10.13.xxx.xxx`) | Visual Load Tester | Safe Actions | Cluster Required |
|---|---|:---:|:---:|:---:|:---:|
| **`controller`** | Operator cockpit on laptop LAN | No (shows real IPs) | **Yes** (`DEMO LOAD`) | Only if `ENABLE_SAFE_ACTIONS=true` | Yes |
| **`viewer`** | Safe read-only observer UI | **Yes** (all node/pod/registry IPs masked) | **Hidden & `404`** | **Hidden & `404`** | Yes |
| **`replay`** | Classroom/offline backup playback | Preserved from recording | Hidden (shows saved frames) | **Hidden & `404`** | **No (100% offline)** |

![Annotated Dashboard UI Zones](assets/04_dashboard_ui_annotated.svg)

#### Zone-by-Zone Breakdown of Every Control & Visual Element

1. **Top Header & Data-Honesty Strip (`renderHeaderAndBanner`):**
   - **Status Dot + `MODE` Pill (`CONTROLLER` / `VIEWER` / `REPLAY`):** Immediately tells you which security context is active.
   - **`SSE: live / PAUSED / disconnected / REPLAY`:** Live stream health indicator.
   - **Collector Resolution Pills:** Shows *where* data comes from and how fresh it really is:
     - `k8s_watch: real-time stream` (instant pod/event updates)
     - `metrics_server: ~15s poll (obs 20s)` (CPU & RAM metrics)
     - `tf_serving_proxy: 5s poll` (model `"AVAILABLE"` status & per-pod request counters)
     - `synthetic_probe: 1s probe` (continuous 1 RPS health ping to NodePort `:30501`)
     - If any collector misses `> 2x` its cadence or fails twice, a red alert banner appears (**no faked freshness!**).
   - **Time Window (`5m`, `15m`, `1h`, `Session`), `Pause (Space)`, `Projector (P)`:** Switches historical SQLite queries, pauses live UI updates (`Space` key), or toggles high-contrast 2-column classroom layout (`P` key or `?presentation=1`, verified in [06_presentation_1280x720.png](../results/dashboard/screenshots/06_presentation_1280x720.png)).

2. **`REPLAY` & Session Recording Bar (`dashboard/frontend/js/replay.js` — Hidden in `viewer`):**
   - **Recorded Sessions Dropdown + `Load .jsonl`:** Picks any recording stored in `demo_recordings/` (`01_hpa_spike`, `02_rolling_update_rollback`, `03_pod_deletion_self_heal`, `04_failover_demo`) or imports any `.jsonl` file directly from disk.
   - **`▶ Play` / `⏸ Pause` / `Speed (0.5x–5x)` / Timeline Scrubber:** Scrubs backward/forward cleanly through real recorded frames without needing a Proxmox/K3s network connection ([10_replay_offline.png](../results/dashboard/screenshots/10_replay_offline.png)).
   - **Recorder Controls (`● Record`, `■ Stop Rec` — Controller only):** Captures live 1 Hz frames into `demo_recordings/<name>.jsonl`.

3. **Service & Node Availability Strips:**
   - Discrete 1-second green/red blocks over the selected time window for `Service NodePort Probe (1s)` and all 4 nodes. Proves visually whether users experienced **any** downtime (`100.0%` vs dipped blocks).

4. **Nodes Panel & Live Pod Map (`dashboard/frontend/js/components.js`):**
   - **Node Cards (Left):** Each node (`k3s-server`, `k3s-worker-1..3`) shows `Ready` status, IP (`10.13.xxx.xxx` in `viewer`), pod count, and **dual stacked bars** showing **Used** (metrics-server), **Requested** (scheduler reserved), and **Allocatable** (node total capacity). Clicking any node opens the `<dialog>` Resource Inspector modal with a historical mini-chart.
   - **Live Pod Map + 45s Ghost Trail (Top Right):** Groups pods under the physical node running them using color + accessible icon badges (`✓ Ready`, `▶ Running`, `⚙ Creating`, `⏳ Pending`, `⏹ Term`, `✖ Fail`). Whenever a pod is deleted or rescheduled to another node, its old spot displays a **dashed fading `◌ Ghost` tile for 45 seconds** so your eyes never miss a migration!

5. **Deployment, HPA & Rollout Progress Panel:**
   - Shows `Desired / Current / Ready / Updated` replicas, an HPA v2 gauge comparing live CPU % against the red `50%` target line (`Min: 1 / Max: 5`), and Old vs New ReplicaSet rollout progress during upgrades.

6. **6 Synchronized `uPlot` Charts & Linked Event Timeline (`dashboard/frontend/js/charts.js`):**
   - All 6 charts lock crosshairs together (`uPlot.sync("clusterSync")`) and **break cleanly with gaps (`spanGaps: false`)** during disconnections ([05_backend_disconnected.png](../results/dashboard/screenshots/05_backend_disconnected.png)).
   - **Filterable Event Timeline (`All`, `Scaling`, `Scheduling`, `Rollout`, `Warnings`):** Clicking any event row highlights its exact vertical timestamp across all charts!

7. **Safe Cluster Actions (`dashboard/frontend/js/actions.js` — Hidden & `404` unless `ENABLE_SAFE_ACTIONS=true`):**
   - Bounded controls (`Delete 1 Pod`, `Scale 1–5 Replicas` with an explicit warning if HPA will override manual scaling, `Rollout Restart`, `Rollout Undo`). Every click requires `<dialog>` confirmation + valid `Controller Token`, writes to `results/dashboard/actions_audit.jsonl`, and tags the timeline as **`dashboard action`**.

8. **Visual Load Tester — `DEMO LOAD` (`dashboard/frontend/js/loadgen.js` — Controller ONLY, Hidden & `404` in `viewer`):**
   - **Controller Token:** Password input checked in constant time against `DASHBOARD_CONTROLLER_TOKEN` in `dashboard/.env` (saved per browser tab in `sessionStorage`).
   - **Loop Mode:** Choose **`Open-Loop (Target RPS)`** (clock-paced RPS schedule) or **`Closed-Loop (N Virtual Users)`** (N concurrent workers + **`Think Time ms`** pause).
   - **Traffic Pattern + Interactive Preview Canvas:** `Constant`, `Ramp`, `Step` (`Steps`), `Spike` (`Spike Start` & `Spike Len`), `Sine` (`Period`), or **`Custom Waypoints`** (click directly inside the preview canvas to draw your own traffic shape!).
   - **TF Serving Signature & Dataset Subset:** Switch live between `serving_default` (JPEG) and `serving_tensor` (`160x160` float32), pick `Balanced` (all 6 classes), a single class, or **Upload Custom Image** (`<= 5 MB`) to see how TF Serving classifies your own photo live.
   - **`HTTP Keep-Alive Pool` Checkbox:** Checked = reuses pooled HTTP connections (shows realistic L4 keep-alive behavior); Unchecked = opens a fresh TCP socket per request (`Connection: close`) so `kube-proxy` balances every request across pods!
   - **Safety Guardrails:** Hard limits (`max 250 RPS / 32 users / 300s`), confirmation modal when peak `>= 80 RPS`, auto-stop fuse (`> 20%` errors for `10s`), `Emergency Stop` button, and **`Gen Lag / CPU %`** pill warning if the browser/laptop Python loop nears saturation.
   - **Live Visuals & Export:** 3 synchronized `DEMO LOAD` `uPlot` panels (Target vs Achieved RPS + In-Flight, Rolling `p50/p95/p99` + Ready Pods overlay, Errors by category), Latency Histogram, Recent Request Scatter, **Per-Pod TF Serving Request Share Delta**, Live Prediction Thumbnails, and **`JSON` / `CSV` / `PNG`** export buttons (`results/dashboard/runs/`).

| Controller UI Running Live HPA Spike (`08_loadgen_hpa_full.png`) | Viewer Mode — Controls Stripped & IPs Masked (`09_viewer_no_loadgen.png`) |
|---|---|
| ![Controller Full UI](../results/dashboard/screenshots/08_loadgen_hpa_full.png) | ![Viewer Mode UI](../results/dashboard/screenshots/09_viewer_no_loadgen.png) |

| Disconnect Honesty — Explicit `null` Gaps (`05_backend_disconnected.png`) | Offline Replay Mode (`10_replay_offline.png`) |
|---|---|
| ![Backend Disconnected Gaps](../results/dashboard/screenshots/05_backend_disconnected.png) | ![Offline Replay Mode](../results/dashboard/screenshots/10_replay_offline.png) |

---

## 5. Empirical Findings & Charts Tour (Phases D1–D9D)

Every scientific conclusion in this project comes from raw repeatable runs under `results/raw/` regenerated deterministically by `analysis/make_charts.py`:

### 1. Where Does Performance Saturate? (Phase D4)
- Raising per-pod CPU from Tier 1 (`250m/500m`) to Tier 2 (`500m/1000m`) more than doubles single-pod SLO throughput (`43.01` -> **`93.04 RPS`**).
- Scaling to `2` replicas hits `162.13 RPS` (**`87.1%`** scaling efficiency), and `4` replicas hits **`281.79 RPS`** (**`75.7%`** efficiency, `p95 = 97.0 ms`, `0.0%` errors). Why isn't `4` replicas `4 x 93 = 372 RPS`? Because 4 pods on 3 worker VMs forces 2 pods onto one node sharing 3 vCPUs (and all VMs share 1 physical CPU socket).

| Throughput & Latency Scaling | Horizontal Scaling Efficiency |
|---|---|
| ![D4 Throughput Latency Scaling](../results/charts/d4_throughput_latency_scaling.png) | ![D4 Scaling Efficiency](../results/charts/d4_scaling_efficiency.png) |

### 2. Why Serialization Format Matters (`serving_default` vs `serving_tensor`)
Sending pre-decoded JSON floats (`538.70 KB`) instead of compressed base64 JPEG (`19.25 KB`) slashes single-pod sustainable throughput from **`93.04 RPS` down to `65.98 RPS` (`-29.1%`)** and triples median latency (`9.0 ms` -> `27.0 ms`).

![D4 Payload Comparison](../results/charts/d4_payload_comparison.png)

### 3. Elastic HPA Reaction, Cold Start Breakdown & Zero-Downtime Upgrades (D5, D6 & D9C)
- **Phase D5 HPA:** Across `627,267` requests (`0.000%` errors), HPA decided to scale in `3.7 s`, each new pod reached `Ready` in `2.7 s` (`2.1 s` spent loading the SavedModel graph), and cluster `p95` returned below `100 ms` in `11.0 s`.
- **Phase D6 Rollout/Rollback:** `192,078` requests served across `v1 -> v2 -> v1` + broken `v3` injection with **literally `0` errors** (`0` requests ever touched the broken `v3` surge pod).
- **Phase D9C Visual LoadGen HPA Test (`20261130_073603_09b6b7`):** Cross-validated against Locust (`1.3%–2.9%` throughput parity across 25, 48, 88 RPS and `N=1, 4` closed-loop tests in `results/dashboard/loadgen_validation.md`), our `DEMO LOAD` `15 -> 90 -> 15 RPS` spike scaled pods `1 -> 4` at `199%` CPU and drove `p99` back down from `696 ms` to `109 ms` with `0` errors out of `6,373` requests.

| D5 HPA Elasticity | D6 Rolling Update | D9C Live `DEMO LOAD` HPA Export |
|---|---|---|
| ![D5 HPA Timeline](../results/charts/d5_hpa_elasticity_timeline.png) | ![D6 Rollout Timeline](../results/charts/d6_rolling_update_timeline.png) | ![D9C HPA Export](../results/dashboard/runs/20261130_073603_09b6b7/summary.png) |

---

## 6. How the Codebase Fits Together (File Map)

| Directory / File | Responsibility |
|---|---|
| `serving/` | `export_serving_model.py` (SavedModel dual signatures), `verify_serving.py`, `monitoring.config` (`/monitoring/prometheus`), `Dockerfile` (`v1/v2` + broken `v3`) |
| `k8s/base/` | Core Kubernetes Deployment (`readinessProbe` checking `"AVAILABLE"`, `livenessProbe`, `preStop`), `Service` (`NodePort :30501`) |
| `k8s/overlays/` | `tier1-constrained`, `tier2-static*`, `tier3-hpa`, `rollout`, `demo-failover` (`3` replicas, `30 s` tolerations) |
| `k8s/dashboard-rbac/` | `serviceaccount.yaml`, `readonly-role.yaml` (`dashboard-reader`), opt-in `actions-role.yaml` (`dashboard-operator`) |
| `loadtest/` | `locustfile.py` (60 cached Scene-6 payloads in `payloads/`), `shapes.py`, `run_benchmark.py`, `run_sweep.py`, `run_d5_hpa.py`, `run_d6_rollout.py` |
| `demo/` | `gateway/main.py` (FastAPI public image classifier + rate limiter), `verify_security.py` (24-check edge security audit), `test_gateway_local.py` |
| `analysis/` | `make_charts.py` (deterministic chart/table generator from `results/raw/`), `compile_final_report.py` |
| `dashboard/backend/` | `app.py` (mode isolation + SSE + viewer rate limiter), `config.py`, `auth.py`, `allocation.py`, `store.py` (SQLite WAL), `actions.py`, `replay.py`, `collectors/` (`k8s_watch`, `metrics_poller`, `tf_serving_poller`, `synthetic_probe`), `loadgen/` (`patterns`, `payloads`, `runner`, `exporter`), `tests/` (15 pytest tests + `verify_viewer_security.py`) |
| `dashboard/frontend/` | `index.html`, `css/dashboard.css`, `vendor/uPlot.*`, `js/` (`state`, `charts`, `components`, `loadgen`, `actions`, `replay`, `main`) |
| `demo_recordings/` | 4 offline `.jsonl` sessions (`01_hpa_spike`, `02_rolling_update_rollback`, `03_pod_deletion_self_heal`, `04_failover_demo`) |
| `results/` | Immutable `raw/`, generated `tables/` & `charts/`, and `dashboard/` audits (`rbac_audit`, `viewer_security`, `loadgen_validation`, `final_review`, `runs/`, `screenshots/`) |
| `docs/` | `DASHBOARD.md`, `DEMO_SCRIPT.md`, `PRESENTATION_OUTLINE.md`, `claims_check.md`, `security_verification.md`, and this handbook (`COMPLETE_PROJECT_GUIDE.*`) |

### Real-Time Data Flow Inside the Dashboard
1. Background asyncio tasks (`collectors/`) poll/watch Kubernetes & TF Serving -> normalize into `StateStore` (`store.py`) and persist to SQLite `dashboard.db`.
2. Every `1.0 s`, `/api/stream` (SSE) pushes `_compose_snapshot(...)` JSON (and optionally records it to `demo_recordings/`).
3. In the browser, `state.js` appends timestamps (injecting explicit `null` breaks if gaps exceed `10 s`), then calls `notify()`, updating `components.js`, `charts.js`, `loadgen.js`, `actions.js`, and `replay.js`.

---

## 7. How to Run Every Mode & Experiment

Run all PowerShell commands from `e:\SICIP\deployment`:

### A. Offline `REPLAY` Mode (Works Anywhere — Zero VMs/Cluster Needed)
```powershell
$env:DASHBOARD_MODE = "replay"
$env:ENABLE_COLLECTORS = "false"
$env:PYTHONPATH = "e:\SICIP\deployment"
.venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8082
```
Open **http://127.0.0.1:8082** and hit **`▶ Play`** in the purple **REPLAY** bar (`0.5x–5x` speed).

### B. Live `controller` Mode (Full Monitoring + `DEMO LOAD` + Recorder)
```powershell
$env:DASHBOARD_MODE = "controller"
$env:PYTHONPATH = "e:\SICIP\deployment"
.venv\Scripts\python.exe -m uvicorn dashboard.backend.app:app --host 127.0.0.1 --port 8080
```
Open **http://127.0.0.1:8080**. To run a `DEMO LOAD` test, copy your controller token cleanly:
```powershell
(Get-Content dashboard\.env | Select-String '^DASHBOARD_CONTROLLER_TOKEN=').Line.Split('=',2)[1].Trim() | Set-Clipboard
```

### C. Read-Only `viewer` Mode (`ops` VM or Docker Compose)
```powershell
cd dashboard
docker compose --profile viewer up -d --build
```
Serves masked read-only monitoring on port **`8081`** with zero control/load-test/action endpoints.

### D. Automated Tests & Security Verification Suite
```powershell
.venv\Scripts\python.exe -m pytest dashboard/backend/tests -v
.venv\Scripts\python.exe dashboard/backend/tests/verify_viewer_security.py
.venv\Scripts\python.exe demo/test_gateway_local.py
.venv\Scripts\python.exe analysis/make_charts.py
```

---

## 8. Safe Customization & Tweaking Cookbook

| What You Want to Tweak | Where to Edit | How / Safety Notes |
|---|---|---|
| **LoadGen Safety Caps** (`250 RPS`, `32 users`, `300 s`, `80 RPS` confirm, `>20%` stop) | `dashboard/.env` (`LOADGEN_MAX_RPS`, `LOADGEN_CONFIRM_RPS`, etc.) or defaults in [config.py](file:///e:/SICIP/deployment/dashboard/backend/config.py) | Restart `uvicorn`. Keep below D4 `281.79 RPS` cluster max on 4 pods. |
| **Enable / Disable Safe Actions** | `ENABLE_SAFE_ACTIONS=true` + `K8S_ACTIONS_TOKEN` env vars (never commit!) | Generate short token: `kubectl create token dashboard-operator -n default --duration=2h`. |
| **Pod CPU/RAM Limits or Replicas** | [k8s/overlays/tier2-static/deployment.yaml](file:///e:/SICIP/deployment/k8s/overlays/tier2-static/deployment.yaml) | Apply with `kubectl apply -k k8s/overlays/tier2-static`. |
| **HPA Target % or Max Pods** | [k8s/overlays/tier3-hpa/hpa.yaml](file:///e:/SICIP/deployment/k8s/overlays/tier3-hpa/hpa.yaml) | Adjust `averageUtilization` (`50`) or `maxReplicas` (`5`) -> `kubectl apply -k k8s/overlays/tier3-hpa`. |
| **Failover Eviction Speed (`tolerationSeconds`)** | [k8s/overlays/demo-failover/deployment.yaml](file:///e:/SICIP/deployment/k8s/overlays/demo-failover/deployment.yaml) | Change `30` (`30 s`) -> apply with `kubectl apply -k k8s/overlays/demo-failover`. |
| **Ghost Pod Trail Duration (`45 s`)** | `GHOST_TTL_MS` at top of [state.js](file:///e:/SICIP/deployment/dashboard/frontend/js/state.js) | Hard-refresh browser (`Ctrl+F5`); no Python restart needed. |
| **Viewer Rate Limit (`120 RPM`)** | `VIEWER_RATE_LIMIT_RPM` in `dashboard/.env` or `docker-compose.yml` | Restart `viewer` backend/container. |
| **Demo Gateway Max File Size / Rate Limit** | `MAX_FILE_SIZE_BYTES` / `RATE_LIMIT_MAX_REQUESTS` in [demo/gateway/main.py](file:///e:/SICIP/deployment/demo/gateway/main.py) | Rebuild container (`docker compose up -d --build`) on `ops` VM. |

> **Golden Rule — What NEVER to Break:**
> 1. Never edit files inside `results/raw/` (historical scientific benchmark ground truth).
> 2. Never remove `spanGaps: false` in `charts.js` or `"DEMO LOAD"` / `"REPLAY"` / uncalibrated softmax disclaimers in UI modules.
> 3. Never commit `dashboard/.env`, `dashboard/.k3s-ca.pem`, or expose `controller` mode publicly.
