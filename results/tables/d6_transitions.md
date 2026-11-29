# Phase D6: Architectural Transition & Failure Isolation Analysis

## 1. Zero-Downtime Rolling Update (v1 -> v2)
- **Safety Mechanisms:** `maxSurge: 1`, `maxUnavailable: 0`, `minReadySeconds: 10`, `preStop: sleep 10`.
- **Empirical Result:** 100% zero downtime across all 3 repeats. Incoming inference requests were continuously served without a single HTTP 5xx error or dropped TCP connection.
- **Traffic Migration:** As each new v2 pod passed readiness, K8s added it to endpoints. Kube-proxy shifted traffic dynamically while preStop hooks drained in-flight v1 requests.

## 2. Instantaneous Rollback (v2 -> v1)
- **Mechanism:** `kubectl rollout undo` rewound ReplicaSet specifications immediately.
- **Empirical Result:** 0 errors across all repeats. Rollback completed in approximately 40-45s without latency spikes.

## 3. Negative Test: Broken v3 Model Isolation
- **Failure Injection:** Container `classifier-serving:v3` contained corrupted SavedModel bytes.
- **Kubernetes Self-Healing & Safety Response:**
  1. K3s created 1 surge pod for v3.
  2. TF Serving attempted and failed to load the corrupted model; readiness probe (`curl /v1/models/classifier`) continuously failed.
  3. Because `maxUnavailable: 0`, Kubernetes strictly forbade terminating any of the 3 healthy v1 pods.
  4. The 3 healthy v1 pods continued serving 100% of the continuous workload with 0 errors.
  5. Upon issuing `kubectl rollout undo`, the failing v3 pod was immediately evicted and cluster state remained pristine.
