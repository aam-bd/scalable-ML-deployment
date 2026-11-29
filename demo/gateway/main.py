import base64
import io
import json
import logging
import os
import time
from collections import defaultdict
from typing import Dict, List, Tuple

import httpx
from fastapi import FastAPI, File, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse
from PIL import Image

# ---------------------------------------------------------------------------
# Logging Configuration
# Strict rule: NEVER log image binary data or base64 strings.
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("demo-gateway")

# ---------------------------------------------------------------------------
# Configuration & Constants
# ---------------------------------------------------------------------------
TF_SERVING_URL = os.getenv(
    "TF_SERVING_URL",
    "http://10.13.130.137:30501/v1/models/classifier:predict",
)
MAX_FILE_SIZE_BYTES = 5 * 1024 * 1024  # 5 MB strict limit
RATE_LIMIT_MAX_REQUESTS = int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "30"))
RATE_LIMIT_WINDOW_SECONDS = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))

CLASS_NAMES: List[str] = [
    "buildings",
    "forest",
    "glacier",
    "mountain",
    "sea",
    "street",
]

# ---------------------------------------------------------------------------
# In-Memory Rate Limiter (Sliding Window per IP)
# ---------------------------------------------------------------------------
class InMemoryRateLimiter:
    def __init__(self, max_requests: int, window_seconds: int):
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self.history: Dict[str, List[float]] = defaultdict(list)

    def is_allowed(self, client_ip: str) -> Tuple[bool, int]:
        now = time.time()
        cutoff = now - self.window_seconds
        # Evict timestamps older than window
        timestamps = [t for t in self.history[client_ip] if t > cutoff]
        self.history[client_ip] = timestamps

        if len(timestamps) >= self.max_requests:
            retry_after = int(self.window_seconds - (now - timestamps[0])) + 1
            return False, max(1, retry_after)

        self.history[client_ip].append(now)
        return True, 0

rate_limiter = InMemoryRateLimiter(
    max_requests=RATE_LIMIT_MAX_REQUESTS,
    window_seconds=RATE_LIMIT_WINDOW_SECONDS,
)

# ---------------------------------------------------------------------------
# FastAPI App (CORS Disabled by default)
# ---------------------------------------------------------------------------
app = FastAPI(
    title="Intel Image Classification Demo Gateway",
    description="Secure inference gateway forwarding base64 requests to K3s TensorFlow Serving cluster.",
    version="1.0.0",
    docs_url=None,  # Disable public OpenAPI docs
    redoc_url=None,
    openapi_url=None,  # Disable OpenAPI schema route
)

# Global exception handler - Prevents stack traces leaking to clients
@app.exception_handler(Exception)
async def generic_exception_handler(request: Request, exc: Exception):
    logger.error(f"Unhandled exception during request {request.method} {request.url.path}: {exc}")
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"error": "An internal server error occurred. Please try again later."},
    )

# ---------------------------------------------------------------------------
# Rate Limiting Middleware / Dependency Helper
# ---------------------------------------------------------------------------
def check_rate_limit(request: Request):
    # Cloudflare passes real client IP in CF-Connecting-IP
    forwarded = request.headers.get("cf-connecting-ip") or request.headers.get("x-forwarded-for")
    client_ip = forwarded.split(",")[0].strip() if forwarded else (request.client.host if request.client else "unknown")

    allowed, retry_after = rate_limiter.is_allowed(client_ip)
    if not allowed:
        logger.warning(f"Rate limit exceeded for client IP: {client_ip}")
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Rate limit exceeded. Maximum {RATE_LIMIT_MAX_REQUESTS} requests per minute. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )

