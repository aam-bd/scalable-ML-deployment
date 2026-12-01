# Phase D3: Proxmox VMs, K3s cluster and registry

You are starting Phase D3 of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `PROGRESS.md` (confirm D2 is complete; if not, stop and tell me)

Write a short plan and wait for my approval. Do only this phase.

## Division of work

- **I create the VMs** on Proxmox, following a runbook that **you** write. **You never run commands on the Proxmox host**, and you never touch any VM except the new ones.
- After I give you SSH access to the new VMs (and only those), you install and verify the software.

## Tasks

1. **Write `infra/proxmox_vm_runbook.md`** (step by step, for a person): the five new VMs (k3s-server, k3s-worker-1/2/3, ops) with vCPU, RAM, disk, static IP plan, CPU type `host`, ballooning off, a standard Linux image, a dedicated SSH user and key, how to disable swap, time sync, and a checklist I tick before telling you the VMs are ready. Include the RAM math for the host so I can confirm there is enough free memory, and a reminder to stop other busy VMs during benchmarks.
2. **Wait for my confirmation** that the VMs exist, then verify over SSH on each: reachability, `grep -c avx /proc/cpuinfo` (must be non-zero), RAM, vCPU, swap off, clock sync. Stop and report if AVX is missing.
3. **K3s install** (pinned version) with scripts in `infra/k3s/`: server on k3s-server (disable Traefik, keep metrics-server), agents join on the three workers. Verify all nodes are Ready and `kubectl top nodes` works.
4. **Private registry** on the ops VM (Docker Compose in `infra/ops/`), plain HTTP inside the LAN, with `registries.yaml` on all K3s nodes and the Docker insecure-registry setting on the laptop. Push `classifier-serving:v1` and confirm a pod can pull it.
5. **Kubeconfig on the laptop** (server address replaced, stored outside the repo, permissions 600). Confirm `kubectl` works from the laptop.
6. **Deploy and smoke test** the tier1 overlay on the real cluster, then tier2 with 3 replicas. Confirm the NodePort answers from the laptop over the wired LAN, requests reach all pods, and a short Locust run works through the same harness as D2. Record the LAN round-trip time (ping) between laptop and server.
7. **Teardown script** that removes only Kubernetes resources created by this project (not VMs).
8. Update `PROGRESS.md` with the cluster facts (versions, node IPs without secrets, pod placement, image digests).

## Do NOT

- Run any command on the Proxmox host.
- Modify or inspect other VMs.
- Expose any port to the internet.
- Run benchmarks yet (that is D4).

## Gate

All nodes Ready, metrics-server works, a pod pulled from the private registry serves predictions to the laptop, traffic reaches multiple pods, and `PROGRESS.md` is updated.
