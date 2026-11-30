# Claims Traceability Audit (`docs/claims_check.md`)

Every numerical metric, hardware specification, latency value, throughput figure, and error rate cited in `README.md` and the final project report traces directly to a persisted artifact in `results/raw/`, `results/tables/`, or `model_source/`. No numbers are invented, extrapolated, or altered.

---

## 1. Model & Baseline Claims (Phases D1 & Source Artifacts)

| Claim / Metric | Reported Value | Source File | Producing Command / Script |
|:---|:---|:---|:---|
| Model Architecture & Parameters | MobileNetV2, `2,265,670` total params (`1,847,302` trainable Stage 2) | `model_source/training_config.json` | Source model export |
| Dataset Split Sizes | Train: `11,928`, Val: `2,106`, `seg_test`: `3,000` (6 classes) | `model_source/training_config.json`, `model_source/evaluation_metrics.json` | Training & evaluation run |
| Test Set Accuracy (`seg_test`) | `92.50%` (`2,775 / 3,000` correct, macro F1 `0.9264`) | `model_source/evaluation_metrics.json` | Phase 3 model evaluation |
| Dual-Signature Parity (`serving_default`, `serving_tensor`) | `100.0%` top-1 agreement (`max_abs_diff = 2.384e-6` across 240 images) | `results/raw/d1_equivalence.json` | `python serving/verify_serving.py` |
| Container Image Footprint | `classifier-serving:v1` (`181.68 MB`, `sha256:fd77f084...`) | `results/raw/d1_container_baseline.json` | `docker build -t classifier-serving:v1 -f serving/Dockerfile .` |
| Local Container Model Load Time | `1.69 s` to `"state": "AVAILABLE"` | `results/raw/d1_container_baseline.json` | Phase D1 baseline benchmark |
| Container Memory Footprint (Local Docker) | Idle: `132.7 MiB`, 50 reqs: `274.6 MiB`, 500 reqs: `365.3 MiB` | `results/raw/d1_container_baseline.json` | Phase D1 baseline benchmark |
| Local Container Latency (`serving_default`) | Median: `30.48 ms`, p95: `45.41 ms` | `results/raw/d1_container_baseline.json` | Phase D1 baseline benchmark |

---

## 2. Infrastructure & Cluster Claims (Phase D3)

| Claim / Metric | Reported Value | Source File | Producing Command / Script |
|:---|:---|:---|:---|
| Proxmox Physical Host Budget | Ryzen 7 5700X (16 threads), `32 GB` RAM; Allocated: `13 vCPU`, `17 GB` RAM | `infra/proxmox_vm_runbook.md`, `results/raw/host_cpu/e3_tier2_tensor_cpu.png` | Proxmox VE host configuration |
| K3s Version & Node Count | `v1.31.2+k3s1`, 4 nodes (`k3s-server` + `k3s-worker-1..3`) + `ops` VM 105 | `PROGRESS.md` (Section D3) | `kubectl get nodes -o wide` |
| Phase D3 Cluster Smoke Throughput | `1,377` requests, `171.65 RPS`, `0.00%` failures, p50 `18 ms`, p95 `65 ms` | `PROGRESS.md` (Section D3) | `python loadtest/run_benchmark.py --host http://10.13.130.137:30501 --users 6 --spawn-rate 2 --run-time 10s --overlay tier2-static --output-dir scratch/d3_cluster_smoke` |

---

## 3. Static Scaling & Payload Format Claims (Phase D4)

| Claim / Metric | Reported Value | Source File | Producing Command / Script |
|:---|:---|:---|:---|
| Latency SLO & Error Budget | `p95 <= 100.0 ms`, failure rate `< 1.0%` | `results/tables/d4_summary.md` | `python analysis/make_charts.py` |
| Tier 1 (`e1_tier1_1r`, 250m/500m) | Max sustainable: `43.01 RPS` (2 users, p95 `89.0 ms`); Peak: `45.83 RPS` (32 users) | `results/tables/d4_summary.md` | `python loadtest/run_sweep.py --exp-id e1_tier1_1r --overlay tier1-constrained --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3` |
| Tier 2, 1 Replica (`e2_tier2_1r`, 500m/1000m) | Max sustainable: `93.04 RPS` (4 users, p95 `84.0 ms`); Peak: `93.99 RPS` (8 users) | `results/tables/d4_summary.md` | `python loadtest/run_sweep.py --exp-id e2_tier2_1r --overlay tier2-static-1r --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3` |
| Tier 2, 2 Replicas (`e2_tier2_2r`) | Max sustainable: `162.01 RPS` (8 users, p95 `93.0 ms`); Peak: `173.85 RPS` (32 users) | `results/tables/d4_summary.md` | `python loadtest/run_sweep.py --exp-id e2_tier2_2r --overlay tier2-static-2r --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3` |
| Tier 2, 4 Replicas (`e2_tier2_4r`) | Max sustainable: `281.79 RPS` (16 users, p95 `97.0 ms`); Peak: `284.94 RPS` (32 users) | `results/tables/d4_summary.md` | `python loadtest/run_sweep.py --exp-id e2_tier2_4r --overlay tier2-static-4r --user-steps 1,2,4,8,16,32,64 --step-duration 60s --repeats 3` |
| Horizontal Scaling Efficiency | `E(1) = 100.0%`, `E(2) = 87.1% (0.87)`, `E(4) = 75.7% (0.76)` | `results/tables/d4_summary.md` | `python analysis/make_charts.py` |
| Static Scaling Failure Rate | `0.0%` across all steps (`e1`, `e2`, `e3`, `b0`) | `results/tables/d4_summary.md` | `python analysis/make_charts.py` |
| Pod Memory in D4 Snapshot (`kubectl top pods`, Kind context) | `401.0 Mi` – `404.0 Mi` (captured prior to `~/.kube/config` switch to K3s) | `results/tables/d4_summary.md` | `python analysis/make_charts.py` |
| Mean Wire Payload Sizes | Base64 JPEG: `19,712 bytes (19.25 KB)`; Float Tensor JSON: `551,633 bytes (538.70 KB)` (`27.98x`) | `results/tables/d4_payload_comparison.md` | `python analysis/make_charts.py` |
| Payload Serialization Impact (`e3_tier2_tensor`) | Max sustainable: `65.98 RPS` (-29.1% vs `93.04 RPS`); Peak: `72.51 RPS`; 1-user p50: `27.0 ms` vs `9.0 ms` (3.0x) | `results/tables/d4_payload_comparison.md` | `python loadtest/run_sweep.py --exp-id e3_tier2_tensor --overlay tier2-static-1r --payload-format tensor --user-steps 1,2,4,8,16,32 --step-duration 60s --repeats 3` |

