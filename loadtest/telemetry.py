"""Kubernetes cluster telemetry poller for load tests.

Every 5 seconds records:
- UTC Unix epoch timestamp (for alignment with Locust request metrics)
- Ready and desired replicas from Deployment
- Current and target CPU % from HPA
- Per-pod CPU (m) and Memory (Mi) from metrics-server
"""

import argparse
import csv
import json
import os
import subprocess
import time


def get_cmd_output(cmd_list):
    try:
        res = subprocess.run(cmd_list, capture_output=True, text=True, timeout=10)
        return res.stdout.strip()
    except Exception:
        return ""


def poll_telemetry_snapshot():
    now_epoch = time.time()
    now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_epoch))

    # 1. Deployment status
    ready_replicas = 0
    desired_replicas = 0
    deploy_json_str = get_cmd_output(["kubectl", "get", "deployment", "classifier-deployment", "-o", "json"])
    if deploy_json_str:
        try:
            d_data = json.loads(deploy_json_str)
            desired_replicas = d_data.get("spec", {}).get("replicas", 0)
            ready_replicas = d_data.get("status", {}).get("readyReplicas", 0)
        except Exception:
            pass

    # 2. HPA status
    hpa_cpu_pct = None
    hpa_target_pct = None
    hpa_json_str = get_cmd_output(["kubectl", "get", "hpa", "classifier-hpa", "-o", "json"])
    if hpa_json_str:
        try:
            h_data = json.loads(hpa_json_str)
            # Target
            metrics = h_data.get("spec", {}).get("metrics", [])
            for m in metrics:
                if m.get("type") == "Resource" and m.get("resource", {}).get("name") == "cpu":
                    hpa_target_pct = m.get("resource", {}).get("target", {}).get("averageUtilization")
            # Current
            curr_metrics = h_data.get("status", {}).get("currentMetrics", [])
            for cm in curr_metrics:
                if cm.get("type") == "Resource" and cm.get("resource", {}).get("name") == "cpu":
                    hpa_cpu_pct = cm.get("resource", {}).get("current", {}).get("averageUtilization")
        except Exception:
            pass

    # 3. Per-pod metrics from kubectl top pods
    pod_metrics = []
    top_pods_out = get_cmd_output(["kubectl", "top", "pods", "-l", "app=classifier-serving", "--no-headers"])
    if top_pods_out:
        for line in top_pods_out.splitlines():
            parts = line.split()
            if len(parts) >= 3:
                p_name = parts[0]
                p_cpu = parts[1]  # e.g. "120m"
                p_mem = parts[2]  # e.g. "250Mi"
                pod_metrics.append((p_name, p_cpu, p_mem))

    records = []
    if pod_metrics:
        for p_name, p_cpu, p_mem in pod_metrics:
            records.append({
                "timestamp_epoch": round(now_epoch, 3),
                "timestamp_iso": now_iso,
                "ready_replicas": ready_replicas,
                "desired_replicas": desired_replicas,
                "hpa_current_cpu_pct": hpa_cpu_pct if hpa_cpu_pct is not None else "",
                "hpa_target_cpu_pct": hpa_target_pct if hpa_target_pct is not None else "",
                "pod_name": p_name,
                "pod_cpu": p_cpu,
                "pod_mem": p_mem,
            })
    else:
        records.append({
            "timestamp_epoch": round(now_epoch, 3),
            "timestamp_iso": now_iso,
            "ready_replicas": ready_replicas,
            "desired_replicas": desired_replicas,
            "hpa_current_cpu_pct": hpa_cpu_pct if hpa_cpu_pct is not None else "",
            "hpa_target_cpu_pct": hpa_target_pct if hpa_target_pct is not None else "",
            "pod_name": "none",
            "pod_cpu": "",
            "pod_mem": "",
        })

    return records


def run_poller(output_file: str, interval: float = 5.0, duration: float = None):
    os.makedirs(os.path.dirname(os.path.abspath(output_file)), exist_ok=True)
    fieldnames = [
        "timestamp_epoch", "timestamp_iso", "ready_replicas", "desired_replicas",
        "hpa_current_cpu_pct", "hpa_target_cpu_pct", "pod_name", "pod_cpu", "pod_mem"
    ]

    write_header = not os.path.exists(output_file) or os.path.getsize(output_file) == 0

    with open(output_file, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        if write_header:
            writer.writeheader()
            f.flush()

        t_start = time.time()
        try:
            while True:
                records = poll_telemetry_snapshot()
                for r in records:
                    writer.writerow(r)
                f.flush()

                if duration and (time.time() - t_start >= duration):
                    break

                time.sleep(interval)
        except KeyboardInterrupt:
            pass


def main():
    parser = argparse.ArgumentParser(description="Kubernetes Telemetry Poller")
    parser.add_argument("--output", default="scratch/telemetry.csv", help="Path to output CSV")
    parser.add_argument("--interval", type=float, default=5.0, help="Sampling interval in seconds")
    parser.add_argument("--duration", type=float, default=None, help="Total duration to run in seconds")
    args = parser.parse_args()

    run_poller(args.output, args.interval, args.duration)


if __name__ == "__main__":
    main()
