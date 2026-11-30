# Phase D9C: Visual load tester

You are starting Phase D9C of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `00_D9_DASHBOARD_ADDENDUM.md`
3. `PROGRESS.md` (confirm D9B is complete; if not, stop and tell me)

Write a short plan and wait for my approval. Do only this phase. The load tester exists **only in controller mode**.

## Tasks

1. **Generator** (`dashboard/backend/loadgen/`, asyncio with a pooled HTTP client):
   - Closed-loop (N concurrent users with optional think time) and open-loop (target requests per second).
   - Patterns: constant, ramp, step, spike, sine, and a custom schedule defined as a list of (time, level) points. The UI shows a preview curve before the test starts.
   - Payloads: the `loadtest/payloads` images, balanced across classes or restricted to one class, `serving_default` or `serving_tensor`, and upload of one custom image. Option for keep-alive connections or a new connection per request (to show how connection reuse affects the spread across pods).
   - Safety from the addendum: caps, one test at a time, an always-working stop button, auto-stop on a high error rate, a confirmation above a threshold, and token authentication.
   - Generator health: event-loop lag and generator CPU shown in the UI, with a warning when the generator itself becomes the limit.
2. **Live visualization** next to the cluster panels on a shared time axis:
   - Target vs achieved RPS, in-flight requests, p50, p95, p99 over a rolling window, error rate by error type.
   - A live latency histogram and a request scatter (each recent request as a dot, colored by latency).
   - Prediction view: thumbnails of recent requests with predicted class and confidence, per-class prediction counts, and a confidence histogram. State that softmax values are confidence scores, not calibrated probabilities.
   - Overlays: pod count, CPU and HPA scale events from the cluster panels, with the test start and stop marked.
   - Per-pod request share during the test from the TF Serving counters (deltas).
3. **Run summary.** At the end: achieved RPS, latency percentiles, error totals, and the pod count and CPU peak reached. Export JSON and CSV and a PNG of the main charts to `results/dashboard/runs/`. Every export and screen carries a "DEMO LOAD" label.
4. **Validation against Locust** (record in `results/dashboard/loadgen_validation.md`): using the same payloads, replica count and duration, run the dashboard generator and Locust (from the laptop) at three levels: low, about 50% of the max sustainable RPS, and near saturation. Compare RPS and p50 and p95 and report the real differences. If any difference exceeds 15%, explain the cause (for example Python client overhead) and show the generator-health warning behavior in that case. Do not tune either tool to make them agree.
5. **Interaction with HPA.** Run a spike pattern with the HPA overlay active and confirm the dashboard shows the whole story: load rises, CPU rises, HPA decides, pods start, p95 recovers.

## Do NOT

- Use dashboard results in the benchmark chapters (only in the validation section).
- Run the load tester through the tunnel or in viewer mode.
- Raise the safety caps above what D4 showed the cluster can safely handle without asking me.
- Start D9D.

## Gate

All patterns run and stop cleanly, the safety limits are tested (cap, stop button, auto-stop), the Locust validation is recorded with real differences, the spike demo shows the full HPA story, and `PROGRESS.md` is updated.
