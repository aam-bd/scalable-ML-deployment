"""Phase D5 HPA Elasticity Experiment Orchestrator.

Runs:
1. tier3-hpa overlay deployment and verification.
2. 3 consecutive repeats of the 15-minute HPA ramp shape (180s warm-up, 360s spike, 360s scale-in).
3. Automatic cool-down until cluster returns to 1 replica.
4. Static 4-replica comparison run (tier2-static-4r) under the identical 15-minute load shape.
5. Aligned telemetry and metadata capture into results/raw/.
"""

import argparse
import os
import subprocess
import sys
import time

# Ensure deployment root is on sys.path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))
from loadtest.run_benchmark import run_benchmark


def run_cmd(cmd_list, timeout=120):
    env = os.environ.copy()
    kubeconfig_path = os.path.expanduser("~/.kube/config-k3s")
    if os.path.exists(kubeconfig_path) and "KUBECONFIG" not in env:
        env["KUBECONFIG"] = kubeconfig_path

    try:
        res = subprocess.run(cmd_list, capture_output=True, text=True, timeout=timeout, env=env)
        return res.stdout.strip(), res.stderr.strip(), res.returncode
    except Exception as e:
        return "", str(e), -1


def apply_overlay_and_wait(overlay_name: str, expected_replicas: int = 1):
    overlay_path = os.path.join("k8s", "overlays", overlay_name)
    if not os.path.exists(overlay_path):
        raise FileNotFoundError(f"Overlay path does not exist: {overlay_path}")

    print(f"\n[K8s] Applying overlay: {overlay_name} ...")
    stdout, stderr, ret = run_cmd(["kubectl", "apply", "-k", overlay_path])
    if ret != 0:
        raise RuntimeError(f"Failed to apply overlay {overlay_name}: {stderr}")
    print(stdout)

    print(f"[K8s] Waiting for deployment rollout...")
    stdout, stderr, ret = run_cmd(["kubectl", "rollout", "status", "deployment/classifier-deployment", "--timeout=180s"])
    if ret != 0:
        raise RuntimeError(f"Deployment rollout failed for {overlay_name}: {stderr}")
    print(stdout)

    print(f"[K8s] Ensuring steady state with {expected_replicas} replica(s)...")
    t0 = time.time()
    while time.time() - t0 < 180:
        out, _, _ = run_cmd(["kubectl", "get", "deployment", "classifier-deployment", "-o", "jsonpath={.status.readyReplicas}"])
        ready = int(out) if out.isdigit() else 0
        if ready == expected_replicas:
            print(f"[K8s] Steady state reached: {ready}/{expected_replicas} ready replicas.")
            break
        print(f"[K8s] Currently {ready}/{expected_replicas} ready replicas. Waiting 5s...")
        time.sleep(5.0)

    print("[K8s] Resting 10s before benchmark start...")
    time.sleep(10.0)


def wait_for_scale_in(timeout: float = 300):
    print("\n[Cooldown] Waiting for cluster to scale in to 1 replica...")
    t0 = time.time()
    while time.time() - t0 < timeout:
        out, _, _ = run_cmd(["kubectl", "get", "deployment", "classifier-deployment", "-o", "jsonpath={.status.readyReplicas}"])
        ready = int(out) if out.isdigit() else 0
        if ready == 1:
            print("[Cooldown] Cluster successfully returned to 1 replica.")
            return True
        print(f"[Cooldown] Current ready replicas: {ready}. Waiting 10s...")
        time.sleep(10.0)
    print("[Cooldown] Warning: Timed out waiting for scale in.")
    return False


def run_d5_experiments(
    host: str = "http://10.13.130.137:30501",
    repeats: int = 3,
    skip_static: bool = False,
):
    print("=" * 70)
    print("PHASE D5: HPA ELASTICITY BENCHMARK SUITE")
    print(f"Target Host:     {host}")
    print(f"HPA Repeats:     {repeats}")
    print(f"Static Baseline: {'No' if skip_static else 'Yes (tier2-static-4r)'}")
    print("=" * 70)

    # 1. HPA Elasticity Runs
    for rep in range(1, repeats + 1):
        run_id = f"d5_hpa_rep_{rep}"
        out_dir = os.path.join("results", "raw", run_id)
        print(f"\n>>> Starting HPA Repeat {rep}/{repeats}: {run_id} <<<")

        # Apply Tier 3 HPA overlay
        apply_overlay_and_wait("tier3-hpa", expected_replicas=1)

        # Run HPA benchmark with HpaRampShape
        summary = run_benchmark(
            host=host,
            output_dir=out_dir,
            shape_class="HpaRampShape",
            overlay_name="tier3-hpa",
            payload_format="default",
        )

        print(f"\n[Completed] {run_id}:")
        print(f"  Requests: {summary.get('total_requests')}, Failures: {summary.get('total_failures')}")
        print(f"  Throughput: {summary.get('requests_per_sec')} RPS")
        print(f"  p50 = {summary.get('p50_latency_ms')} ms | p95 = {summary.get('p95_latency_ms')} ms")

        if rep < repeats:
            print("\n[Pause] Cooldown between HPA repeats (waiting for 1 replica + 60s rest)...")
            wait_for_scale_in()
            time.sleep(60.0)

    # 2. Static Provisioning Comparison Run (Tier 2, 4 replicas)
    if not skip_static:
        run_id = "d5_static_4r"
        out_dir = os.path.join("results", "raw", run_id)
        print(f"\n>>> Starting Static Provisioning Comparison: {run_id} <<<")

        # Apply Tier 2 static 4-replica overlay
        apply_overlay_and_wait("tier2-static-4r", expected_replicas=4)

        summary = run_benchmark(
            host=host,
            output_dir=out_dir,
            shape_class="HpaRampShape",
            overlay_name="tier2-static-4r",
            payload_format="default",
        )

        print(f"\n[Completed] {run_id}:")
        print(f"  Requests: {summary.get('total_requests')}, Failures: {summary.get('total_failures')}")
        print(f"  Throughput: {summary.get('requests_per_sec')} RPS")
        print(f"  p50 = {summary.get('p50_latency_ms')} ms | p95 = {summary.get('p95_latency_ms')} ms")

    print("\n" + "=" * 70)
    print("PHASE D5 BENCHMARK RUNS FINISHED SUCCESSFULLY!")
    print("=" * 70)


def main():
    parser = argparse.ArgumentParser(description="Phase D5 HPA Elasticity Orchestrator")
    parser.add_argument("--host", default="http://10.13.130.137:30501", help="Target TF Serving URL")
    parser.add_argument("--repeats", type=int, default=3, help="Number of HPA repeats")
    parser.add_argument("--skip-static", action="store_true", help="Skip static 4-replica comparison run")
    args = parser.parse_args()

    run_d5_experiments(host=args.host, repeats=args.repeats, skip_static=args.skip_static)


if __name__ == "__main__":
    main()
