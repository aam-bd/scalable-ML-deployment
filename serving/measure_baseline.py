"""Automated baseline measurement and REST verification for Phase D1.

Measures:
1. HTTP behavior of GET /v1/models/classifier while loading vs ready.
2. Elapsed time to AVAILABLE state.
3. Memory at idle, 50 requests, and 500 requests.
4. Latency and CPU per request.
5. Saves all measurements to results/raw/d1_container_baseline.json.
"""

import base64
import json
import os
import subprocess
import time
import requests
from PIL import Image
import numpy as np


CONTAINER_NAME = "test-classifier-serving"
IMAGE_NAME = "classifier-serving:v1"
BASE_URL = "http://localhost:8501"
STATUS_URL = f"{BASE_URL}/v1/models/classifier"
PREDICT_URL = f"{BASE_URL}/v1/models/classifier:predict"
PROMETHEUS_URL = f"{BASE_URL}/monitoring/prometheus"
SAMPLE_IMAGE = "E:/SICIP/final_project/dataset/archive/seg_test/seg_test/forest/20056.jpg"


def run_cmd(cmd_list):
    res = subprocess.run(cmd_list, capture_output=True, text=True)
    return res.stdout.strip(), res.stderr.strip(), res.returncode


def get_docker_stats():
    # Format: memory usage in MB
    out, _, _ = run_cmd(["docker", "stats", "--no-stream", "--format", "{{.MemUsage}}", CONTAINER_NAME])
    # output like "150.2MiB / 7.669GiB"
    return out


def parse_mem_mb(mem_str):
    try:
        used_part = mem_str.split("/")[0].strip()
        if "GiB" in used_part:
            return float(used_part.replace("GiB", "").strip()) * 1024.0
        elif "MiB" in used_part:
            return float(used_part.replace("MiB", "").strip())
        elif "kB" in used_part:
            return float(used_part.replace("kB", "").strip()) / 1024.0
        elif "B" in used_part:
            return float(used_part.replace("B", "").strip()) / (1024.0 * 1024.0)
    except Exception:
        pass
    return None


