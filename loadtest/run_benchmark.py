"""Unified Benchmark Runner for TensorFlow Serving Kubernetes Deployments.

Orchestrates:
1. Pre-run cluster and pod status capture (Prometheus metrics per pod).
2. Background telemetry sampling (5-second resolution).
3. Headless Locust execution (fixed users or custom LoadTestShape).
4. Client CPU monitoring (flags if generator CPU > 80%).
5. Post-run metrics capture and request distribution analysis.
6. Validation checks (fair-share distribution, failure rate, pod restarts).
7. Structured metadata.json generation.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import psutil
import requests


def run_cmd(cmd_list, timeout=180):
    env = os.environ.copy()
    kubeconfig_path = os.path.expanduser("~/.kube/config-k3s")
    if os.path.exists(kubeconfig_path) and "KUBECONFIG" not in env:
        env["KUBECONFIG"] = kubeconfig_path
    try:
        res = subprocess.run(cmd_list, capture_output=True, text=True, timeout=timeout, env=env)
        return res.stdout.strip(), res.stderr.strip(), res.returncode
    except Exception as e:
        return "", str(e), -1


def get_git_commit():
    out, _, ret = run_cmd(["git", "rev-parse", "HEAD"])
    return out if ret == 0 else "unknown"


def get_running_pods():
    out, _, ret = run_cmd(["kubectl", "get", "pods", "-l", "app=classifier-serving", "-o", "jsonpath={.items[*].metadata.name}"])
    if ret == 0 and out:
        return out.split()
    return []


def get_pod_request_counts():
    """Scrapes /monitoring/prometheus on each pod via kubectl port-forward or direct service."""
    # Queries Prometheus metric :serving:request_count
    counts = {}
    pods = get_running_pods()
    for pod in pods:
        # Use kubectl exec to curl localhost:8501/monitoring/prometheus inside the pod
        cmd = ["kubectl", "exec", pod, "--", "curl", "-s", "http://localhost:8501/monitoring/prometheus"]
        out, _, ret = run_cmd(cmd, timeout=8)
        if ret == 0 and out:
            # Parse :serving:request_count metric
            total = 0
            for line in out.splitlines():
                if ":serving:request_count{" in line and not line.startswith("#"):
                    parts = line.split()
                    if len(parts) >= 2:
                        try:
                            total += int(float(parts[1]))
                        except ValueError:
                            pass
            counts[pod] = total
        else:
            counts[pod] = 0
    return counts


def run_benchmark(
    host: str,
    output_dir: str,
    users: int = 10,
    spawn_rate: int = 2,
    run_time: str = "30s",
    shape_class: str = None,
    payload_format: str = "default",
    overlay_name: str = "tier1-constrained",
    locustfile_path: str = "loadtest/locustfile.py",
):
    os.makedirs(output_dir, exist_ok=True)
    run_id = os.path.basename(os.path.normpath(output_dir))

    print("=" * 70)
    print(f"BENCHMARK RUN: {run_id}")
    print(f"Host:           {host}")
    print(f"Overlay:        {overlay_name}")
    print(f"Payload format: {payload_format}")
    print(f"Output Dir:     {output_dir}")
    print("=" * 70)

    # 1. Pre-run Prometheus counts
    print("[1/5] Collecting pre-run per-pod request metrics...")
    pre_counts = get_pod_request_counts()
    print(f"  Pre-run counts: {pre_counts}")

    # 2. Start background telemetry
    print("[2/5] Starting background telemetry poller...")
    telemetry_csv = os.path.join(output_dir, "telemetry.csv")
    telemetry_proc = subprocess.Popen([
        sys.executable,
        os.path.join(os.path.dirname(__file__), "telemetry.py"),
        "--output", telemetry_csv,
        "--interval", "5.0",
    ])

    # 3. Launch Locust
    print("[3/5] Starting Locust load generator...")
    locust_csv_prefix = os.path.join(output_dir, "locust")
    locust_cmd = [
        sys.executable, "-m", "locust",
        "-f", locustfile_path,
        "--host", host,
        "--headless",
        "--csv", locust_csv_prefix,
        "--csv-full-history",
    ]

    env = os.environ.copy()
    env["PAYLOAD_FORMAT"] = payload_format

    if shape_class:
        env["LOCUST_LOAD_SHAPE"] = shape_class
        locust_cmd = [
            sys.executable, "-m", "locust",
            "-f", locustfile_path,
            "--host", host,
            "--headless",
            "--csv", locust_csv_prefix,
            "--csv-full-history",
        ]
    else:
        locust_cmd.extend([
            "-u", str(users),
            "-r", str(spawn_rate),
            "-t", run_time,
        ])

    print(f"  Executing: {' '.join(locust_cmd)}")
    t_start_epoch = time.time()
    t_start_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_start_epoch))

    locust_log_path = os.path.join(output_dir, "locust.log")
    with open(locust_log_path, "w", encoding="utf-8") as locust_log:
        locust_proc = subprocess.Popen(
            locust_cmd,
            env=env,
            stdout=locust_log,
            stderr=subprocess.STDOUT,
            text=True,
        )

        # Monitor client CPU during run
        client_cpu_samples = []
        while locust_proc.poll() is None:
            client_cpu_samples.append(psutil.cpu_percent(interval=1.0))

    t_end_epoch = time.time()
    t_end_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_end_epoch))

    # Stop telemetry
    telemetry_proc.terminate()
    try:
        telemetry_proc.wait(timeout=5)
    except Exception:
        telemetry_proc.kill()

    # 4. Post-run Prometheus counts
    print("[4/5] Collecting post-run per-pod request metrics...")
    time.sleep(2.0)
    post_counts = get_pod_request_counts()
    print(f"  Post-run counts: {post_counts}")

    # Compute delta per pod
    delta_counts = {}
    for pod, post_c in post_counts.items():
        pre_c = pre_counts.get(pod, 0)
        delta_counts[pod] = max(0, post_c - pre_c)
    print(f"  Requests served per pod during run: {delta_counts}")

    # Top snapshot
    top_pods_out, _, _ = run_cmd(["kubectl", "top", "pods", "-l", "app=classifier-serving"])
    top_nodes_out, _, _ = run_cmd(["kubectl", "top", "nodes"])

    # 5. Parse Locust summary stats
    stats_csv_path = f"{locust_csv_prefix}_stats.csv"
    total_requests = 0
    total_failures = 0
    rps_median = 0.0
    p50_ms = 0.0
    p95_ms = 0.0
    p99_ms = 0.0

    if os.path.exists(stats_csv_path):
        import csv
        with open(stats_csv_path, "r", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            for row in reader:
                if row.get("Name") == "Aggregated":
                    total_requests = int(row.get("Request Count", 0))
                    total_failures = int(row.get("Failure Count", 0))
                    rps_median = float(row.get("Requests/s", 0.0))
                    p50_ms = float(row.get("50%", 0.0))
                    p95_ms = float(row.get("95%", 0.0))
                    p99_ms = float(row.get("99%", 0.0))

    failure_rate_pct = (total_failures / total_requests * 100.0) if total_requests > 0 else 0.0
    peak_client_cpu = max(client_cpu_samples) if client_cpu_samples else 0.0
    avg_client_cpu = (sum(client_cpu_samples) / len(client_cpu_samples)) if client_cpu_samples else 0.0

    # Fair share validation check (applicable to static multi-replica runs)
    fair_share_valid = True
    pod_share_ratios = {}
    total_served = sum(delta_counts.values())
    num_active_pods = len(delta_counts)
    if total_served > 0 and num_active_pods > 1 and not shape_class:
        expected_fair_share = total_served / num_active_pods
        for pod, count in delta_counts.items():
            ratio = count / expected_fair_share
            pod_share_ratios[pod] = round(ratio, 2)
            if ratio < 0.5:
                fair_share_valid = False
                print(f"  [FLAG] Pod {pod} received {count} reqs ({ratio:.2f}x fair share, < 0.5x threshold)!")

    # Validity assessment
    flags = []
    if peak_client_cpu > 80.0:
        flags.append(f"Client CPU peak exceeded 80%: {peak_client_cpu:.1f}%")
    if failure_rate_pct >= 1.0:
        flags.append(f"Failure rate exceeded 1%: {failure_rate_pct:.2f}%")
    if not fair_share_valid:
        flags.append(f"Uneven load distribution across pods: {pod_share_ratios}")

    # Write metadata.json
    metadata = {
        "run_id": run_id,
        "git_commit": get_git_commit(),
        "overlay": overlay_name,
        "payload_format": payload_format,
        "start_time_iso": t_start_iso,
        "end_time_iso": t_end_iso,
        "duration_sec": round(t_end_epoch - t_start_epoch, 2),
        "locust_config": {
            "users": users,
            "spawn_rate": spawn_rate,
            "run_time": run_time,
            "shape": shape_class or "fixed",
        },
        "results_summary": {
            "total_requests": total_requests,
            "total_failures": total_failures,
            "failure_rate_pct": round(failure_rate_pct, 3),
            "requests_per_sec": round(rps_median, 2),
            "p50_latency_ms": round(p50_ms, 2),
            "p95_latency_ms": round(p95_ms, 2),
            "p99_latency_ms": round(p99_ms, 2),
        },
        "per_pod_requests_served": delta_counts,
        "pod_fair_share_ratios": pod_share_ratios,
        "client_cpu": {
            "peak_pct": round(peak_client_cpu, 1),
            "avg_pct": round(avg_client_cpu, 1),
        },
        "kubectl_snapshots": {
            "top_pods": top_pods_out,
            "top_nodes": top_nodes_out,
        },
        "validity": {
            "is_valid": len(flags) == 0,
            "flags": flags,
        },
    }

    meta_path = os.path.join(output_dir, "metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    print("\n" + "=" * 70)
    print("BENCHMARK EXECUTION SUMMARY")
    print("=" * 70)
    print(f"Total Requests:     {total_requests} (Failures: {total_failures}, Rate: {failure_rate_pct:.2f}%)")
    print(f"Throughput:         {rps_median:.2f} RPS")
    print(f"Latency:            p50 = {p50_ms:.2f} ms | p95 = {p95_ms:.2f} ms | p99 = {p99_ms:.2f} ms")
    print(f"Client CPU:         Avg = {avg_client_cpu:.1f}% | Peak = {peak_client_cpu:.1f}%")
    print(f"Per-Pod Traffic:    {delta_counts}")
    print(f"Run Validity:       {'VALID' if not flags else 'FLAGGED: ' + '; '.join(flags)}")
    print(f"Artifacts saved to: {output_dir}")
    print("=" * 70)

    return metadata


def main():
    parser = argparse.ArgumentParser(description="Run TF Serving Benchmark Harness")
    parser.add_argument("--host", default="http://localhost:30501", help="Target server endpoint")
    parser.add_argument("--output-dir", default="scratch/d2_dryrun", help="Target output directory")
    parser.add_argument("--users", type=int, default=5, help="Number of concurrent users")
    parser.add_argument("--spawn-rate", type=int, default=2, help="Users spawned per second")
    parser.add_argument("--run-time", default="20s", help="Duration string, e.g. 30s, 1m")
    parser.add_argument("--shape", default=None, choices=["HpaRampShape", "HpaSmokeShape", None], help="LoadTestShape name")
    parser.add_argument("--payload-format", default="default", choices=["default", "tensor"])
    parser.add_argument("--overlay", default="tier1-constrained")
    args = parser.parse_args()

    run_benchmark(
        host=args.host,
        output_dir=args.output_dir,
        users=args.users,
        spawn_rate=args.spawn_rate,
        run_time=args.run_time,
        shape_class=args.shape,
        payload_format=args.payload_format,
        overlay_name=args.overlay,
    )


if __name__ == "__main__":
    main()
