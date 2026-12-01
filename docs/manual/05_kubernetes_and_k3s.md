# Chapter 5: Kubernetes and K3s Explained Simply

**K3s** (`v1.31.2+k3s1`) is certified Kubernetes with unnecessary bloat stripped out so it fits comfortably inside our `2–4 GB` Proxmox VMs (with Traefik disabled so NodePort runs straight, and `metrics-server` enabled for CPU readings).

![Kubernetes Probes, HPA and Rolling Updates](assets/diagram_03_pod_hpa_rollout.svg)

## The Building Blocks (`k8s/base/` & `k8s/overlays/`)

1. **Deployment (`classifier-deployment`):** Declares *what* image (`classifier-serving:v1`), *how many* copies (`replicas`), and resource reservations:
   - **Base / Tier 2 (`k8s/overlays/tier2-static/`):** `250m` CPU request / `500m` limit (`tier2-static-1r/2r/4r` and `rollout` use `500m` CPU request / `1000m` limit), `384Mi` RAM request / `768Mi` limit.
   - **What "Request" vs "Limit" means:** *Request* (`250m` or `500m`) is the reserved minimum seat; Kubernetes HPA calculates `% CPU` against **Request** (so using `1000m` out of `500m` request shows `200% CPU`!). *Limit* is the hard ceiling so one container cannot starve its neighbors.
2. **ReplicaSet:** Automatically created by the Deployment. If you delete a Pod or a worker VM stops, the ReplicaSet immediately launches a replacement on another healthy worker.
3. **Service (`classifier-service`, `NodePort :30501`):** Gives every caller one permanent address (`http://10.13.130.137:30501` for HTTP REST, `:30500` for gRPC). Internally, `kube-proxy` `iptables` distributes requests across Ready Pods only.
4. **Kustomize Overlays (`k8s/overlays/`):** Instead of duplicating whole YAML files 7 times, Kustomize takes `k8s/base/` and applies tiny patches:
   - `tier1-constrained`: 1 replica (`250m/500m` CPU)
   - `tier2-static`, `tier2-static-1r`, `tier2-static-2r`, `tier2-static-4r`: static replica counts (`500m/1000m` CPU on isolated `1r/2r/4r`)
   - `tier3-hpa`: adds `HorizontalPodAutoscaler` (`classifier-hpa`, 1–5 pods, target `50%` CPU)
   - `rollout`: adds `maxSurge: 1`, `maxUnavailable: 0`, `minReadySeconds: 10`, `preStop: sleep 10`
   - `demo-failover`: 3 replicas spread across worker hostnames with fast `30s` node-loss eviction toleration (vs Kubernetes' `300s` default)

## Why the Readiness Probe Checks JSON (Not Just HTTP 200)

In Phase D1 (`results/raw/d1_container_baseline.json`), testing proved a subtle trap: right as TensorFlow Serving boots, `GET /v1/models/classifier` already returns **`HTTP 200`** while its JSON body still says `"state": "LOADING"` (`~1.7–2.1 s`). A naive HTTP-200 probe would route traffic early and cause errors!

Therefore, `k8s/base/deployment.yaml` runs a `curl ... | grep -q "\"state\": \"AVAILABLE\""` probe every **2 seconds**, guaranteeing traffic never touches a Pod until the neural network is fully loaded in RAM.

---

**বাংলা সংক্ষেপ (Chapter 5):**
K3s ক্লাস্টার `Deployment` ও `ReplicaSet`-এর মাধ্যমে সবসময় নির্ধারিত সংখ্যক Pod চালু রাখে এবং `Service (NodePort :30501)` ট্রাফিক বণ্টন করে। TF Serving লোড হওয়ার সময় HTTP 200 দিলেও মডেল তৈরি থাকে না, তাই Readiness Probe JSON-এ `"state": "AVAILABLE"` দেখে নিশ্চিত হয়ে তারপর ট্রাফিক পাঠায়।
