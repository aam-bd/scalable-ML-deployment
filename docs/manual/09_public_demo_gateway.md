# Chapter 9: Public Access, Demo Gateway, and Security Boundaries

How do we let someone open a link on their mobile phone anywhere on the internet and classify a photo—without exposing Kubernetes (`:6443`), Proxmox (`:8006`), SSH (`:22`), or TF Serving (`:30501`)?

## The Three-Container Shield on VM 105 (`infra/ops/docker-compose.yml`)

| Container on VM 105 (`ops`) | Internal Port | Job |
| :--- | :---: | :--- |
| **`local-registry`** | `5000` | Stores Docker images on the LAN (`10.13.130.175:5000`) |
| **`demo-gateway`** (`demo/gateway/main.py`) | `8000` | Web UI + strict security filter forwarding valid uploads to `10.13.130.137:30501` |
| **`cloudflared-tunnel`** | Outbound only | Creates a free encrypted **Cloudflare Quick Tunnel** (`https://<random-words>.trycloudflare.com`) directly to `http://gateway:8000` |

> **Why Quick Tunnel URLs change on reboot:** Cloudflare Quick Tunnel generates a fresh random `*.trycloudflare.com` hostname every time `cloudflared-tunnel` starts (after a power loss or VM reboot). Check Chapter 15 for the exact 1-line `docker logs` command to read the new URL.

## Built-In Security Checks (`demo/gateway/main.py`)

- **Size Gate (`<= 5 MB`):** Rejects larger uploads cleanly with `HTTP 413`.
- **Real Image Check:** Opens bytes with Pillow `Image.verify()` accepting strictly `JPEG` and `PNG`; renamed text scripts or corrupt files get `HTTP 400`.
- **Rate Limiter (`30 req / 60s` per IP):** Stops spam floods with `HTTP 429` (reads `cf-connecting-ip` header passed by Cloudflare).
- **Zero File/Image Logging & Locked API Surface:** `docs_url=None`, `redoc_url=None`, `openapi_url=None`, CORS disabled, stack traces suppressed, and uploaded image bytes/Base64 strings are **never** written to disk or logs.

## Verified `24 / 24` Security Boundary Tests (`docs/security_verification.md`)

Running `python demo/verify_security.py --url <tunnel-url>` verified:
- Public `/` (page), `/healthz` (health JSON), and `/predict` (`HTTP 200`, `< 20 ms` TF Serving latency across all 6 classes) work.
- Internal K8s paths (`/metrics`, `/api/v1/namespaces`, `/docs`, `/openapi.json`, `/admin`, `/etc/passwd`) all return `HTTP 404`.
- All internal lab ports (`6443, 8006, 22, 5000, 8501, 30501, 8500, 30500`) stay blocked from the public internet.

---

**বাংলা সংক্ষেপ (Chapter 9):**
VM 105 (`ops`)-এ FastAPI Demo Gateway ও Cloudflare Quick Tunnel চালিয়ে নিরাপদে ফোনের ব্রাউজার থেকে মডেল ব্যবহার করা যায়। ৫ মেগাবাইট সীমা, আসল ছবি যাচাই, ৩০ রিকোয়েস্ট/মিনিট লিমিট এবং ২৪/২৪টি সিকিউরিটি চেক দিয়ে প্রাইভেট সার্ভার সম্পূর্ণ সুরক্ষিত রাখা হয়েছে।
