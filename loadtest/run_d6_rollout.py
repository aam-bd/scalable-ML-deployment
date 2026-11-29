"""Phase D6 Rolling Update, Rollback, and Failure Behavior Orchestrator.

Runs:
1. R1: Rolling update v1 -> v2 under constant synthetic load (3 repeats).
2. R2: Instant rollback v2 -> v1 under constant load (3 repeats).
3. R3: Negative test update to broken v3, observe rollout stall, zero failures, and rollback (3 repeats).
"""

import argparse
import json
import os
import subprocess
import sys
import time
import psutil

# Ensure deployment root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from loadtest.run_benchmark import run_cmd, get_pod_request_counts, get_git_commit


def apply_overlay_and_wait(overlay_name: str = "rollout", expected_replicas: int = 3):
    overlay_path = os.path.join("k8s", "overlays", overlay_name)
    print(f"\n[K8s] Applying overlay: {overlay_name} ...")
    stdout, stderr, ret = run_cmd(["kubectl", "apply", "-k", overlay_path])
    if ret != 0:
        raise RuntimeError(f"Failed to apply overlay {overlay_name}: {stderr}")
    print(stdout)

    print(f"[K8s] Waiting for deployment rollout...")
    stdout, stderr, ret = run_cmd(["kubectl", "rollout", "status", "deployment/classifier-deployment", "--timeout=180s"], timeout=180)
    if ret != 0:
        raise RuntimeError(f"Deployment rollout failed for {overlay_name}: {stderr}")
    print(stdout)

    print(f"[K8s] Ensuring steady state with {expected_replicas} ready replica(s)...")
    t0 = time.time()
    while time.time() - t0 < 120:
        out, _, _ = run_cmd(["kubectl", "get", "deployment", "classifier-deployment", "-o", "jsonpath={.status.readyReplicas}"])
        ready = int(out) if out.isdigit() else 0
        if ready == expected_replicas:
            print(f"[K8s] Steady state reached: {ready}/{expected_replicas} ready replicas.")
            break
        print(f"[K8s] Currently {ready}/{expected_replicas} ready replicas. Waiting 5s...")
        time.sleep(5.0)

    print("[K8s] Resting 10s before test start...")
    time.sleep(10.0)


