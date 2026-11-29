"""Stepped Sweep Orchestrator for Static Scaling Benchmarks.

Manages:
1. Declarative K8s overlay application and rollout confirmation.
2. Initial warm-up run (discarded from benchmark results).
3. Stepped load sweep across user concurrency levels (<1, 2, 4, 8, 16, 32, 64>).
4. Multi-repeat execution with cooldown pauses.
5. Per-step telemetry, Locust stats, and metadata collection into results/raw/<exp_id>/.
"""

import argparse
import os
import shutil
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


def apply_overlay_and_wait(overlay_name: str):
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

    print("[K8s] Deployment successfully rolled out. Sleeping 5s for steady state...")
    time.sleep(5.0)


def run_sweep(
    exp_id: str,
    overlay_name: str,
    host: str = "http://10.13.130.137:30501",
    user_steps: list = None,
    step_duration: str = "60s",
    warmup_duration: str = "30s",
    repeats: int = 3,
    cooldown_sec: int = 60,
    payload_format: str = "default",
    base_output_dir: str = "results/raw",
    skip_warmup: bool = False,
):
    if user_steps is None:
        user_steps = [1, 2, 4, 8, 16, 32]

    target_exp_dir = os.path.join(base_output_dir, exp_id)
    os.makedirs(target_exp_dir, exist_ok=True)

    print("=" * 80)
    print(f"STARTING STATIC SCALING SWEEP: {exp_id}")
    print(f"Overlay:         {overlay_name}")
    print(f"Host:            {host}")
    print(f"Payload format:  {payload_format}")
    print(f"User steps:      {user_steps}")
    print(f"Step duration:   {step_duration}")
    print(f"Repeats:         {repeats}")
    print(f"Cooldown:        {cooldown_sec}s")
    print(f"Output root:     {target_exp_dir}")
    print("=" * 80)

    # 1. Apply overlay
    apply_overlay_and_wait(overlay_name)

    # 2. Warm-up run (discarded)
    if not skip_warmup:
        warmup_dir = os.path.join("scratch", "_warmup", exp_id)
        print(f"\n[Warm-up] Executing {warmup_duration} warm-up run (discarded from benchmark data)...")
        run_benchmark(
            host=host,
            output_dir=warmup_dir,
            users=2,
            spawn_rate=2,
            run_time=warmup_duration,
            payload_format=payload_format,
            overlay_name=overlay_name,
        )
        print("[Warm-up] Complete. Sleeping 5s before main benchmark sweep...")
        time.sleep(5.0)

    # 3. Multi-repeat stepped sweep
    all_summaries = []
    for rep in range(1, repeats + 1):
        print(f"\n" + "#" * 80)
        print(f"STARTING REPEAT {rep} of {repeats} for {exp_id}")
        print("#" * 80)

        for u in user_steps:
            step_dir = os.path.join(target_exp_dir, f"step_{u}_rep_{rep}")
            print(f"\n>>> Running User Step {u} (Repeat {rep}/{repeats}) -> {step_dir}")

            metadata = run_benchmark(
                host=host,
                output_dir=step_dir,
                users=u,
                spawn_rate=u,
                run_time=step_duration,
                payload_format=payload_format,
                overlay_name=overlay_name,
            )
            all_summaries.append({
                "repeat": rep,
                "users": u,
                "rps": metadata["results_summary"]["requests_per_sec"],
                "p50_ms": metadata["results_summary"]["p50_latency_ms"],
                "p95_ms": metadata["results_summary"]["p95_latency_ms"],
                "p99_ms": metadata["results_summary"]["p99_latency_ms"],
                "failures": metadata["results_summary"]["total_failures"],
                "failure_rate": metadata["results_summary"]["failure_rate_pct"],
                "client_cpu_peak": metadata["client_cpu"]["peak_pct"],
                "is_valid": metadata["validity"]["is_valid"],
            })

            # Small inter-step pause
            time.sleep(2.0)

        # Cooldown pause between repeats
        if rep < repeats:
            print(f"\n[Cooldown] Repeat {rep} complete. Cooling down for {cooldown_sec} seconds before Repeat {rep + 1}...")
            time.sleep(float(cooldown_sec))

    print("\n" + "=" * 80)
    print(f"SWEEP EXECUTION COMPLETE: {exp_id}")
    print("=" * 80)
    return all_summaries


def main():
    parser = argparse.ArgumentParser(description="Stepped Scaling Sweep Runner")
    parser.add_argument("--exp-id", required=True, help="Experiment identifier (e.g. b0_baseline, e1_tier1_1r)")
    parser.add_argument("--overlay", required=True, help="K8s overlay name under k8s/overlays/")
    parser.add_argument("--host", default="http://10.13.130.137:30501", help="Target server endpoint")
    parser.add_argument("--user-steps", default="1,2,4,8,16,32", help="Comma-separated user concurrency steps")
    parser.add_argument("--step-duration", default="60s", help="Duration per step (e.g. 60s, 30s)")
    parser.add_argument("--warmup-duration", default="30s", help="Warmup duration (e.g. 30s, 15s)")
    parser.add_argument("--repeats", type=int, default=3, help="Number of repeat sweeps")
    parser.add_argument("--cooldown", type=int, default=60, help="Cooldown between repeats in seconds")
    parser.add_argument("--payload-format", default="default", choices=["default", "tensor"])
    parser.add_argument("--base-output-dir", default="results/raw")
    parser.add_argument("--skip-warmup", action="store_true", help="Skip warm-up run")
    args = parser.parse_args()

    steps = [int(s.strip()) for s in args.user_steps.split(",") if s.strip()]

    run_sweep(
        exp_id=args.exp_id,
        overlay_name=args.overlay,
        host=args.host,
        user_steps=steps,
        step_duration=args.step_duration,
        warmup_duration=args.warmup_duration,
        repeats=args.repeats,
        cooldown_sec=args.cooldown,
        payload_format=args.payload_format,
        base_output_dir=args.base_output_dir,
        skip_warmup=args.skip_warmup,
    )


if __name__ == "__main__":
    main()
