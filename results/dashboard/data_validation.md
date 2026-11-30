# Phase D9A: Dashboard Backend Data & Event Validation

**Validation Timestamp:** `2026-11-30T05:29:54.501536+00:00`  
**SSE Stream Check (`/api/stream`):** Passed (`cluster_summary` emitted on live event stream)  
**Observed `metrics-server` Interval:** `20.0 s`  

## 1. Node Allocation & Usage Cross-Check (`/api/snapshot` vs `kubectl`)

| Node | Ready | Allocatable CPU / Mem | Pod Requests CPU / Mem | Pod Limits CPU / Mem | Used CPU / Mem (Backend) |
|:---|:---:|:---:|:---:|:---:|:---:|
| `k3s-server` | True | `2000m` / `2647.4Mi` | `0m` / `0Mi` | `0m` / `0Mi` | `23.6m` / `700.1Mi` |
| `k3s-worker-1` | True | `3000m` / `3398.3Mi` | `0m` / `0Mi` | `0m` / `0Mi` | `5.8m` / `357.5Mi` |
| `k3s-worker-2` | True | `3000m` / `3398.3Mi` | `500m` / `384Mi` | `1000m` / `768Mi` | `20.1m` / `650.0Mi` |
| `k3s-worker-3` | True | `3000m` / `3398.3Mi` | `0m` / `0Mi` | `0m` / `0Mi` | `6.9m` / `359.8Mi` |

### Raw `kubectl top nodes` Output
```text
NAME           CPU(cores)   CPU(%)   MEMORY(bytes)   MEMORY(%)   
k3s-server     22m          1%       701Mi           26%         
k3s-worker-1   8m           0%       357Mi           10%         
k3s-worker-2   24m          0%       650Mi           19%         
k3s-worker-3   7m           0%       359Mi           10%
```

### Raw `kubectl get pods -o wide` & `kubectl top pods` Output
```text
NAME                                     READY   STATUS    RESTARTS   AGE   IP           NODE           NOMINATED NODE   READINESS GATES
classifier-deployment-5c7b78d4c6-pvnrp   1/1     Running   0          14h   10.42.3.27   k3s-worker-2   <none>           <none>

NAME                                     CPU(cores)   MEMORY(bytes)   
classifier-deployment-5c7b78d4c6-pvnrp   8m           218Mi
```

### Excerpt of `kubectl describe node k3s-worker-2` (Allocated Resources)
```text
  OS Image:                   Ubuntu 26.04.1 LTS
  Operating System:           linux
  Architecture:               amd64
  Container Runtime Version:  containerd://1.7.22-k3s1
  Kubelet Version:            v1.31.2+k3s1
PodCIDR:                      10.42.3.0/24
PodCIDRs:                     10.42.3.0/24
ProviderID:                   k3s://k3s-worker-2
Non-terminated Pods:          (1 in total)
  Namespace                   Name                                      CPU Requests  CPU Limits  Memory Requests  Memory Limits  Age
  ---------                   ----                                      ------------  ----------  ---------------  -------------  ---
  default                     classifier-deployment-5c7b78d4c6-pvnrp    500m (16%)    1 (33%)     384Mi (11%)      768Mi (22%)    14h
Allocated resources:
  (Total limits may be over 100 percent, i.e., overcommitted.)
  Resource           Requests     Limits
  --------           --------     ------
  cpu                500m (16%)   1 (33%)
  memory             384Mi (11%)  768Mi (22%)
  ephemeral-storage  0 (0%)       0 (0%)
  hugepages-1Gi      0 (0%)       0 (0%)
  hugepages-2Mi      0 (0%)       0 (0%)
Events:              <none>
```

## 2. Manifest-Driven Cluster Change & Event Detection Lag

| Action | `kubectl rollout status` Duration | Backend Detection Total | Notes |
|:---|:---:|:---:|:---|
| Scale 1 -> 4 (tier2-static-4r) | 3.56 s | 0.0 s | Ready Replicas: 4 |
| Scale 4 -> 1 (tier2-static) | 0.33 s | 0.0 s | Ready Replicas: 1 |
| Rolling Update v1 -> v2 | 4.49 s | 0.0 s | Image: `10.13.130.175:5000/classifier-serving:v2` |
| Restore v2 -> v1 (tier2-static) | 2.41 s | 0.0 s | Image: `10.13.130.175:5000/classifier-serving:v1` |

## 3. Simulated API Disconnect Resilience Test

- **Test Condition:** Launched backend against unreachable K8s API (`https://127.0.0.1:6499`) while keeping NodePort `http://10.13.130.137:30501` reachable.
- **Observed Behavior:**
  - Process remained alive (`alive: true`, zero crashes or unhandled exceptions).
  - `GET /api/health` transitioned cleanly to `"status": "degraded"` reporting `k8s_watch: "disconnected"` and `metrics_server: "disconnected"`, while `synthetic_probe` remained `"ok"`.
  - `GET /api/snapshot` continued returning `HTTP 200` with cached/known state and explicit per-source health flags.
