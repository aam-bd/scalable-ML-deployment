"""Client inference test script for TensorFlow Serving REST API.

Accepts an image path, sends base64 (serving_default) or float tensor (serving_tensor)
to the model endpoint, and outputs predicted class, confidence, and all probabilities.
"""

import argparse
import base64
import json
import time
import numpy as np
import requests
from PIL import Image


def predict_image(image_path: str, endpoint: str, signature: str = "serving_default", class_names_path: str = "artifacts/class_names.json"):
    with open(class_names_path, "r", encoding="utf-8") as f:
        class_names = json.load(f)

    predict_url = f"{endpoint.rstrip('/')}:predict"

    t0 = time.perf_counter()

    if signature == "serving_default":
        # Read raw image bytes and base64 encode
        with open(image_path, "rb") as f:
            raw_bytes = f.read()
        b64_str = base64.b64encode(raw_bytes).decode("utf-8")
        payload = {
            "signature_name": "serving_default",
            "instances": [{"b64": b64_str}],
        }
    elif signature == "serving_tensor":
        # Load, resize, convert to float32 [0.0, 255.0]
        img = Image.open(image_path).convert("RGB")
        img = img.resize((160, 160), Image.Resampling.BILINEAR)
        arr = np.array(img, dtype=np.float32)
        payload = {
            "signature_name": "serving_tensor",
            "instances": [arr.tolist()],
        }
    else:
        raise ValueError(f"Unknown signature: {signature}")

    res = requests.post(predict_url, json=payload, timeout=10.0)
    latency_ms = (time.perf_counter() - t0) * 1000.0

    if res.status_code != 200:
        print(f"Error ({res.status_code}): {res.text}")
        return None

    res_json = res.json()
    predictions = res_json.get("predictions", [])[0]
    pred_idx = int(np.argmax(predictions))
    top_class = class_names[pred_idx]
    confidence = float(predictions[pred_idx])

    print("=" * 60)
    print(f"INFERENCE RESULT ({signature})")
    print("=" * 60)
    print(f"Image:               {image_path}")
    print(f"Predicted Class:     {top_class.upper()}")
    print(f"Softmax Confidence:  {confidence * 100.0:.2f}% (uncalibrated score)")
    print(f"Round-Trip Latency:  {latency_ms:.2f} ms")
    print("-" * 60)
    print("Probability Distribution:")
    for idx, (cls_name, prob) in enumerate(zip(class_names, predictions)):
        bar = "█" * int(prob * 30)
        marker = " <--" if idx == pred_idx else ""
        print(f"  [{cls_name:10s}]: {prob * 100.0:6.2f}% | {bar:<30s}{marker}")
    print("=" * 60)

    return {
        "class": top_class,
        "confidence": confidence,
        "probabilities": {cls: float(p) for cls, p in zip(class_names, predictions)},
        "latency_ms": latency_ms,
    }


def main():
    parser = argparse.ArgumentParser(description="TF Serving Client Test")
    parser.add_argument("--image", required=True, help="Path to input image file")
    parser.add_argument("--endpoint", default="http://localhost:8501/v1/models/classifier", help="REST model endpoint")
    parser.add_argument("--signature", default="serving_default", choices=["serving_default", "serving_tensor"])
    parser.add_argument("--class-names", default="artifacts/class_names.json", help="Path to class_names.json")
    args = parser.parse_args()

    predict_image(args.image, args.endpoint, args.signature, args.class_names)


if __name__ == "__main__":
    main()
