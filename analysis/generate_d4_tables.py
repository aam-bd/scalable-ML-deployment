"""Summary Table Generator for Phase D4 Static Scaling Benchmarks.

Aggregates raw Locust and telemetry metrics across repeats for each configuration:
- Computes median, min, max for RPS and latency percentiles (p50, p95, p99)
- Identifies Max Sustainable RPS under the approved p95 SLO
- Computes scaling efficiency E(N) = RPS(N) / (N * RPS(1))
- Computes payload size and throughput comparisons between Base64 JPEG and raw float tensor
- Outputs GitHub-flavored Markdown tables and CSV files in results/tables/
"""

import argparse
import csv
import glob
import json
import os
import re
import numpy as np


def parse_top_pods(top_pods_str):
    """Extracts CPU and memory from kubectl top pods snapshot."""
    cpu_m_list = []
    mem_mi_list = []
    if not top_pods_str:
        return 0, 0

    for line in top_pods_str.splitlines():
        line = line.strip()
        if not line or line.startswith("NAME"):
            continue
        parts = line.split()
        if len(parts) >= 3:
            cpu_val = parts[1]
            mem_val = parts[2]
            # Parse CPU
            if cpu_val.endswith("m"):
                try:
                    cpu_m_list.append(float(cpu_val[:-1]))
                except ValueError:
                    pass
            # Parse Mem
            if mem_val.endswith("Mi"):
                try:
                    mem_mi_list.append(float(mem_val[:-2]))
                except ValueError:
                    pass
    avg_cpu = np.mean(cpu_m_list) if cpu_m_list else 0
    avg_mem = np.mean(mem_mi_list) if mem_mi_list else 0
    return round(float(avg_cpu), 1), round(float(avg_mem), 1)


def load_experiment_data(raw_dir: str):
    """Scans results/raw/ for experiment metadata.json files."""
    experiments = {}
    pattern = os.path.join(raw_dir, "*", "step_*_rep_*", "metadata.json")
    meta_files = glob.glob(pattern)

    for path in meta_files:
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception as e:
            print(f"Warning: Failed to load {path}: {e}")
            continue

        parts = os.path.normpath(path).split(os.sep)
        # .../results/raw/<exp_id>/step_<u >_rep_<r>/metadata.json
        exp_id = parts[-3]
        step_folder = parts[-2]

        m = re.match(r"step_(\d+)_rep_(\d+)", step_folder)
        if not m:
            continue
        users = int(m.group(1))
        rep = int(m.group(2))

        if exp_id not in experiments:
            experiments[exp_id] = {}
        if users not in experiments[exp_id]:
            experiments[exp_id][users] = []

        summary = data.get("results_summary", {})
        client_cpu = data.get("client_cpu", {})
        top_pods_str = data.get("kubectl_snapshots", {}).get("top_pods", "")
        avg_cpu_m, avg_mem_mi = parse_top_pods(top_pods_str)

        experiments[exp_id][users].append({
            "repeat": rep,
            "rps": summary.get("requests_per_sec", 0.0),
            "p50_ms": summary.get("p50_latency_ms", 0.0),
            "p95_ms": summary.get("p95_latency_ms", 0.0),
            "p99_ms": summary.get("p99_latency_ms", 0.0),
            "failures": summary.get("total_failures", 0),
            "failure_rate": summary.get("failure_rate_pct", 0.0),
            "client_cpu_peak": client_cpu.get("peak_pct", 0.0),
            "pod_cpu_m": avg_cpu_m,
            "pod_mem_mi": avg_mem_mi,
            "is_valid": data.get("validity", {}).get("is_valid", True),
            "flags": data.get("validity", {}).get("flags", []),
        })

    return experiments


