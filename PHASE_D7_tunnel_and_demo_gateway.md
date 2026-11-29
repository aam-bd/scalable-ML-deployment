# Phase D7: Demo gateway and public access through Cloudflare Tunnel

You are starting Phase D7 of the scalable TF Serving deployment project.

Before doing anything else, read:
1. `00_DEPLOYMENT_SPEC.md`
2. `PROGRESS.md` (confirm D6 is complete and the cluster is on `v1`; if not, stop and tell me)

Write a short plan and wait for my approval. Do only this phase.

## Tasks

1. **Demo gateway** (`demo/gateway/`, FastAPI, its own `requirements.txt` and Dockerfile):
   - `GET /` simple upload page; `POST /predict` accepts one image.
   - Validate it is a real JPEG or PNG (Pillow), enforce a size limit (5 MB), reject everything else.
   - Send the image bytes to TF Serving through the cluster NodePort (address from an environment variable), using `serving_default`, and return: predicted class, confidence, all six probabilities, gateway-measured latency. State clearly that confidence is a softmax score, not a calibrated probability.
   - `GET /healthz`. In-memory rate limit per client IP. No stack traces to clients. No logging of image contents. CORS disabled.
2. **Docker Compose on the ops VM** (`infra/ops/`): gateway and `cloudflared`. Secrets in an untracked `.env`.
3. **Tunnel.** Default to a Cloudflare **quick tunnel** (random URL, no domain). Use a **named tunnel** only if the spec names a domain. The tunnel must point **only** at the gateway.
4. **Security verification** (record the results): from the laptop, through the public URL, confirm that only the gateway's routes respond; confirm TF Serving, the Kubernetes API, SSH and the Proxmox UI are not reachable via the tunnel; confirm no new inbound port was opened. Check that an oversized or non-image upload is rejected.
5. **End-to-end test** from outside the LAN if possible (I will test from a phone on mobile data and tell you the result), and from the laptop.
6. **Demo script** (`docs/DEMO_SCRIPT.md`): a timed live-demo sequence for the class, covering the upload demo, a short LAN-side load ramp with `kubectl get hpa -w` and `kubectl get pods -w` visible, and a fallback plan (pre-recorded screen capture and pre-generated charts) in case the network in the classroom blocks something. Mention that if the classroom is on a different network from the server, LAN addresses will not work and a private-access option such as Tailscale is the alternative; do **not** set it up unless I ask.

## Do NOT

- Expose the TF Serving endpoint, the Kubernetes API, SSH or the Proxmox UI.
- Run any benchmark through the tunnel.
- Commit tunnel tokens or URLs with secrets.
- Start D8.

## Gate

The public URL serves predictions through the gateway only, security checks are recorded, the demo script exists, and `PROGRESS.md` is updated.
