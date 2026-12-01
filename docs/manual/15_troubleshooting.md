# Chapter 15: Troubleshooting Common Problems (Without Panicking)

Before a demo or viva, calm read-only checks tell you what went wrong in 30 seconds.

| Symptom | Most Likely Cause | Safe Check / Fix |
| :--- | :--- | :--- |
| **Cloudflare `.trycloudflare.com` link stopped working after power cut** | Quick Tunnel assigns a fresh random URL on every container restart | SSH to `student@10.13.130.175`, run `sudo docker logs cloudflared-tunnel 2>&1 \| grep -i trycloudflare.com` *(skip `--tail 30` so startup banner is included)* and open the new `https://...trycloudflare.com` link! If container is down: `cd /opt/ops && sudo docker compose up -d`. |
| **Simple Dashboard (`8090`) shows Red `"Cannot reach the Kubernetes API"`** | Wrong `~/.kube/config` active, `K8S_TOKEN` expired/missing in `dashboard_lite/.env`, or `k3s-server` (`10.13.130.137`) offline | Check `kubectl get nodes` first. If `K8S_TOKEN` expired (`720h`), rotate per `docs/DASHBOARD.md` Section 2 (`kubectl create token dashboard-reader -n default --duration=720h`) and copy into `dashboard_lite/.env`. |
| **CPU % line updates slowly (`~15–20 s`) while RPS updates every `4 s`** | Normal! Kubernetes `metrics-server` aggregates Pod CPU roughly every `15–20 s` | Explain this to evaluators: it is real Kubernetes behavior, never fake smoothing. |
| **No container logs appear in `dashboard_lite`** | Intentional RBAC security limit (`dashboard-reader` gets `HTTP 403` on `pods/log`) | Expected behavior (`results/dashboard/rbac_audit.txt`); **System Log** summarizes Pod crashes (`CrashLoopBackOff`), restarts, node states, and autoscaling in plain English instead. |
| **Pressing Heavy Demo Load doesn't add extra Pods (`Pods Ready` stays `1/1`)** | Cluster currently has static `1`-replica Deployment without `classifier-hpa` applied | Check `kubectl get hpa`. If `"No resources found"`, the cluster is in static baseline mode (`tier2-static`). To demo live autoscaling, apply `k8s/overlays/tier3-hpa` (`kubectl apply -k k8s/overlays/tier3-hpa` — remember to ask operator before mutating a shared demo cluster). |
| **Port `8090` or `8080` says `"address already in use"`** | Previous dashboard Python process is still running | Check active terminal or run `Get-NetTCPConnection -LocalPort 8090` in PowerShell to inspect the PID; keep `8080` and `8090`/`8091` cleanly on separate ports. |
| **Classroom Wi-Fi cannot reach the Proxmox lab server (`10.13.130.137`)** | Lab LAN firewall or remote presentation room | Switch cleanly to Offline Replay Mode on port `8082` (`$env:DASHBOARD_MODE="replay"; $env:ENABLE_COLLECTORS="false"`) using the 4 real recordings in `demo_recordings/`! |

---

**বাংলা সংক্ষেপ (Chapter 15):**
পাওয়ার গেলে Cloudflare লিংক পাল্টানো, `K8S_TOKEN` মেয়াদ উত্তীর্ণ হওয়া, `metrics-server` আপডেটের স্বাভাবিক দেরি, অথবা ল্যাব নেটওয়ার্ক না থাকলে অফলাইন `REPLAY` মোডে যাওয়া—সব সমস্যার সহজ সমাধান এখানে দেওয়া হয়েছে।