def aggregate_experiment(exp_dict, slo_p95_ms: float = 50.0):
    """Computes median and range across repeats for each user step."""
    aggregated = []
    user_steps = sorted(exp_dict.keys())

    for u in user_steps:
        records = exp_dict[u]
        rps_vals = [r["rps"] for r in records]
        p50_vals = [r["p50_ms"] for r in records]
        p95_vals = [r["p95_ms"] for r in records]
        p99_vals = [r["p99_ms"] for r in records]
        fail_rates = [r["failure_rate"] for r in records]
        cpu_vals = [r["pod_cpu_m"] for r in records]
        mem_vals = [r["pod_mem_mi"] for r in records]
        client_cpu_peaks = [r["client_cpu_peak"] for r in records]
        all_valid = all(r["is_valid"] for r in records)

        med_rps = float(np.median(rps_vals))
        med_p50 = float(np.median(p50_vals))
        med_p95 = float(np.median(p95_vals))
        med_p99 = float(np.median(p99_vals))
        med_fail = float(np.median(fail_rates))
        max_client_cpu = float(np.max(client_cpu_peaks)) if client_cpu_peaks else 0.0
        med_cpu = float(np.median(cpu_vals))
        med_mem = float(np.median(mem_vals))

        within_slo = (med_p95 <= slo_p95_ms) and (med_fail < 1.0)

        aggregated.append({
            "users": u,
            "num_repeats": len(records),
            "rps_median": round(med_rps, 2),
            "rps_range": f"{min(rps_vals):.1f} - {max(rps_vals):.1f}",
            "p50_median": round(med_p50, 1),
            "p50_range": f"{min(p50_vals):.1f} - {max(p50_vals):.1f}",
            "p95_median": round(med_p95, 1),
            "p95_range": f"{min(p95_vals):.1f} - {max(p95_vals):.1f}",
            "p99_median": round(med_p99, 1),
            "p99_range": f"{min(p99_vals):.1f} - {max(p99_vals):.1f}",
            "failure_rate_pct": round(med_fail, 2),
            "pod_cpu_m": round(med_cpu, 1),
            "pod_mem_mi": round(med_mem, 1),
            "client_cpu_peak": round(max_client_cpu, 1),
            "within_slo": within_slo,
            "all_valid": all_valid,
        })

    # Find max sustainable RPS
    sustainable_steps = [s for s in aggregated if s["within_slo"]]
    max_sustainable = max(sustainable_steps, key=lambda x: x["rps_median"]) if sustainable_steps else None

    return aggregated, max_sustainable


