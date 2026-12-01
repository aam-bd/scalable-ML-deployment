# Chapter 3: Our Physical Server and 5 Virtual Machines

Even if you only see one black box in a lab rack, Kubernetes needs multiple nodes to prove scheduling, scaling, and node failover. **Proxmox VE 8.x** (`10.13.130.18:8006`) splits our single workstation server cleanly into **5 independent Linux VMs**.

![Hardware and Virtual Machine Map](assets/diagram_02_proxmox_cluster_map.svg)

## Exact Machine Inventory (From `00_DEPLOYMENT_SPEC.md` & `PROGRESS.md`)

| Machine | IP Address | vCPU | RAM | Role | Inside K3s? |
| :--- | :--- | :---: | :---: | :--- | :---: |
| **Proxmox Host** | `10.13.130.18` | 16 threads (Ryzen 7 5700X) | 32 GB | Physical hypervisor host | No |
| **VM 101 (`k3s-worker-1`)** | `10.13.130.179` | 3 vCPU | 4 GB | Runs AI Pods | Yes (Worker) |
| **VM 102 (`k3s-worker-2`)** | `10.13.130.178` | 3 vCPU | 4 GB | Runs AI Pods | Yes (Worker) |
| **VM 103 (`k3s-worker-3`)** | `10.13.130.177` | 3 vCPU | 4 GB | Runs AI Pods | Yes (Worker) |
| **VM 104 (`k3s-server`)** | `10.13.130.137` | 2 vCPU | 3 GB | K3s Control Plane (`:6443`, `:30501`) | Yes (Server) |
| **VM 105 (`ops`)** | `10.13.130.175` | 2 vCPU | 2 GB | Private Registry (`:5000`), Demo Gateway (`:8000`), `cloudflared` | **No** (Support) |
| **Operator Laptop** | `10.13.130.140` | Intel Core i5 | — | `kubectl`, Locust load tests, Dashboards (`:8080`, `:8090`, `:8091`) | External Client |

Notice the arithmetic: `3 + 3 + 3 + 2 + 2 = 13 vCPUs` and `4 + 4 + 4 + 3 + 2 = 17 GB RAM` allocated across VMs, leaving **3 host threads and 15 GB RAM free** so Proxmox never starves a VM during benchmarks.

## Four Golden Infrastructure Rules (Why Benchmarks Stay Repeatable)

1. **Host CPU pass-through (`cpu: host`):** Exposes real AVX CPU vector instructions inside VMs (`grep -c avx /proc/cpuinfo` matches vCPU count). Standard TensorFlow Serving crashes or runs slowly without AVX.
2. **Swap disabled (`swap: 0`):** If Linux swaps AI model weights onto disk, tail latency (`p99`) spikes randomly to seconds instead of milliseconds. Kubernetes also expects swap off.
3. **Memory ballooning disabled (`balloon: 0`):** Each VM keeps its full RAM guarantee (`4 GB` / `3 GB` / `2 GB`) without Proxmox clawing memory back under load.
4. **Separate `ops` VM (VM 105):** Keeping the private Docker registry, public web gateway, and Cloudflare tunnel on a separate VM prevents public visitors or image downloads from stealing CPU from AI Pods during benchmarks.

## Can I SSH Into a VM Just to Check RAM or CPU Safely?

Yes! Logging into any VM and running read-only commands (`free -h`, `top`, `cat /proc/meminfo`, `cat /proc/cpuinfo`, `lscpu`) has virtually zero impact on the running project—as long as you do not edit files, restart services, or reboot VMs.

---

**বাংলা সংক্ষেপ (Chapter 3):**
একটি মাত্র ফিজিক্যাল সার্ভার (Ryzen 7 5700X, 32 GB RAM) Proxmox দিয়ে ৫টি আলাদা ভার্চুয়াল মেশিনে ভাগ করা হয়েছে: ৩টি Worker, ১টি Control Plane (`k3s-server`), এবং ১টি সাপোর্ট সার্ভার (`ops`)। নির্ভুল বেঞ্চমার্কের জন্য সব VM-এ Swap ও Ballooning বন্ধ রাখা হয়েছে।
