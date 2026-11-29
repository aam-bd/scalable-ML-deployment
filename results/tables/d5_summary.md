# Phase D5: HPA Elasticity Experiment Summary

Evaluation of Kubernetes HPA v2 elasticity under a 15-minute dynamic load curve (180s warm-up at 2 users -> 360s spike hold at 16 users -> 360s cooldown at 2 users). Latency SLO: $p95 \le 100\text{ ms}$.

## 1. Key Elasticity Metrics Across Repeats

| Repeat | Spike to HPA Decision ($t_{\text{spike}} \to t_{\text{decision}}$) | Time to p95 Recovery under SLO | Peak Desired / Ready Replicas | Replica Oscillation | Transition Failures | Load Drop to Scale-Down | Drop to Min Replicas (1) | Replica-Seconds Consumed |
|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|
| **d5_hpa_rep_1** | 3.7 s | 11.0 s | 5 / 5 | No | 0 (0.0%) | N/A | N/A | 4169.7 |
| **d5_hpa_rep_2** | 4.3 s | 11.0 s | 5 / 5 | No | 0 (0.0%) | 91.1 s | N/A | 3857.7 |
| **d5_hpa_rep_3** | 3.2 s | 11.0 s | 5 / 5 | No | 0 (0.0%) | N/A | N/A | 4157.7 |
| **Mean** | **3.7 s** | **11.0 s** | **5.0 / 5.0** | **None** | **0.0 (0.0%)** | **91.1 s** | **0.0 s** | **4061.7** |