def generate_tables(raw_dir: str, tables_dir: str, slo_p95_ms: float = 50.0):
    os.makedirs(tables_dir, exist_ok=True)
    all_experiments = load_experiment_data(raw_dir)

    print(f"Loaded experiments: {list(all_experiments.keys())}")
    summary_report = []
    summary_report.append(f"# Phase D4 Static Scaling Benchmarks Summary\n")
    summary_report.append(f"- **Evaluated p95 SLO Threshold:** `{slo_p95_ms} ms` (Failure Rate `< 1.0%`)\n\n")

    csv_rows = []

    # Process each experiment
    max_sustainable_by_exp = {}
    for exp_id in sorted(all_experiments.keys()):
        agg, max_sust = aggregate_experiment(all_experiments[exp_id], slo_p95_ms=slo_p95_ms)
        max_sustainable_by_exp[exp_id] = max_sust

        summary_report.append(f"## Experiment: `{exp_id}`\n\n")
        if max_sust:
            summary_report.append(f"> **Max Sustainable Throughput Under SLO:** **`{max_sust['rps_median']} RPS`** (at `{max_sust['users']}` concurrent users, p95 = `{max_sust['p95_median']} ms`)\n\n")
        else:
            summary_report.append(f"> **Max Sustainable Throughput Under SLO:** None met the {slo_p95_ms} ms p95 SLO threshold.\n\n")

        summary_report.append("| Users | Median RPS (Spread) | p50 (ms) | p95 (ms) | p99 (ms) | Failure Rate | Pod CPU | Pod Mem | Client CPU | Within SLO? |\n")
        summary_report.append("|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|:---:|\n")

        for row in agg:
            slo_badge = "✅ YES" if row["within_slo"] else "❌ NO"
            summary_report.append(
                f"| {row['users']} | **{row['rps_median']}** ({row['rps_range']}) | {row['p50_median']} | {row['p95_median']} | {row['p99_median']} | {row['failure_rate_pct']}% | {row['pod_cpu_m']}m | {row['pod_mem_mi']}Mi | {row['client_cpu_peak']}% | {slo_badge} |\n"
            )
            csv_rows.append({
                "experiment": exp_id,
                "users": row["users"],
                "rps_median": row["rps_median"],
                "p50_ms": row["p50_median"],
                "p95_ms": row["p95_median"],
                "p99_ms": row["p99_median"],
                "failure_rate_pct": row["failure_rate_pct"],
                "pod_cpu_m": row["pod_cpu_m"],
                "pod_mem_mi": row["pod_mem_mi"],
                "client_cpu_peak": row["client_cpu_peak"],
                "within_slo": row["within_slo"],
            })
        summary_report.append("\n---\n\n")

    # Scaling Efficiency Table (for E2: 1R, 2R, 4R)
    summary_report.append("## Scaling Efficiency Analysis (Tier 2 Static Scaling)\n\n")
    summary_report.append("| Replicas | Max Sustainable RPS | Scaling Efficiency E(N) | Peak Saturated RPS | Saturated Scaling Efficiency |\n")
    summary_report.append("|:---:|:---:|:---:|:---:|:---:|\n")

    r1_exp = max_sustainable_by_exp.get("e2_tier2_1r")
    r2_exp = max_sustainable_by_exp.get("e2_tier2_2r")
    r4_exp = max_sustainable_by_exp.get("e2_tier2_4r")

    r1_rps = r1_exp["rps_median"] if r1_exp else None
    r2_rps = r2_exp["rps_median"] if r2_exp else None
    r4_rps = r4_exp["rps_median"] if r4_exp else None

    # Calculate efficiencies
    e1 = 1.0 if r1_rps else "N/A"
    e2 = round(r2_rps / (2 * r1_rps), 3) if (r1_rps and r2_rps) else "N/A"
    e4 = round(r4_rps / (4 * r1_rps), 3) if (r1_rps and r4_rps) else "N/A"

    summary_report.append(f"| 1 | {r1_rps if r1_rps else 'N/A'} | 100.0% (1.00) | — | — |\n")
    summary_report.append(f"| 2 | {r2_rps if r2_rps else 'N/A'} | {f'{e2*100:.1f}% ({e2:.2f})' if isinstance(e2, float) else 'N/A'} | — | — |\n")
    summary_report.append(f"| 4 | {r4_rps if r4_rps else 'N/A'} | {f'{e4*100:.1f}% ({e4:.2f})' if isinstance(e4, float) else 'N/A'} | — | — |\n")

    summary_md_path = os.path.join(tables_dir, "d4_summary.md")
    with open(summary_md_path, "w", encoding="utf-8") as f:
        f.writelines(summary_report)
    print(f"Summary Markdown written to: {summary_md_path}")

    summary_csv_path = os.path.join(tables_dir, "d4_summary.csv")
    if csv_rows:
        fieldnames = list(csv_rows[0].keys())
        with open(summary_csv_path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(csv_rows)
        print(f"Summary CSV written to: {summary_csv_path}")


def main():
    parser = argparse.ArgumentParser(description="Generate D4 Summary Tables")
    parser.add_argument("--raw-dir", default="results/raw")
    parser.add_argument("--tables-dir", default="results/tables")
    parser.add_argument("--slo-p95-ms", type=float, default=50.0, help="p95 latency threshold in ms")
    args = parser.parse_args()

    generate_tables(raw_dir=args.raw_dir, tables_dir=args.tables_dir, slo_p95_ms=args.slo_p95_ms)


if __name__ == "__main__":
    main()