# ---------------------------------------------------------------------------
# HTML UI Template (Single Page, Embedded CSS, Responsive)
# ---------------------------------------------------------------------------
INDEX_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Edge Image Classifier | TF Serving Demo</title>
  <style>
    :root {
      --bg: #0f172a;
      --card-bg: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --text-muted: #94a3b8;
      --accent: #38bdf8;
      --accent-hover: #0284c7;
      --success: #10b981;
      --warning: #f59e0b;
      --bar-bg: #334155;
    }
    * { box-sizing: border-box; margin: 0; padding: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
    body { background-color: var(--bg); color: var(--text); padding: 20px 16px; min-height: 100vh; display: flex; flex-direction: column; align-items: center; }
    .container { width: 100%; max-width: 680px; }
    header { text-align: center; margin-bottom: 24px; }
    h1 { font-size: 1.75rem; font-weight: 700; margin-bottom: 8px; color: #fff; }
    p.subtitle { color: var(--text-muted); font-size: 0.95rem; line-height: 1.4; }
    .badge { display: inline-block; padding: 4px 10px; font-size: 0.75rem; font-weight: 600; border-radius: 9999px; background: rgba(56, 189, 248, 0.15); color: var(--accent); margin-top: 6px; }
    .card { background: var(--card-bg); border: 1px solid var(--border); border-radius: 12px; padding: 24px; box-shadow: 0 10px 25px -5px rgba(0,0,0,0.3); margin-bottom: 20px; }
    .drop-zone { border: 2px dashed var(--border); border-radius: 8px; padding: 32px 16px; text-align: center; cursor: pointer; transition: all 0.2s; background: rgba(15, 23, 42, 0.4); }
    .drop-zone:hover, .drop-zone.dragover { border-color: var(--accent); background: rgba(56, 189, 248, 0.05); }
    .drop-icon { font-size: 2.5rem; margin-bottom: 12px; }
    .drop-text { font-size: 0.95rem; color: var(--text); margin-bottom: 4px; }
    .drop-hint { font-size: 0.8rem; color: var(--text-muted); }
    input[type="file"] { display: none; }
    .preview-container { display: none; margin-top: 16px; text-align: center; }
    .preview-img { max-width: 100%; max-height: 280px; border-radius: 8px; border: 1px solid var(--border); object-fit: contain; }
    .btn { display: block; width: 100%; background: var(--accent); color: #0f172a; border: none; padding: 14px; font-size: 1rem; font-weight: 600; border-radius: 8px; cursor: pointer; transition: background 0.2s; margin-top: 18px; }
    .btn:hover { background: var(--accent-hover); }
    .btn:disabled { background: var(--border); color: var(--text-muted); cursor: not-allowed; }
    .result-section { display: none; margin-top: 24px; }
    .prediction-header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid var(--border); padding-bottom: 12px; margin-bottom: 16px; }
    .pred-class { font-size: 1.5rem; font-weight: 700; color: var(--accent); text-transform: uppercase; }
    .pred-conf { font-size: 1.25rem; font-weight: 700; color: #fff; }
    .disclaimer-banner { background: rgba(245, 158, 11, 0.1); border-left: 3px solid var(--warning); padding: 8px 12px; font-size: 0.8rem; color: #fde68a; border-radius: 4px; margin-bottom: 16px; line-height: 1.4; }
    .prob-row { margin-bottom: 12px; }
    .prob-labels { display: flex; justify-content: space-between; font-size: 0.85rem; margin-bottom: 4px; }
    .prob-name { font-weight: 500; text-transform: capitalize; }
    .prob-val { font-family: monospace; }
    .prob-bar-bg { width: 100%; height: 8px; background: var(--bar-bg); border-radius: 9999px; overflow: hidden; }
    .prob-bar-fill { height: 100%; background: var(--border); border-radius: 9999px; transition: width 0.4s ease-out; }
    .prob-bar-fill.active { background: var(--accent); }
    .meta-footer { display: flex; justify-content: space-between; font-size: 0.75rem; color: var(--text-muted); margin-top: 16px; padding-top: 12px; border-top: 1px solid var(--border); }
    .error-box { display: none; background: rgba(239, 68, 68, 0.15); border: 1px solid #ef4444; color: #fca5a5; padding: 12px; border-radius: 6px; font-size: 0.85rem; margin-top: 16px; }
    .loader { display: none; text-align: center; margin-top: 16px; color: var(--accent); font-size: 0.9rem; }
  </style>
</head>
<body>
  <div class="container">
    <header>
      <h1>Intel Image Classifier</h1>
      <p class="subtitle">Distributed TensorFlow Serving cluster on K3s Kubernetes with Cloudflare Tunnel</p>
      <span class="badge">Model: MobileNetV2 | 6 Classes</span>
    </header>

    <div class="card">
      <div class="drop-zone" id="dropZone" onclick="document.getElementById('fileInput').click()">
        <div class="drop-icon">📷</div>
        <div class="drop-text">Click or drag image here to classify</div>
        <div class="drop-hint">Supported: JPEG, PNG &bull; Max size: 5 MB</div>
      </div>
      <input type="file" id="fileInput" accept="image/jpeg,image/png">

      <div class="preview-container" id="previewContainer">
        <img id="previewImg" class="preview-img" alt="Selected Image Preview">
      </div>

      <button id="classifyBtn" class="btn" disabled onclick="classifyImage()">Classify Image</button>

      <div id="loader" class="loader">Processing inference request on cluster...</div>
      <div id="errorBox" class="error-box"></div>

      <div class="result-section" id="resultSection">
        <div class="prediction-header">
          <div>
            <div style="font-size: 0.75rem; color: var(--text-muted); text-transform: uppercase;">Predicted Class</div>
            <div class="pred-class" id="predClass">---</div>
          </div>
          <div style="text-align: right;">
            <div style="font-size: 0.75rem; color: var(--text-muted); text-transform: uppercase;">Softmax Confidence</div>
            <div class="pred-conf" id="predConf">0.0%</div>
          </div>
        </div>

        <div class="disclaimer-banner">
          ⚠️ <strong>Note:</strong> Confidence score is a normalized softmax probability distribution output, not a calibrated Bayesian confidence.
        </div>

        <div id="probabilitiesContainer"></div>

        <div class="meta-footer">
          <span id="latencySpan">TF Serving: -- ms | Gateway: -- ms</span>
          <span>Signature: serving_default</span>
        </div>
      </div>
    </div>
  </div>

  <script>
    const fileInput = document.getElementById('fileInput');
    const dropZone = document.getElementById('dropZone');
    const previewContainer = document.getElementById('previewContainer');
    const previewImg = document.getElementById('previewImg');
    const classifyBtn = document.getElementById('classifyBtn');
    const loader = document.getElementById('loader');
    const errorBox = document.getElementById('errorBox');
    const resultSection = document.getElementById('resultSection');

    let currentFile = null;

    dropZone.addEventListener('dragover', (e) => { e.preventDefault(); dropZone.classList.add('dragover'); });
    dropZone.addEventListener('dragleave', () => dropZone.classList.remove('dragover'));
    dropZone.addEventListener('drop', (e) => {
      e.preventDefault();
      dropZone.classList.remove('dragover');
      if (e.dataTransfer.files.length > 0) handleFile(e.dataTransfer.files[0]);
    });

    fileInput.addEventListener('change', (e) => {
      if (e.target.files.length > 0) handleFile(e.target.files[0]);
    });

    function handleFile(file) {
      errorBox.style.display = 'none';
      resultSection.style.display = 'none';

      if (!['image/jpeg', 'image/png'].includes(file.type)) {
        showError('Invalid file type. Only JPEG and PNG images are supported.');
        return;
      }
      if (file.size > 5 * 1024 * 1024) {
        showError('File exceeds 5 MB limit (' + (file.size / 1024 / 1024).toFixed(2) + ' MB).');
        return;
      }

      currentFile = file;
      previewImg.src = URL.createObjectURL(file);
      previewContainer.style.display = 'block';
      classifyBtn.disabled = false;
      classifyBtn.innerText = 'Classify ' + file.name;
    }

    function showError(msg) {
      errorBox.innerText = msg;
      errorBox.style.display = 'block';
    }

    async function classifyImage() {
      if (!currentFile) return;

      errorBox.style.display = 'none';
      resultSection.style.display = 'none';
      loader.style.display = 'block';
      classifyBtn.disabled = true;

      const formData = new FormData();
      formData.append('file', currentFile);

      try {
        const res = await fetch('/predict', {
          method: 'POST',
          body: formData
        });

        const data = await res.json();
        loader.style.display = 'none';
        classifyBtn.disabled = false;

        if (!res.ok) {
          showError(data.detail || data.error || 'Prediction failed with status ' + res.status);
          return;
        }

        renderResults(data);
      } catch (err) {
        loader.style.display = 'none';
        classifyBtn.disabled = false;
        showError('Network error or server unreachable. Please try again.');
      }
    }

    function renderResults(data) {
      document.getElementById('predClass').innerText = data.predicted_class;
      document.getElementById('predConf').innerText = (data.confidence * 100).toFixed(1) + '%';
      document.getElementById('latencySpan').innerText = 'TF Serving: ' + data.latency_ms.tf_serving.toFixed(1) + ' ms | Total: ' + data.latency_ms.gateway_total.toFixed(1) + ' ms';

      const container = document.getElementById('probabilitiesContainer');
      container.innerHTML = '';

      const probs = data.probabilities;
      const sortedClasses = Object.keys(probs).sort((a,b) => probs[b] - probs[a]);

      sortedClasses.forEach(cls => {
        const val = probs[cls];
        const pct = (val * 100).toFixed(2);
        const isTop = (cls === data.predicted_class);

        const row = document.createElement('div');
        row.className = 'prob-row';
        row.innerHTML = `
          <div class="prob-labels">
            <span class="prob-name" style="${isTop ? 'font-weight:700; color:var(--accent);' : ''}">${cls}</span>
            <span class="prob-val">${pct}%</span>
          </div>
          <div class="prob-bar-bg">
            <div class="prob-bar-fill ${isTop ? 'active' : ''}" style="width: ${pct}%"></div>
          </div>
        `;
        container.appendChild(row);
      });

      resultSection.style.display = 'block';
    }
  </script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------
@app.get("/", response_class=HTMLResponse)
async def get_index():
    """Serves the interactive web interface."""
    return HTMLResponse(content=INDEX_HTML)

@app.get("/healthz")
async def health_check():
    """Liveness & readiness probe checking backend TF Serving connectivity."""
    # Probe TF Serving status endpoint
    base_url = TF_SERVING_URL.replace(":predict", "")
    try:
        async with httpx.AsyncClient(timeout=3.0) as client:
            resp = await client.get(base_url)
            if resp.status_code == 200 and '"state": "AVAILABLE"' in resp.text:
                return {"status": "ok", "tf_serving": "healthy", "model_version": "1"}
            return JSONResponse(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                content={"status": "degraded", "tf_serving": "model unavailable"},
            )
    except Exception as e:
        logger.warning(f"Healthz probe failed to reach TF Serving at {base_url}: {e}")
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "degraded", "tf_serving": "unreachable"},
        )

@app.post("/predict")
async def predict_endpoint(request: Request, file: UploadFile = File(...)):
    """Validates uploaded image and forwards base64 payload to TF Serving."""
    t_start = time.perf_counter()

    # 1. Rate Limiting Check
    check_rate_limit(request)

    # 2. Strict Content-Length Check (if provided by client header)
    content_length = request.headers.get("content-length")
    if content_length and int(content_length) > MAX_FILE_SIZE_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Upload exceeds maximum allowed size of 5 MB.",
        )

    # 3. Read image bytes with strict chunked limit
    raw_bytes = bytearray()
    chunk_size = 65536
    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        raw_bytes.extend(chunk)
        if len(raw_bytes) > MAX_FILE_SIZE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of 5 MB.",
            )

    if len(raw_bytes) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    # 4. Strict Image Format & Integrity Validation via Pillow
    try:
        img_stream = io.BytesIO(raw_bytes)
        with Image.open(img_stream) as img:
            format_name = img.format
            if format_name not in ["JPEG", "PNG"]:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"Unsupported image format ({format_name}). Only JPEG and PNG are allowed.",
                )
            img.verify()
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Pillow image validation failed: {e}")
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or corrupted image file.",
        )

    # 5. Base64 Encode for serving_default signature
    b64_str = base64.b64encode(raw_bytes).decode("utf-8")
    tf_payload = {
        "signature_name": "serving_default",
        "instances": [{"b64": b64_str}],
    }

    # 6. Dispatch to TF Serving via HTTP POST
    t_tf_start = time.perf_counter()
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            tf_response = await client.post(TF_SERVING_URL, json=tf_payload)
    except httpx.TimeoutException:
        logger.error(f"Timeout contacting TF Serving at {TF_SERVING_URL}")
        raise HTTPException(
            status_code=status.HTTP_504_GATEWAY_TIMEOUT,
            detail="Inference backend timed out.",
        )
    except Exception as e:
        logger.error(f"Error contacting TF Serving at {TF_SERVING_URL}: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Unable to reach inference backend.",
        )

    t_tf_end = time.perf_counter()
    tf_latency_ms = (t_tf_end - t_tf_start) * 1000.0

    if tf_response.status_code != 200:
        logger.error(f"TF Serving error ({tf_response.status_code}): {tf_response.text}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Inference backend returned an error.",
        )

    # 7. Parse Prediction Outputs
    try:
        resp_json = tf_response.json()
        predictions = resp_json.get("predictions", [])
        if not predictions:
            raise ValueError("No predictions returned from backend")

        probs = predictions[0]  # Array of 6 floats
        if len(probs) != len(CLASS_NAMES):
            raise ValueError(f"Expected {len(CLASS_NAMES)} class scores, got {len(probs)}")

        top_idx = max(range(len(probs)), key=lambda i: probs[i])
        confidence = float(probs[top_idx])
        predicted_class = CLASS_NAMES[top_idx]

        probabilities_dict = {
            cls: round(float(p), 4) for cls, p in zip(CLASS_NAMES, probs)
        }
    except Exception as e:
        logger.error(f"Error parsing TF Serving response: {e}")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Failed to parse inference results from backend.",
        )

    gateway_total_ms = (time.perf_counter() - t_start) * 1000.0

    return {
        "predicted_class": predicted_class,
        "confidence": round(confidence, 4),
        "probabilities": probabilities_dict,
        "latency_ms": {
            "tf_serving": round(tf_latency_ms, 2),
            "gateway_total": round(gateway_total_ms, 2),
        },
        "disclaimer": "Confidence is a softmax score, not a calibrated probability.",
    }
