# Phase D5: Pod Lifecycle & Startup Phase Decomposition

Breakdown of startup latency for new pods launched by HPA during the traffic spike, captured directly from Kubernetes pod condition transitions:
- **Scheduling Delay:** PodScheduled condition timestamp minus creationTimestamp.
- **Container Init & Image Check:** Container startedAt minus PodScheduled.
- **Model Load & Readiness:** Ready condition timestamp minus container startedAt (readiness probe polling `/v1/models/classifier`).

| Pod Name | Node | Scheduling Delay | Container / Image Init | Model Load & Ready Probe | Total Startup Latency |
|:---|:---:|:---:|:---:|:---:|:---:|
| `classifier-deployment-5c7b78d4c6-xsjh7` | k3s-worker-1 | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-2sd97` | k3s-worker-3 | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-gnjnb` | k3s-worker-2 | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-rxps7` | k3s-server | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-rmknh` | k3s-worker-3 | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-xsjh7` | k3s-worker-1 | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-b96h6` | k3s-worker-2 | 0.0 s | 1.0 s | 2.0 s | **3.0 s** |
| `classifier-deployment-5c7b78d4c6-l9kg9` | k3s-server | 0.0 s | 1.0 s | 2.0 s | **3.0 s** |
| `classifier-deployment-5c7b78d4c6-r8hn6` | k3s-worker-3 | 0.0 s | 1.0 s | 2.0 s | **3.0 s** |
| `classifier-deployment-5c7b78d4c6-x458d` | k3s-worker-1 | 0.0 s | 1.0 s | 2.0 s | **3.0 s** |
| `classifier-deployment-5c7b78d4c6-xsjh7` | k3s-worker-1 | 0.0 s | 0.0 s | 2.0 s | **2.0 s** |
| `classifier-deployment-5c7b78d4c6-7dpps` | k3s-worker-2 | 0.0 s | 1.0 s | 2.0 s | **3.0 s** |
| `classifier-deployment-5c7b78d4c6-h7skg` | k3s-worker-3 | 0.0 s | 1.0 s | 3.0 s | **4.0 s** |
| `classifier-deployment-5c7b78d4c6-ghf99` | k3s-server | 0.0 s | 1.0 s | 3.0 s | **4.0 s** |
| `classifier-deployment-5c7b78d4c6-ntfzc` | k3s-worker-3 | 0.0 s | 1.0 s | 2.0 s | **3.0 s** |
| **Average Across New Pods** | — | **0.0 s** | **0.5 s** | **2.1 s** | **2.7 s** |
