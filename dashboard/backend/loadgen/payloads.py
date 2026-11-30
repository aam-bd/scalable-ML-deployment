"""Pre-cached TensorFlow Serving payload pool (balanced, per-class, and custom upload)."""

import base64
import glob
import io
import json
import os
import random
import threading
from dataclasses import dataclass
from typing import Dict, List, Optional

import numpy as np
from PIL import Image

SCENE_CLASSES = ["buildings", "forest", "glacier", "mountain", "sea", "street"]


def _make_fallback_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (24, 58, 94)).save(buf, format="JPEG", quality=85)
    return buf.getvalue()


@dataclass(frozen=True)
class PayloadSample:
    sample_id: str
    filename: str
    true_class: str
    default_json_bytes: bytes
    tensor_json_bytes: bytes
    thumb_data_uri: str


def _encode_sample_from_bytes(sample_id: str, filename: str, true_class: str, raw_bytes: bytes) -> PayloadSample:
    b64_str = base64.b64encode(raw_bytes).decode("ascii")
    default_bytes = json.dumps(
        {"signature_name": "serving_default", "instances": [{"b64": b64_str}]}
    ).encode("utf-8")

    img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
    resized = img.resize((160, 160), Image.Resampling.BILINEAR)
    arr = np.array(resized, dtype=np.float32)
    tensor_bytes = json.dumps(
        {"signature_name": "serving_tensor", "instances": [arr.tolist()]}
    ).encode("utf-8")

    thumb = img.copy()
    thumb.thumbnail((56, 56), Image.Resampling.BILINEAR)
    buf = io.BytesIO()
    thumb.save(buf, format="JPEG", quality=70)
    thumb_uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")

    return PayloadSample(
        sample_id=sample_id,
        filename=filename,
        true_class=true_class,
        default_json_bytes=default_bytes,
        tensor_json_bytes=tensor_bytes,
        thumb_data_uri=thumb_uri,
    )


class PayloadPool:
    """Thread-safe pool of pre-serialized serving_default and serving_tensor payloads."""

    def __init__(self, payloads_dir: str):
        self.payloads_dir = payloads_dir
        self._lock = threading.Lock()
        self.samples: List[PayloadSample] = []
        self.by_class: Dict[str, List[PayloadSample]] = {c: [] for c in SCENE_CLASSES}
        self.custom_sample: Optional[PayloadSample] = None
        self._load_disk_samples()

    def _load_disk_samples(self) -> None:
        paths = []
        if self.payloads_dir and os.path.isdir(self.payloads_dir):
            paths = sorted(
                glob.glob(os.path.join(self.payloads_dir, "*.jpg"))
                + glob.glob(os.path.join(self.payloads_dir, "*.png"))
            )

        if not paths:
            fallback = _encode_sample_from_bytes(
                "fallback_0", "fallback_64x64.jpg", "unknown", _make_fallback_jpeg_bytes()
            )
            self.samples.append(fallback)
            return

        for idx, p in enumerate(paths):
            fname = os.path.basename(p)
            prefix = fname.split("_")[0].lower()
            true_cls = prefix if prefix in SCENE_CLASSES else "unknown"
            with open(p, "rb") as f:
                raw_bytes = f.read()
            sample = _encode_sample_from_bytes(f"disk_{idx}", fname, true_cls, raw_bytes)
            self.samples.append(sample)
            if true_cls in self.by_class:
                self.by_class[true_cls].append(sample)

    def set_custom_image(self, raw_bytes: bytes, filename: str) -> Dict[str, str]:
        if len(raw_bytes) > 5 * 1024 * 1024:
            raise ValueError("Uploaded image exceeds 5 MB size cap")
        safe_name = os.path.basename(filename or "custom_upload.jpg")[:80]
        # Re-encode uploaded image cleanly as JPEG to standardize serving_default bytes
        img = Image.open(io.BytesIO(raw_bytes)).convert("RGB")
        norm_buf = io.BytesIO()
        img.save(norm_buf, format="JPEG", quality=90)
        sample = _encode_sample_from_bytes("custom_upload", safe_name, "custom", norm_buf.getvalue())
        with self._lock:
            self.custom_sample = sample
        return {
            "filename": sample.filename,
            "thumb_data_uri": sample.thumb_data_uri,
        }

    def get_summary(self) -> Dict:
        with self._lock:
            custom_info = (
                {
                    "filename": self.custom_sample.filename,
                    "thumb_data_uri": self.custom_sample.thumb_data_uri,
                }
                if self.custom_sample
                else None
            )
        return {
            "total_samples": len(self.samples),
            "classes": {c: len(v) for c, v in self.by_class.items()},
            "has_custom": custom_info is not None,
            "custom": custom_info,
        }

    def pick(self, class_filter: str) -> PayloadSample:
        with self._lock:
            if class_filter == "custom":
                if self.custom_sample is None:
                    raise ValueError("No custom image uploaded")
                return self.custom_sample
            if class_filter in self.by_class and self.by_class[class_filter]:
                return random.choice(self.by_class[class_filter])
            return random.choice(self.samples)
