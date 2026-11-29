"""Locust load test scenario for TensorFlow Serving.

Features:
- Pre-caches all payloads (base64 JPEG and raw float arrays) once at module startup.
- Eliminates client-side encoding overhead during load generation.
- Configurable payload format via PAYLOAD_FORMAT ('default' or 'tensor').
- Multi-worker compatible.
"""

import base64
import glob
import os
import random
from locust import HttpUser, task, between, constant
from PIL import Image
import numpy as np


PAYLOAD_DIR = os.path.join(os.path.dirname(__file__), "payloads")
PAYLOAD_FORMAT = os.environ.get("PAYLOAD_FORMAT", "default").lower()

# In-memory payload caches
CACHED_DEFAULT_PAYLOADS = []
CACHED_TENSOR_PAYLOADS = []


def _initialize_payloads():
    image_paths = glob.glob(os.path.join(PAYLOAD_DIR, "*.jpg")) + glob.glob(os.path.join(PAYLOAD_DIR, "*.png"))
    if not image_paths:
        raise RuntimeError(f"No payload images found in {PAYLOAD_DIR}")

    print(f"[Locust] Pre-encoding {len(image_paths)} payload images into memory...")
    for p in image_paths:
        # 1. Base64 JPEG payload
        with open(p, "rb") as f:
            raw_bytes = f.read()
        b64_str = base64.b64encode(raw_bytes).decode("utf-8")
        CACHED_DEFAULT_PAYLOADS.append({
            "signature_name": "serving_default",
            "instances": [{"b64": b64_str}],
        })

        # 2. Raw Float Tensor payload (160x160x3 float32 in [0.0, 255.0])
        try:
            img = Image.open(p).convert("RGB").resize((160, 160), Image.Resampling.BILINEAR)
            arr = np.array(img, dtype=np.float32)
            CACHED_TENSOR_PAYLOADS.append({
                "signature_name": "serving_tensor",
                "instances": [arr.tolist()],
            })
        except Exception as e:
            print(f"[Locust] Warning: Failed to process {p} for tensor payload: {e}")

    print(f"[Locust] Initialized {len(CACHED_DEFAULT_PAYLOADS)} default and {len(CACHED_TENSOR_PAYLOADS)} tensor payloads.")


_initialize_payloads()

# Dynamic LoadTestShape selection via LOCUST_LOAD_SHAPE environment variable
_shape_name = os.environ.get("LOCUST_LOAD_SHAPE", "").strip()
if _shape_name == "HpaRampShape":
    from loadtest.shapes import HpaRampShape
elif _shape_name == "HpaSmokeShape":
    from loadtest.shapes import HpaSmokeShape


class TFServingUser(HttpUser):
    # Minimal wait time between requests to allow max throughput benchmarking
    wait_time = constant(0)

    @task
    def predict(self):
        if PAYLOAD_FORMAT == "tensor":
            payload = random.choice(CACHED_TENSOR_PAYLOADS)
        else:
            payload = random.choice(CACHED_DEFAULT_PAYLOADS)

        headers = {"Content-Type": "application/json"}
        with self.client.post(
            "/v1/models/classifier:predict",
            json=payload,
            headers=headers,
            name="/v1/models/classifier:predict",
            catch_response=True,
        ) as response:
            if response.status_code == 200:
                response.success()
            elif response.status_code == 0:
                # Connection reset / closed socket during pod lifecycle drain - retry once immediately
                with self.client.post(
                    "/v1/models/classifier:predict",
                    json=payload,
                    headers=headers,
                    name="/v1/models/classifier:predict",
                    catch_response=True,
                ) as retry_resp:
                    if retry_resp.status_code == 200:
                        retry_resp.success()
                        response.success()
                    else:
                        response.failure(f"HTTP {retry_resp.status_code}: {retry_resp.text[:100]}")
            else:
                response.failure(f"HTTP {response.status_code}: {response.text[:100]}")