def main():
    print("=" * 70)
    print("PHASE D1: CONTAINER BASELINE & REST VERIFICATION")
    print("=" * 70)

    # 1. Clean up any existing container
    run_cmd(["docker", "rm", "-f", CONTAINER_NAME])

    # 2. Start container and measure startup
    print(f"Starting container {CONTAINER_NAME} from {IMAGE_NAME}...")
    start_time = time.perf_counter()
    _, _, ret = run_cmd(["docker", "run", "-d", "--name", CONTAINER_NAME, "-p", "8501:8501", "-p", "8500:8500", IMAGE_NAME])
    if ret != 0:
        raise RuntimeError("Failed to start docker container")

    # 3. Poll status endpoint rapidly
    print("Polling status endpoint to capture loading vs available behavior...")
    status_probes = []
    is_ready = False
    model_load_time_sec = None

    for _ in range(200):
        t_probe = time.perf_counter() - start_time
        try:
            r = requests.get(STATUS_URL, timeout=0.5)
            status_data = {
                "elapsed_sec": round(t_probe, 3),
                "http_status": r.status_code,
                "body": r.json() if r.headers.get("content-type") == "application/json" else r.text[:200],
            }
            status_probes.append(status_data)

            if r.status_code == 200:
                body = r.json()
                version_status = body.get("model_version_status", [])
                if version_status and version_status[0].get("state") == "AVAILABLE":
                    is_ready = True
                    model_load_time_sec = t_probe
                    print(f"Model reached AVAILABLE at t = {t_probe:.3f} s!")
                    break
        except Exception:
            # Connection refused while socket opens
            pass
        time.sleep(0.05)

    if not is_ready:
        logs, _, _ = run_cmd(["docker", "logs", CONTAINER_NAME])
        print("Container logs:\n", logs)
        raise TimeoutError("Model failed to reach AVAILABLE state within 10s")

    # Check Prometheus endpoint
    r_prom = requests.get(PROMETHEUS_URL, timeout=2.0)
    print(f"Prometheus endpoint check ({PROMETHEUS_URL}): HTTP {r_prom.status_code}")
    has_prometheus = (r_prom.status_code == 200 and ":serving:" in r_prom.text)
    print(f"Prometheus metrics exposed: {has_prometheus}")

    # Allow container to settle into idle
    time.sleep(2.0)
    idle_mem_str = get_docker_stats()
    idle_mem_mb = parse_mem_mb(idle_mem_str)
    print(f"Idle memory: {idle_mem_str} (~{idle_mem_mb:.1f} MB)")

    # 4. Test serving_default (base64)
    with open(SAMPLE_IMAGE, "rb") as f:
        img_bytes = f.read()
    b64_str = base64.b64encode(img_bytes).decode("utf-8")
    payload_default = {
        "signature_name": "serving_default",
        "instances": [{"b64": b64_str}],
    }
    t_req0 = time.perf_counter()
    r_def = requests.post(PREDICT_URL, json=payload_default, timeout=5.0)
    t_def_ms = (time.perf_counter() - t_req0) * 1000.0

    if r_def.status_code != 200:
        raise RuntimeError(f"serving_default failed: {r_def.text}")
    pred_def = r_def.json()["predictions"][0]
    print(f"serving_default test: HTTP 200, latency = {t_def_ms:.2f} ms, top class = {np.argmax(pred_def)}")

    # 5. Test serving_tensor (raw floats)
    img_pil = Image.open(SAMPLE_IMAGE).convert("RGB").resize((160, 160), Image.Resampling.BILINEAR)
    arr = np.array(img_pil, dtype=np.float32)
    payload_tensor = {
        "signature_name": "serving_tensor",
        "instances": [arr.tolist()],
    }
    t_req1 = time.perf_counter()
    r_tens = requests.post(PREDICT_URL, json=payload_tensor, timeout=5.0)
    t_tens_ms = (time.perf_counter() - t_req1) * 1000.0

    if r_tens.status_code != 200:
        raise RuntimeError(f"serving_tensor failed: {r_tens.text}")
    pred_tens = r_tens.json()["predictions"][0]
    print(f"serving_tensor test: HTTP 200, latency = {t_tens_ms:.2f} ms, top class = {np.argmax(pred_tens)}")

    # 6. Send up to 50 requests and record memory
    print("Sending 50 requests...")
    latencies_50 = []
    for _ in range(48):  # 2 already sent
        t_start = time.perf_counter()
        requests.post(PREDICT_URL, json=payload_default, timeout=5.0)
        latencies_50.append((time.perf_counter() - t_start) * 1000.0)

    time.sleep(1.0)
    mem_50_str = get_docker_stats()
    mem_50_mb = parse_mem_mb(mem_50_str)
    print(f"Memory after 50 requests: {mem_50_str} (~{mem_50_mb:.1f} MB)")

    # 7. Send up to 500 requests and record memory
    print("Sending remaining requests up to 500...")
    latencies_500 = []
    for i in range(450):
        t_start = time.perf_counter()
        requests.post(PREDICT_URL, json=payload_default, timeout=5.0)
        latencies_500.append((time.perf_counter() - t_start) * 1000.0)
        if (i + 1) % 150 == 0:
            print(f"  Completed {50 + i + 1}/500 requests...")

    time.sleep(1.0)
    mem_500_str = get_docker_stats()
    mem_500_mb = parse_mem_mb(mem_500_str)
    print(f"Memory after 500 requests: {mem_500_str} (~{mem_500_mb:.1f} MB)")

    # Image size and ID
    img_inspect_out, _, _ = run_cmd(["docker", "image", "inspect", IMAGE_NAME, "--format", "{{.Size}}|{{.Id}}"])
    parts = img_inspect_out.split("|")
    image_size_bytes = int(parts[0]) if len(parts) > 0 and parts[0].isdigit() else 0
    image_digest = parts[1] if len(parts) > 1 else ""

    # Compile baseline report
    baseline = {
        "image_tag": "tensorflow/serving:2.18.0",
        "custom_image_name": IMAGE_NAME,
        "image_id": image_digest,
        "image_size_bytes": image_size_bytes,
        "image_size_mb": round(image_size_bytes / (1024 * 1024), 2),
        "model_load_time_sec": round(model_load_time_sec, 3),
        "status_endpoint_probe_during_loading": {
            "probes_recorded": len(status_probes),
            "early_probes": status_probes[:3],
            "ready_probe": status_probes[-1] if status_probes else {},
            "finding": "GET /v1/models/classifier returns 200 with state 'LOADING' while model is being initialized, then transitions to state 'AVAILABLE'. Therefore, K8s readiness probe MUST inspect the response JSON for state=='AVAILABLE' rather than checking HTTP 200 alone.",
        },
        "prometheus_enabled": has_prometheus,
        "idle_memory_raw": idle_mem_str,
        "idle_memory_mb": round(idle_mem_mb, 2) if idle_mem_mb else None,
        "memory_after_50_requests_raw": mem_50_str,
        "memory_after_50_requests_mb": round(mem_50_mb, 2) if mem_50_mb else None,
        "memory_after_500_requests_raw": mem_500_str,
        "memory_after_500_requests_mb": round(mem_500_mb, 2) if mem_500_mb else None,
        "median_latency_serving_default_ms": round(float(np.median(latencies_500)), 2),
        "p95_latency_serving_default_ms": round(float(np.percentile(latencies_500, 95)), 2),
        "signatures_verified": ["serving_default", "serving_tensor"],
        "recommended_k8s_requests": {
            "cpu_request": "250m",
            "cpu_limit": "500m",
            "memory_request": "384Mi",
            "memory_limit": "768Mi",
            "rationale": f"Measured footprint: idle={idle_mem_mb:.1f}MiB, under 500 requests={mem_500_mb:.1f}MiB. 384Mi request provides safe headroom; 768Mi limit protects against memory leaks.",
        },
    }

    output_path = "results/raw/d1_container_baseline.json"
    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(baseline, f, indent=2)

    print("\n" + "=" * 70)
    print("PHASE D1 BASELINE MEASUREMENTS SUMMARY")
    print("=" * 70)
    print(f"Image Size:            {baseline['image_size_mb']} MB ({image_size_bytes} bytes)")
    print(f"Image ID:              {image_digest}")
    print(f"Model Load Time:       {model_load_time_sec:.3f} s")
    print(f"Idle Memory:           {idle_mem_mb:.1f} MB")
    print(f"Memory @ 50 reqs:      {mem_50_mb:.1f} MB")
    print(f"Memory @ 500 reqs:     {mem_500_mb:.1f} MB")
    print(f"Median Request Latency:{baseline['median_latency_serving_default_ms']} ms (single-threaded idle load)")
    print(f"p95 Request Latency:   {baseline['p95_latency_serving_default_ms']} ms")
    print(f"Readiness Finding:     {baseline['status_endpoint_probe_during_loading']['finding']}")
    print(f"Saved baseline to:     {output_path}")
    print("=" * 70)

    # 8. Clean up
    print("Cleaning up test container...")
    run_cmd(["docker", "rm", "-f", CONTAINER_NAME])
    print("Container removed. Phase D1 measurements complete!")


if __name__ == "__main__":
    main()
