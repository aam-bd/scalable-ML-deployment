# Chapter 12: Tweaking and Customizing Things Safely

Want to adjust a color, speed up a demo load, or swap in a different model later without breaking the working system? Here is your exact cheat sheet.

## Safe Frontend & Demo Knobs (`dashboard_lite/`)

| What You Want to Change | File & Exact Setting | Safe Advice |
| :--- | :--- | :--- |
| **Allow phones on Wi-Fi to open Visitor Page (`8091`)** | Set `$env:TRY_BIND="0.0.0.0"` before running `dashboard_lite\app.py` (or in `dashboard_lite\.env`) | Safe! Keep port `8090` strictly loopback (`127.0.0.1`) — it is hardcoded in `app.py` so visitors can never click `Demo Load`. |
| **Change Demo Load concurrency (`Light=3, Medium=10, Heavy=24`)** | `PRESETS` dictionary in `dashboard_lite/app.py` + environment `DEMO_LOAD_MAX_CONCURRENCY` (`32`), `DEMO_LOAD_DURATION_SEC` (`60`) | Do not exceed `32` concurrency if laptop CPU rises above `70%`. |
| **Adjust `Serving` pulse window or chart colors** | `POD_COLORS`, CSS `:root` variables in `dashboard_lite/static/style.css`, `drawLineChart` in `dashboard_lite/static/app.js` | Edit CSS hex colors freely; `1920x1080` single-screen CSS assumes compact card padding. |
| **Change Visitor Upload Rate Limit or Image Size** | `CLASSIFIER_RATE_LIMIT_RPM=30` in `.env`, `5 * 1024 * 1024` bytes check in `dashboard_lite/app.py` | Lowering rate limit protects TF Serving from classroom spam. |

## Safe Cluster Knobs (`k8s/overlays/`)

| What You Want to Change | File & Exact Field |
| :--- | :--- |
| **Change static replica count** | `k8s/overlays/tier2-static-2r/` or `-4r/deployment.yaml` -> `spec.replicas` (`kubectl scale` temporarily, or edit YAML + `kubectl apply -k`) |
| **Change HPA target or min/max Pods** | `k8s/overlays/tier3-hpa/hpa.yaml` -> `averageUtilization: 50`, `minReplicas: 1`, `maxReplicas: 5`, `stabilizationWindowSeconds: 60` |
| **Swap to a new AI model with different classes** | 1. Re-export SavedModel via `serving/export_serving_model.py`<br>2. Rebuild/push Docker image (`:v2` / new tag)<br>3. Update `SCENE_CLASSES` list in `dashboard_lite/app.py`, `demo/gateway/main.py`, and `artifacts/class_names.json` |

## What NOT to Edit Unintentionally

- **Do NOT commit `.env` or `.k3s-ca.pem` to Git:** Both hold cluster bearer tokens / CA certs and are `.gitignore`d.
- **Do NOT touch `results/raw/`:** Benchmark tables (`analysis/make_charts.py`) read directly from raw CSV/JSON artifacts.
- **Do NOT enable Linux swap or Proxmox memory ballooning:** Keeps latency benchmarks clean and reproducible.

---

**বাংলা সংক্ষেপ (Chapter 12):**
ডেমো লোডের চাপ, পোর্ট বাইন্ডিং (`TRY_BIND=0.0.0.0`), চার্টের রঙ বা HPA সীমা সহজেই `.env`, `dashboard_lite/app.py`, এবং `k8s/overlays/` থেকে বদলানো যায়। তবে `.env` টোকেন কখনো Git-এ আপলোড করবেন না।