---

## 4. HPA Elasticity Claims (Phase D5)

| Claim / Metric | Reported Value | Source File | Producing Command / Script |
|:---|:---|:---|:---|
| Total Phase D5 Requests & Errors | `627,267` requests across 4 runs (`151,082 + 151,347 + 162,774 + 162,064`), `0` failures (`0.000%`) | `results/raw/d5_*/metadata.json`, `PROGRESS.md` | `python loadtest/run_d5_hpa.py --host http://10.13.130.137:30501 --repeats 3` |
| Spike to HPA Decision Delay | Mean `3.7 s` (`3.7 s`, `4.3 s`, `3.2 s`) | `results/tables/d5_summary.md` | `python analysis/make_charts.py` |
| Pod Cold-Start Decomposition (Mean of 15 pods) | Scheduling: `0.0 s`, Container Init: `0.5 s`, Model Load & Probe: `2.1 s`, Total Ready: `2.7 s` | `results/tables/d5_pod_lifecycle.md` | `python analysis/make_charts.py` |
| Time to SLO Recovery (`p95 <= 100 ms`) | Mean `11.0 s` across all 3 repeats | `results/tables/d5_summary.md` | `python analysis/make_charts.py` |
| Replica Oscillation | `None` (monotonically scaled up to peak `5 / 5` replicas) | `results/tables/d5_summary.md` | `python analysis/make_charts.py` |
| Scale-Down Timing | `91.1 s` partial scale-down (`5 -> 4` replicas) in `d5_hpa_rep_2`; L4 keep-alive connection pinning prevented full drop to `1` during active 2-user cooldown | `results/tables/d5_summary.md`, `results/raw/d5_hpa_rep_2/telemetry.csv` | `python analysis/make_charts.py` |
| Replica-Seconds Consumed | HPA mean: `4,061.7` replica-sec; Static baseline run (`d5_static_4r`): `4,335.8` replica-sec (`-6.3%` measured delta; note: pre-existing HPA kept 5 replicas active in `d5_static_4r`, vs `3,600` theoretical 4R*900s) | `results/tables/d5_static_vs_hpa.md`, `results/raw/d5_static_4r/telemetry.csv` | `python analysis/make_charts.py` |
| D5 Telemetry Pod Memory Range | Min `124 Mi`, Median `254 Mi`, Max `312 Mi` | `results/raw/d5_*/telemetry.csv` | Python scan of `results/raw/d5_*/telemetry.csv` |

---

## 5. Rolling Update, Rollback & Fault Isolation Claims (Phase D6)

| Claim / Metric | Reported Value | Source File | Producing Command / Script |
|:---|:---|:---|:---|
| Total Phase D6 Requests & Errors | `192,078` requests (`93,153 + 44,714 + 54,211`) across 9 runs, `0` failures (`0.000%`) | `results/tables/d6_summary.md` | `python loadtest/run_d6_rollout.py --repeats 3` |
| R1 Rolling Update (`v1 -> v2`) | `93,153` requests, `0` failures, mean duration `37.2 s`, baseline p95 `48.5 ms` -> transition p95 `49.6 ms` | `results/tables/d6_summary.md` | `python analysis/make_charts.py` |
| R2 Instantaneous Rollback (`v2 -> v1`) | `44,714` requests, `0` failures, mean duration `37.7 s`, baseline p95 `61.8 ms` -> transition p95 `63.3 ms` | `results/tables/d6_summary.md` | `python analysis/make_charts.py` |
| R3 Broken `v3` Negative Test | `54,211` requests, `0` failures, stall window `90.7 s`, baseline p95 `56.1 ms` -> transition p95 `57.1 ms`, `0` requests routed to broken `v3` pod | `results/tables/d6_summary.md`, `results/raw/r3_broken_rep_1/metadata.json` | `python analysis/make_charts.py` |

---

## 6. Tunnel & Demo Gateway Security Claims (Phase D7)

| Claim / Metric | Reported Value | Source File | Producing Command / Script |
|:---|:---|:---|:---|
| Automated Boundary Verification | `24 / 24` checks passed (`GET /`, `/healthz`, `/predict` 200; internal paths 404; ports `6443, 8006, 22, 5000, 8501, 30501, 8500, 30500` blocked; invalid payload 400; `>5 MB` payload 413; burst rate limit 429) | `docs/security_verification.md` | `python demo/verify_security.py --url https://sail-poetry-cultural-reasons.trycloudflare.com` |
| End-to-End Public Prediction Latency | `< 20 ms` TF Serving latency across 6 test classes (`14.5 ms` – `19.9 ms`) | `PROGRESS.md` (Section D7) | `python scratch/test_classes_tunnel.py` |
