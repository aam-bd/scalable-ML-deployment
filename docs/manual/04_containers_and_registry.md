# Chapter 4: Containers, Images, and Our Private Registry

## Why Put the Model Inside a Docker Container?

Think of a Docker container as a self-contained appliance: whoever pulls `10.13.130.175:5000/classifier-serving:v1` gets the exact same Ubuntu libraries, Google TensorFlow Serving `2.18.0` binary, `curl`, monitoring config, and MobileNetV2 weights—no "works on my laptop" surprises.

## Inside `serving/Dockerfile`

1. **Base image:** `tensorflow/serving:2.18.0` (`sha256:fd77f084...` pinned digest).
2. **Added utility:** Installs `curl` so Kubernetes readiness checks can inspect TF Serving JSON locally inside the container.
3. **Model & configs copied in:**
   - `models/classifier/1/` -> `/models/classifier/1/`
   - `serving/monitoring.config` -> enables Prometheus metrics at `/monitoring/prometheus`
   - `serving/batching.config` -> bundled, with `--enable_batching=false` by default for low single-image latency
4. **Ports exposed:** `8501` (HTTP REST) and `8500` (binary gRPC).

## Measured Local Container Baseline (Phase D1)

From `results/raw/d1_container_baseline.json`:
- **Built image size:** `181.68 MB` (`190,508,790` bytes)
- **Model load time at boot:** `1.69 s` until `"state": "AVAILABLE"`
- **Memory growth:** Idle = `132.7 MiB` -> After 50 requests = `274.6 MiB` -> After 500 requests = `365.3 MiB` (which is why Pod memory request was set safely to `384Mi` and limit to `768Mi`).
- **Single-thread baseline latency (`serving_default`):** Median `30.48 ms`, `p95` `45.41 ms`.

## Image Versions Tested (`v1`, `v2`, `v3`)

| Image Tag | What Is Inside | Purpose in Experiments |
| :--- | :--- | :--- |
| **`classifier-serving:v1`** | Production SavedModel | Main model running across all benchmarks and demos |
| **`classifier-serving:v2`** | Re-exported clean v2 model weights | Tests zero-downtime rolling update (`v1 -> v2`) & rollback (`v2 -> v1`) in Phase D6 |
| **`classifier-serving:v3`** | Intentionally broken protobuf file | Negative test proving Kubernetes stops broken code from reaching users |

## Private Registry on VM 105 (`10.13.130.175:5000`)

Instead of pushing private model images to the public internet (Docker Hub) and making K3s download them slowly over campus/home Wi-Fi, VM 105 (`ops`) runs `registry:2` on port `5000` (`infra/ops/docker-compose.yml`). All 4 K3s nodes have `/etc/rancher/k3s/registries.yaml` configured so `10.13.130.175:5000` works over the fast local 1 Gbps LAN.

---

**বাংলা সংক্ষেপ (Chapter 4):**
`serving/Dockerfile` দিয়ে আমাদের AI মডেল ও TF Serving-কে `181.68 MB`-এর একটি Docker ইমেজে প্যাক করা হয়েছে। এটি ইন্টারনেট থেকে বারবার ডাউনলোড না করে লোকাল প্রাইভেট রেজিস্ট্রি (`10.13.130.175:5000`)-এ রাখা হয়েছে যাতে K3s কয়েক সেকেন্ডেই নতুন Pod চালু করতে পারে।
