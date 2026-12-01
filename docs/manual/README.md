# Complete Project Manual: Scalable Image Classifier on Proxmox K3s

Welcome! This handbook assumes **zero prior knowledge** of Kubernetes, Docker, Proxmox, load testing, or our dashboards. Every chapter defines technical words before using them, sticks strictly to real measured project files, and includes a concise Bangla summary (**বাংলা সংক্ষেপ**) at the end.

- **Interactive Offline Single-File Web Edition (Mobile & Desktop Friendly):** [manual.html](manual.html)
- **Print-Ready Standalone PDF Edition:** [manual.pdf](manual.pdf)

## Chapters (`00` to `15`)

| Chapter | File | What You Will Learn |
| :---: | :--- | :--- |
| **0** | [00_glossary.md](00_glossary.md) | Plain-English + Bangla glossary (`Pod`, `HPA`, `p50/p95/p99`, `SLO`, `TF Serving`, `RBAC`, `SSE`) |
| **1** | [01_big_picture.md](01_big_picture.md) | End-to-end journey of one uploaded photo & why two dashboards exist |
| **2** | [02_ai_model.md](02_ai_model.md) | MobileNetV2 (6 classes, `92.50%` test accuracy), SavedModel & Base64 vs Raw Tensor |
| **3** | [03_servers_and_vms.md](03_servers_and_vms.md) | 1 Proxmox server (`Ryzen 7 5700X`, `32 GB`) -> 5 VMs (`101..105`) + swap/balloon rules |
| **4** | [04_containers_and_registry.md](04_containers_and_registry.md) | Docker `serving/Dockerfile` (`181.68 MB`), `v1/v2/v3` images, LAN Private Registry |
| **5** | [05_kubernetes_and_k3s.md](05_kubernetes_and_k3s.md) | K3s Nodes, Pods, Deployment, NodePort `:30501`, Readiness JSON trap |
| **6** | [06_how_load_and_scaling_work.md](06_how_load_and_scaling_work.md) | Throughput (`RPS`), percentiles, `93.04 -> 281.79 RPS` static scaling & D4 charts |
| **7** | [07_hpa_autoscaling.md](07_hpa_autoscaling.md) | HPA autoscaling (`3.7 s` decision, `2.7 s` pod startup, `11.0 s` SLO recovery, `6.3%` savings) |
| **8** | [08_zero_downtime_updates.md](08_zero_downtime_updates.md) | Rolling updates, rollback, broken `v3` quarantine (`192,078` reqs, `0` failures) |
| **9** | [09_public_demo_gateway.md](09_public_demo_gateway.md) | FastAPI Demo Gateway + Cloudflare Quick Tunnel + `24/24` security boundary checks |
| **10** | [10_full_dashboard.md](10_full_dashboard.md) | Full Engineering Dashboard (`8080`, `controller` / `viewer` / `replay`, visual load tester) |
| **11** | [11_simple_live_dashboard.md](11_simple_live_dashboard.md) | Simple Live Dashboard (`8090`) + Visitor Classifier (`8091`) — 2-minute viva guide |
| **12** | [12_tweaking_and_customizing.md](12_tweaking_and_customizing.md) | Safely changing presets, colors, `TRY_BIND`, replicas, HPA targets, and model classes |
| **13** | [13_running_everything.md](13_running_everything.md) | Exact copy-paste PowerShell & Linux commands to start dashboards, checks, and tests |
| **14** | [14_reading_files_and_folders.md](14_reading_files_and_folders.md) | Guided map of every folder inside `e:\SICIP\deployment` |
| **15** | [15_troubleshooting.md](15_troubleshooting.md) | Common issues (Cloudflare tunnel reboot, expired token, `metrics-server` cadence, offline fallback) |

---

**বাংলা সংক্ষেপ:**
এই ম্যানুয়ালটি একদম শূন্য থেকে প্রজেক্টের সবকিছু (AI মডেল, Proxmox VM, K3s কুবারনেটিস, অটোস্কেলিং, জিরো-ডাউনটাইম আপডেট, সিকিউরিটি গেটওয়ে এবং দুইটি লাইভ ড্যাশবোর্ড) সহজ ইংরেজি ও বাংলা সারসংক্ষেপসহ সাজিয়েছে। মোবাইল বা পিসিতে ইন্টারনেট ছাড়াই পড়ার জন্য [manual.html](manual.html) এবং প্রিন্টের জন্য [manual.pdf](manual.pdf) ব্যবহার করুন।
