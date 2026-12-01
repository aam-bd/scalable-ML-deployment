# Phase D8: Charts, analysis, README and presentation outline

You are starting Phase D8 (final) of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `PROGRESS.md` (confirm D1 to D7 are complete; if not, stop and tell me)

Write a short plan and wait for my approval. Do only this phase.

## Tasks

1. **Chart script** (`analysis/make_charts.py`). It must read only from `results/raw/` and regenerate every chart and table. Produce into `results/charts/` and `results/tables/`:
   - Throughput (RPS) and p95 latency vs tier and replica count, with run-to-run spread
   - Latency percentiles (p50, p95, p99) vs user steps per configuration
   - Scaling efficiency vs replicas
   - Payload format comparison (base64 JPEG vs JSON tensor), including request size
   - HPA timeline: users, RPS, p95, replica count, CPU %, with the spike and scale events marked
   - Rollout timeline with failures marked, for R1, R2, R3
   - Optional: batching and gRPC if they were run
2. **README.md** with: the research question; architecture diagram (Mermaid or an image); how to reproduce every phase; result tables and charts; the bottleneck analysis answering each point below with evidence or "not determined":
   - CPU limit saturation vs host-level saturation (single physical host)
   - memory pressure and OOM events
   - HPA reaction lag and pod cold-start time (split into decision, scheduling, pull, model load)
   - load distribution across pods
   - request overhead (payload size and serialization)
3. **Limitations and honest assessment:** strongest points, weakest points, and constraints (single physical host so replicas share cores, CPU only, baked-in model coupled to image rebuilds, laptop-to-server LAN client, small sample of repeats, unused GPU).
4. **Claims check** (`docs/claims_check.md`): a table of every numeric claim in the README, the file it comes from, and the command that produced it. Remove any claim that cannot be traced.
5. **Presentation outline** (`docs/PRESENTATION_OUTLINE.md`): 10 to 12 slides as text (title, key message, which chart or demo), ending with the live demo and a Q and A preparation list of likely questions with evidence-based answers.
6. **Reproducibility check:** from a clean checkout of the repo (no results), run the scripts in dry-run or smoke mode to confirm they start and the README commands are correct. Do not rerun full benchmarks unless I ask.
7. Update `PROGRESS.md` and list all final deliverables with paths.

## Do NOT

- Change any raw result. Do not rerun experiments to get nicer numbers.
- Put unverified claims or invented numbers into the README.

## Gate

All charts regenerate from raw data with one command, every README claim is traced in `claims_check.md`, limitations are stated, and `PROGRESS.md` is updated.
