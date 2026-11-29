# Proxmox VE Infrastructure Runbook: Scalable ML Deployment Testbed

This runbook documents the architecture, provisioning specifications, resource sizing calculations, and pre-flight operational checklists for the 5-node virtualized Kubernetes inference testbed hosted on Proxmox VE.

---

## 1. Physical Host Specifications & Capacity Calculations

### Host Hardware Baseline
- **CPU:** AMD Ryzen 7 5700X (8 physical cores / 16 threads, AVX2 support)
- **Host Total RAM:** 32 GB DDR4
- **Storage:** NVMe SSD storage pool (`local-lvm`)
- **Management Interface:** `10.13.130.18:8006` (Proxmox VE 8.x)

### Host Resource Budget & Sizing Analysis

| Dimension | Physical Host Total | Allocated to Testbed (5 VMs) | Reserved for Host & Hypervisor | Utilization % |
|:---|:---:|:---:|:---:|:---:|
| **Logical vCPU / Threads** | 16 | 13 | 3 | 81.25% |
| **Physical RAM** | 32,768 MB (32 GB) | 17,408 MB (17 GB) | 15,360 MB (15 GB) | 53.12% |
| **Memory Ballooning** | Disabled (0) | Disabled (0) | N/A | Strict Allocation |
| **Swap Space** | N/A | 0 MB (Disabled) | N/A | Zero Swapping |

> [!IMPORTANT]
> **No Overcommit Guarantee:**
> With 17 GB RAM allocated across all 5 VMs out of 32 GB available physical memory, the host maintains a 15 GB buffer (~47% unallocated). Memory ballooning is strictly set to `0` to prevent memory overcommit, latency jitter, and kernel memory compaction stalls during high-throughput inference benchmarks.
>
> **Isolation Rule:**
> Other student VMs on the cluster (VMs 106–113) must remain idle or stopped during benchmark execution phases (D4, D5, D6) to prevent CPU noisy-neighbor interference on the physical cores.

---

## 2. Virtual Machine Topology & IP Allocation

| VM ID | Hostname | Role in Topology | Static IP | vCPU Count | CPU Model | RAM Allocation | Ballooning | Swap |
|:---:|:---|:---|:---:|:---:|:---:|:---:|:---:|:---:|
| **104** | `k3s-server` | Control Plane & API Server | `10.13.130.137` | 2 vCPU | `host` | 3,072 MB (3 GB) | Off (`balloon=0`) | 0 (Disabled) |
| **101** | `k3s-worker-1` | Serving Worker Node 1 | `10.13.130.179` | 3 vCPU | `host` | 4,096 MB (4 GB) | Off (`balloon=0`) | 0 (Disabled) |
| **102** | `k3s-worker-2` | Serving Worker Node 2 | `10.13.130.178` | 3 vCPU | `host` | 4,096 MB (4 GB) | Off (`balloon=0`) | 0 (Disabled) |
| **103** | `k3s-worker-3` | Serving Worker Node 3 | `10.13.130.177` | 3 vCPU | `host` | 4,096 MB (4 GB) | Off (`balloon=0`) | 0 (Disabled) |
| **105** | `ops` | Docker Registry, Gateway, Monitoring | `10.13.130.175` | 2 vCPU | `host` | 2,048 MB (2 GB) | Off (`balloon=0`) | 0 (Disabled) |
| **Total** | — | — | — | **13 vCPU** | — | **17,408 MB (17 GB)** | — | — |

---

## 3. Provisioning Instructions (For Human Operator)

### 3.1 Proxmox VM Creation Parameters
For each VM in Proxmox VE UI (`10.13.130.18:8006`):
1. **OS:** Linux, Kernel 6.x (Ubuntu 24.04 / standard cloud-init image).
2. **System:** Default machine `q35`, SCSI Controller `VirtIO SCSI single`, Qemu Agent enabled (`agent: 1`).
3. **Disks:** `scsi0` on `local-lvm`, size 32 GB+, cache `Write through` or `Default`.
4. **CPU:**
   - Sockets: 1
   - Cores: 2 (for 104, 105) or 3 (for 101, 102, 103)
   - **Type: `host`** *(MANDATORY: allows guest access to host AVX/AVX2 vector instructions required by TensorFlow Serving).*
5. **Memory:**
   - Specific RAM size as specified in table.
   - **Uncheck "Ballooning Device"** or set Minimum Memory = Maximum Memory (`balloon: 0`).
6. **Network:**
   - Bridge: `vmbr0`
   - Model: `VirtIO (paravirtualized)`
   - IPv4: Static IP per table above, netmask `/24`, gateway `10.13.130.1`, DNS `1.1.1.1` or `8.8.8.8`.

### 3.2 Guest OS Configuration & Hardening

Run the following on all 5 instances after first boot:

```bash
# 1. Ensure dedicated user exists with passwordless sudo
sudo useradd -m -s /bin/bash student
sudo usermod -aG sudo student
echo "student ALL=(ALL) NOPASSWD:ALL" | sudo tee /etc/sudoers.d/student

# 2. Deploy operator SSH authorized key
sudo mkdir -p /home/student/.ssh
echo "<OPERATOR_PUBLIC_KEY>" | sudo tee /home/student/.ssh/authorized_keys
sudo chown -R student:student /home/student/.ssh
sudo chmod 700 /home/student/.ssh
sudo chmod 600 /home/student/.ssh/authorized_keys

# 3. Disable swap permanently
sudo swapoff -a
sudo sed -i '/swap/d' /etc/fstab

# 4. Enable time synchronization
sudo systemctl enable --now systemd-timesyncd
timedatectl set-ntp true

# 5. Enable kernel modules for Kubernetes / K3s
sudo tee /etc/modules-load.d/k8s.conf <<EOF
overlay
br_netfilter
EOF
sudo modprobe overlay
sudo modprobe br_netfilter

# 6. Set sysctl networking parameters
sudo tee /etc/sysctl.d/k8s.conf <<EOF
net.bridge.bridge-nf-call-iptables  = 1
net.bridge.bridge-nf-call-ip6tables = 1
net.ipv4.ip_forward                 = 1
EOF
sudo sysctl --system
```

---

## 4. Pre-Flight Verification Checklist

Before starting software installation (Phase D3), confirm every box is checked:

- [x] Host physical RAM has at least 15 GB unallocated headroom.
- [x] All 5 VMs are powered on with assigned static IPs.
- [x] Passwordless SSH access (`ssh student@<ip>`) functional for all 5 VMs.
- [x] CPU type is `host` and AVX instructions verified:
  ```bash
  grep -c avx /proc/cpuinfo
  ```
  *(Returns 2 on VMs 104, 105; returns 3 on VMs 101, 102, 103).*
- [x] Swap is completely disabled: `swapon --show` returns 0 lines.
- [x] Memory ballooning is disabled (`balloon: 0`).
- [x] Time synchronization is active across all VMs (`timedatectl status`).
- [x] High-speed LAN connectivity verified (ping RTT < 1 ms from client to VMs).
- [x] Background noisy-neighbor VMs (VMs 106–113) paused or confirmed idle.
