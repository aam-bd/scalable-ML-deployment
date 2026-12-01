# Chapter 11: Simple Live Dashboard & Visitor Classifier (`dashboard_lite/`, Ports `8090` & `8091`)

`dashboard_lite/` was built for one clear purpose: **anyone can look at a single 1920x1080 screen—with zero scrolling—and understand the entire live cluster in 2 minutes during a viva.**

![Simple Live Dashboard Screenshot](assets/d10_lite_dashboard.png)

## Why Two Ports Run Together (`app.py`)

When you start `.venv\Scripts\python.exe dashboard_lite\app.py`, one Python process starts two separate small web servers:
1. **`http://127.0.0.1:8090` (Dashboard — Loopback Only):** Hardcoded to `127.0.0.1` so only the presenter's laptop can open it and click `Demo Load` buttons (no token popups needed during viva).
2. **`http://127.0.0.1:8091` (Visitor Image Classifier Page):** Controlled by `TRY_BIND` (`127.0.0.1` by default, or `0.0.0.0` if you want classmates/evaluators on your Wi-Fi to upload test images).

## Explaining Every Box on Screen (`8090`) in a 2-Minute Viva

1. **Top Health Banner:**
   - **Green (`HEALTHY`):** Every node is Ready, at least 1 Pod is Ready, and the 2-second probe gets HTTP 200 answers.
   - **Yellow (`WARNING`):** Connecting, or a node/pod is down while service still answers.
   - **Red (`ISSUE`):** Kubernetes API down, service stopped answering, or `0` Pods Ready.
2. **Five Big Numbers Row:**
   - **Nodes Up:** e.g. `4/4` machines healthy.
   - **Pods Ready:** Active AI containers (if HPA adds pods during load, you see `1/1 -> 4/4` or `5/5`).
   - **Requests/Sec:** Live cluster speed computed from TF Serving Prometheus counters (polled every `4 s`).
   - **Response Time:** Real `2 s` round-trip probe time to `classifier-service` NodePort `:30501`.
   - **Errors (1 min):** Count of failed requests in the last 60 seconds.
3. **Nodes & Pods Strip:** Shows all 4 K3s nodes side by side. Pods appear strictly under the node actually running them, showing `short name`, `hits` (exact Prometheus `OK` count), `CPU %`, and a pulsing **`Serving`** dot whenever real traffic/visitor uploads hit that pod in the last few seconds.
4. **4 Simple Live Graphs (Last 10 Minutes, `2s` updates):**
   - *Requests/sec per pod* (proves load splits cleanly across replicas when scaled)
   - *Response time (ms)* (rises under heavy congestion, drops after HPA scales)
   - *CPU % per pod* (`~15–20 s` Kubernetes `metrics-server` refresh cadence — normal K8s behavior, clearly noted!)
   - *Ready pods & autoscaler* (live Ready count vs HPA target)
5. **Simple `DEMO LOAD` Bar (Built-in Viva Traffic):**
   - **Light (`3` users, `60s`):** Comfortable steady visitor trickle.
   - **Medium (`10` users, `60s`):** Busy traffic testing queue latency & single-pod capacity.
   - **Heavy (`24` users, `60s`, hard cap `32`):** Heavy burst (~`86+ RPS`) pushing 1 Pod past HPA's CPU threshold if HPA (`tier3-hpa`) is deployed on the cluster.
   - **Auto-Stop Safety:** Stops automatically if `> 20%` requests fail for `10 s`. Always shows a `DEMO LOAD, not a benchmark` badge.
6. **System Log vs User Activity Log (Side by Side):**
   - **System Log (Left):** Translates Kubernetes state changes into plain sentences (`"Pod 2pl54 started on k3s-worker-3"`, `"Node k3s-worker-2 went down"`, `"Autoscaler changed pods..."`) and hides noisy Docker image pull chatter. Note: Kubernetes container `pods/log` streaming is intentionally omitted because our read-only `dashboard-reader` token gets `HTTP 403` on `pods/log` (`rbac_audit.txt`).
   - **User Activity Log (Right):** Logs every visitor action on `8091` using a 4-character salted hash (e.g. `Visitor EF37 uploaded a JPEG (13 KB)` -> `got: forest, 99.9% confident, 173 ms`), **never** saving IPs or original filenames, also written to rotating `dashboard_lite/data/user_activity.jsonl`.

## Visitor Image Classifier Page (`8091`)

![Visitor Image Classifier Page Screenshot](assets/d10_classifier_page.png)

Shows an explicit notice (*"This demo logs your usage (anonymous ID, result, time). Images are not saved."*), validates JPEG/PNG (`<= 5 MB`), enforces rate limits (`30 req/min`), and sends images straight to TF Serving without storing them.

---

**বাংলা সংক্ষেপ (Chapter 11):**
ভাইভা বা ২ মিনিটের ডেমোর জন্য তৈরি `dashboard_lite` (`পোর্ট 8090 ও 8091`) এক স্ক্রিনেই লাল/হলুদ/সবুজ হেলথ, কোন নোডে কোন Pod চলছে ও সার্ভ করছে, ৪টি সহজ গ্রাফ, `Light/Medium/Heavy` ডেমো লোড এবং সহজ বাংলা-বোঝা-যায়-এমন ইংরেজি লগ দেখায়। ভিজিটরের আসল IP বা ছবির নাম সংরক্ষণ করা হয় না।
