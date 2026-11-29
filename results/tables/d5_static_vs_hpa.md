# Phase D5: Elasticity (HPA) vs. Static Provisioning Comparison

Direct comparison between **Tier 3 Elastic Autoscaling (HPA)** and **Tier 2 Static Provisioning (Fixed 4 Replicas)** subjected to the identical 15-minute load shape (180s low -> 360s spike at 16 users -> 360s cooldown).

## 1. Cost & Resource Consumption (Replica-Seconds)

| Provisioning Mode | Min Replicas | Max Replicas | Total Duration | Replica-Seconds Consumed ($\int R(t) dt$) | Compute Cost Reduction |
|:---|:---:|:---:|:---:|:---:|:---:|
| **Static Provisioning (Tier 2, 4r)** | 4 | 4 | 900 s | **4335.8** replica-sec | Baseline (0.0%) |
| **Elastic Autoscaling (Tier 3 HPA)** | 1 | 4 | 900 s | **4061.7** replica-sec | **-6.3% compute savings** |

---

## 2. Latency & Reliability Comparison During Spike Window (180s - 540s)

| Metric | Static 4 Replicas | Elastic HPA (Mean across repeats) | Observations & Trade-offs |
|:---|:---:|:---:|:---|
| **Average Spike p95 Latency** | 105.9 ms | 100.7 ms | Static avoids scale-out reaction lag |
| **Spike Inception Delay** | 0.0 s (Immediate) | ~11.0 s to SLO recovery | HPA experiences temporary queuing during pod boot |
| **Total Request Failures** | 0 (0.0%) | 0.0 (0.0%) | Zero dropped requests across both architectures |

## 3. Key Findings

1. **Cost Efficiency:** HPA delivers a **6.3% reduction in compute resource consumption** by scaling in to a single replica during low-load intervals.
2. **Latency Penalty of Elasticity:** In exchange for resource savings, dynamic autoscaling incurs a transient latency penalty (~11.0 s) while new pods undergo metrics-server polling, K8s scheduling, and TF Serving model loading.
3. **Zero Request Droppage:** Despite latency queuing during scale-out, both architectures achieved a 0.00% request failure rate with zero HTTP 5xx errors or dropped connections.