def execute_rollout_experiment(
    run_id: str,
    action_type: str,  # "rollout_v1_to_v2", "rollback_v2_to_v1", "negative_broken_v3"
    host: str = "http://10.13.130.137:30501",
    users: int = 2,
    spawn_rate: int = 2,
):
    out_dir = os.path.join("results", "raw", run_id)
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 70)
    print(f"STARTING EXPERIMENT: {run_id} ({action_type})")
    print(f"Host:       {host}")
    print(f"Users:      {users} (constant load at ~50% cluster capacity)")
    print(f"Output:     {out_dir}")
    print("=" * 70)

    # 1. Pre-run request counts
    print("[1/5] Collecting pre-run Prometheus metrics...")
    pre_counts = get_pod_request_counts()
    print(f"  Pre-run counts: {pre_counts}")

    # 2. Start background telemetry
    print("[2/5] Starting background telemetry poller...")
    telemetry_csv = os.path.join(out_dir, "telemetry.csv")
    telemetry_proc = subprocess.Popen([
        sys.executable,
        os.path.join(os.path.dirname(__file__), "telemetry.py"),
        "--output", telemetry_csv,
        "--interval", "2.0",  # Higher resolution for rollout window
    ])

    # 3. Start Locust
    print("[3/5] Starting Locust constant load generator...")
    locust_csv_prefix = os.path.join(out_dir, "locust")
    locustfile_path = os.path.join(os.path.dirname(__file__), "locustfile.py")
    locust_log_path = os.path.join(out_dir, "locust.log")

    env = os.environ.copy()
    kubeconfig_path = os.path.expanduser("~/.kube/config-k3s")
    if os.path.exists(kubeconfig_path) and "KUBECONFIG" not in env:
        env["KUBECONFIG"] = kubeconfig_path
    env["PAYLOAD_FORMAT"] = "default"

    locust_cmd = [
        sys.executable, "-m", "locust",
        "-f", locustfile_path,
        "--host", host,
        "--headless",
        "-u", str(users),
        "-r", str(spawn_rate),
        "--csv", locust_csv_prefix,
        "--csv-full-history",
    ]

    t_start_epoch = time.time()
    t_start_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_start_epoch))

    timestamps = {
        "start_epoch": t_start_epoch,
        "start_iso": t_start_iso,
    }

    client_cpu_samples = []

    with open(locust_log_path, "w", encoding="utf-8") as locust_log:
        locust_proc = subprocess.Popen(
            locust_cmd,
            env=env,
            stdout=locust_log,
            stderr=subprocess.STDOUT,
            text=True,
        )

        def sample_cpu_sleep(seconds: float):
            t_end = time.time() + seconds
            while time.time() < t_end:
                client_cpu_samples.append(psutil.cpu_percent(interval=1.0))

        # --- STAGE 1: Baseline load ---
        baseline_sec = 120 if action_type == "rollout_v1_to_v2" else 60
        print(f"\n[Stage 1] Running baseline load for {baseline_sec}s...")
        sample_cpu_sleep(baseline_sec)

        # --- STAGE 2: Trigger Action ---
        if action_type == "rollout_v1_to_v2":
            print("\n[Stage 2] Triggering Rolling Update: v1 -> v2 ...")
            t_action_start = time.time()
            timestamps["action_start_epoch"] = t_action_start
            timestamps["action_start_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_action_start))

            run_cmd(["kubectl", "set", "image", "deployment/classifier-deployment", "tf-serving=10.13.130.175:5000/classifier-serving:v2"])
            stdout, stderr, ret = run_cmd(["kubectl", "rollout", "status", "deployment/classifier-deployment", "--timeout=180s"], timeout=180)
            print(f"  Rollout status: {stdout}")

            t_action_end = time.time()
            timestamps["action_end_epoch"] = t_action_end
            timestamps["action_end_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_action_end))
            timestamps["rollout_duration_sec"] = round(t_action_end - t_action_start, 2)
            print(f"  Rollout completed in {timestamps['rollout_duration_sec']}s.")

            # Stage 3: Hold post-rollout
            print("\n[Stage 3] Holding load on v2 for 120s...")
            sample_cpu_sleep(120)

        elif action_type == "rollback_v2_to_v1":
            print("\n[Stage 2] Triggering Rollback: v2 -> v1 (rollout undo) ...")
            t_action_start = time.time()
            timestamps["action_start_epoch"] = t_action_start
            timestamps["action_start_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_action_start))

            run_cmd(["kubectl", "rollout", "undo", "deployment/classifier-deployment"])
            stdout, stderr, ret = run_cmd(["kubectl", "rollout", "status", "deployment/classifier-deployment", "--timeout=180s"], timeout=180)
            print(f"  Rollback status: {stdout}")

            t_action_end = time.time()
            timestamps["action_end_epoch"] = t_action_end
            timestamps["action_end_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_action_end))
            timestamps["rollback_duration_sec"] = round(t_action_end - t_action_start, 2)
            print(f"  Rollback completed in {timestamps['rollback_duration_sec']}s.")

            # Stage 3: Hold post-rollback
            print("\n[Stage 3] Holding load on v1 for 60s...")
            sample_cpu_sleep(60)

        elif action_type == "negative_broken_v3":
            print("\n[Stage 2] Triggering Negative Test: update to broken v3 ...")
            t_action_start = time.time()
            timestamps["broken_update_start_epoch"] = t_action_start
            timestamps["broken_update_start_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_action_start))

            run_cmd(["kubectl", "set", "image", "deployment/classifier-deployment", "tf-serving=10.13.130.175:5000/classifier-serving:v3"])
            
            # Observe rollout stall for 90s
            print("  Observing rollout stall for 90s (verifying old v1 pods serve uninterrupted)...")
            t_stall_end = time.time() + 90
            while time.time() < t_stall_end:
                pods_out, _, _ = run_cmd(["kubectl", "get", "pods", "-l", "app=classifier-serving", "--no-headers"])
                print(f"    [Stall Observation] Pods:\n{pods_out}")
                sample_cpu_sleep(15)

            # Undo rollout
            print("\n[Stage 3] Undoing stalled rollout (rollout undo)...")
            t_undo_start = time.time()
            timestamps["undo_start_epoch"] = t_undo_start
            timestamps["undo_start_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_undo_start))

            run_cmd(["kubectl", "rollout", "undo", "deployment/classifier-deployment"])
            stdout, stderr, ret = run_cmd(["kubectl", "rollout", "status", "deployment/classifier-deployment", "--timeout=180s"], timeout=180)
            print(f"  Undo status: {stdout}")

            t_undo_end = time.time()
            timestamps["undo_end_epoch"] = t_undo_end
            timestamps["undo_end_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_undo_end))
            print("  Holding 30s steady state on v1...")
            sample_cpu_sleep(30)

        # Stop Locust
        print("\nStopping Locust...")
        locust_proc.terminate()
        try:
            locust_proc.wait(timeout=5)
        except Exception:
            locust_proc.kill()

    t_end_epoch = time.time()
    t_end_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t_end_epoch))
    timestamps["end_epoch"] = t_end_epoch
    timestamps["end_iso"] = t_end_iso
    timestamps["total_duration_sec"] = round(t_end_epoch - t_start_epoch, 2)

    # Stop telemetry
    print("Stopping telemetry...")
    telemetry_proc.terminate()
    try:
        telemetry_proc.wait(timeout=5)
    except Exception:
        telemetry_proc.kill()

    # 4. Post-run Prometheus metrics
    print("[4/5] Collecting post-run per-pod request metrics...")
    time.sleep(2.0)
    post_counts = get_pod_request_counts()
    print(f"  Post-run counts: {post_counts}")

    delta_counts = {}
    for pod, post_val in post_counts.items():
        pre_val = pre_counts.get(pod, 0)
        delta = max(0, post_val - pre_val)
        delta_counts[pod] = delta

    # 5. Parse Locust stats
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

    metadata = {
        "run_id": run_id,
        "action_type": action_type,
        "git_commit": get_git_commit(),
        "overlay": "rollout",
        "start_time_iso": t_start_iso,
        "end_time_iso": t_end_iso,
        "duration_sec": timestamps["total_duration_sec"],
        "timestamps": timestamps,
        "locust_config": {
            "users": users,
            "spawn_rate": spawn_rate,
        },
        "results_summary": {
            "total_requests": total_requests,
            "total_failures": total_failures,
            "failure_rate_pct": round(failure_rate_pct, 4),
            "requests_per_sec": round(rps_median, 2),
            "p50_latency_ms": round(p50_ms, 2),
            "p95_latency_ms": round(p95_ms, 2),
            "p99_latency_ms": round(p99_ms, 2),
        },
        "per_pod_requests_served": delta_counts,
        "client_cpu": {
            "peak_pct": round(peak_client_cpu, 1),
            "avg_pct": round(avg_client_cpu, 1),
        },
        "validity": {
            "is_valid": total_failures == 0,
            "flags": [f"Failures observed: {total_failures}"] if total_failures > 0 else [],
        },
    }

    meta_path = os.path.join(out_dir, "metadata.json")
    with open(meta_path, "w", encoding="utf-8") as f:
        json.dump(metadata, f, indent=2)

    print("\n" + "=" * 70)
    print(f"EXPERIMENT {run_id} COMPLETE")
    print(f"Total Requests: {total_requests} | Failures: {total_failures} ({failure_rate_pct:.3f}%)")
    print(f"Throughput:     {rps_median:.2f} RPS")
    print(f"Latency:        p50 = {p50_ms:.2f} ms | p95 = {p95_ms:.2f} ms | p99 = {p99_ms:.2f} ms")
    print("=" * 70)
    return metadata


def run_all_d6_experiments(repeats: int = 3):
    print("=" * 70)
    print("PHASE D6: ROLLING UPDATE, ROLLBACK & FAILURE BEHAVIOR SUITE")
    print(f"Repeats per experiment: {repeats}")
    print("=" * 70)

    # 1. R1: Rolling update v1 -> v2
    for rep in range(1, repeats + 1):
        run_id = f"r1_rollout_rep_{rep}"
        print(f"\n>>> Running R1 Repeat {rep}/{repeats}: {run_id} <<<")
        # Ensure initial state: rollout overlay with v1 image
        run_cmd(["kubectl", "set", "image", "deployment/classifier-deployment", "tf-serving=10.13.130.175:5000/classifier-serving:v1"])
        apply_overlay_and_wait("rollout", expected_replicas=3)
        execute_rollout_experiment(run_id, action_type="rollout_v1_to_v2")
        time.sleep(30.0)

    # 2. R2: Rollback v2 -> v1
    for rep in range(1, repeats + 1):
        run_id = f"r2_rollback_rep_{rep}"
        print(f"\n>>> Running R2 Repeat {rep}/{repeats}: {run_id} <<<")
        # Ensure initial state: rollout overlay with v2 image
        run_cmd(["kubectl", "set", "image", "deployment/classifier-deployment", "tf-serving=10.13.130.175:5000/classifier-serving:v2"])
        apply_overlay_and_wait("rollout", expected_replicas=3)
        execute_rollout_experiment(run_id, action_type="rollback_v2_to_v1")
        time.sleep(30.0)

    # 3. R3: Negative test broken v3
    for rep in range(1, repeats + 1):
        run_id = f"r3_broken_rep_{rep}"
        print(f"\n>>> Running R3 Repeat {rep}/{repeats}: {run_id} <<<")
        # Ensure initial state: rollout overlay with v1 image
        run_cmd(["kubectl", "set", "image", "deployment/classifier-deployment", "tf-serving=10.13.130.175:5000/classifier-serving:v1"])
        apply_overlay_and_wait("rollout", expected_replicas=3)
        execute_rollout_experiment(run_id, action_type="negative_broken_v3")
        time.sleep(30.0)

    # Final cleanup to pristine v1
    print("\n[Final Cleanup] Restoring cluster to clean v1 state...")
    run_cmd(["kubectl", "set", "image", "deployment/classifier-deployment", "tf-serving=10.13.130.175:5000/classifier-serving:v1"])
    apply_overlay_and_wait("rollout", expected_replicas=3)

    print("\n" + "=" * 70)
    print("ALL PHASE D6 EXPERIMENTS FINISHED SUCCESSFULLY!")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="Phase D6 Rolling Update Runner")
    parser.add_argument("--repeats", type=int, default=3, help="Number of repeats per experiment")
    args = parser.parse_args()

    run_all_d6_experiments(repeats=args.repeats)


if __name__ == "__main__":
    main()
