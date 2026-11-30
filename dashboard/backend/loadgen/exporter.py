"""Artifacts exporter (JSON, CSV, PNG) with mandatory 'DEMO LOAD' labeling."""

import csv
import json
import os
from typing import Any, Dict, List


def export_run_artifacts(run_dir: str, summary: Dict[str, Any]) -> Dict[str, str]:
    """Writes summary.json, timeseries.csv, and summary.png to run_dir."""
    os.makedirs(run_dir, exist_ok=True)
    summary = dict(summary)
    summary["demo_label"] = "DEMO LOAD"

    json_path = os.path.join(run_dir, "summary.json")
    csv_path = os.path.join(run_dir, "timeseries.csv")
    png_path = os.path.join(run_dir, "summary.png")

    with open(json_path, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)

    timeseries: List[Dict[str, Any]] = summary.get("timeseries") or []
    fieldnames = [
        "elapsed_sec",
        "ts_iso",
        "target_level",
        "achieved_rps",
        "inflight",
        "ok_count",
        "err_count",
        "p50_ms",
        "p95_ms",
        "p99_ms",
        "loop_lag_ms",
        "gen_cpu_pct",
        "ready_pods",
        "cluster_cpu_m",
    ]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        f.write(f"# DEMO LOAD | run_id={summary.get('run_id')} | status={summary.get('status')}\n")
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in timeseries:
            writer.writerow(row)

    _render_summary_png(png_path, summary)
    return {"json": json_path, "csv": csv_path, "png": png_path}


def _render_summary_png(png_path: str, summary: Dict[str, Any]) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ts_rows = summary.get("timeseries") or []
    fig, axes = plt.subplots(3, 1, figsize=(10, 8), sharex=True, dpi=140)
    fig.patch.set_facecolor("#0f172a")
    for ax in axes:
        ax.set_facecolor("#1e293b")
        ax.tick_params(colors="#cbd5e1")
        ax.grid(True, color="#334155", linestyle="--", linewidth=0.5, alpha=0.6)
        for spine in ax.spines.values():
            spine.set_color("#475569")

    xs = [r.get("elapsed_sec", i + 1) for i, r in enumerate(ts_rows)]
    if xs:
        target = [r.get("target_level", 0) for r in ts_rows]
        achieved = [r.get("achieved_rps", 0) for r in ts_rows]
        axes[0].plot(xs, target, "--", color="#94a3b8", linewidth=1.6, label="Target Level")
        axes[0].plot(xs, achieved, "-", color="#38bdf8", linewidth=2.0, label="Achieved RPS")
        axes[0].set_ylabel("Req / s", color="#e2e8f0")
        axes[0].legend(loc="upper right", facecolor="#0f172a", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=8)

        p50 = [r.get("p50_ms", 0) for r in ts_rows]
        p95 = [r.get("p95_ms", 0) for r in ts_rows]
        p99 = [r.get("p99_ms", 0) for r in ts_rows]
        axes[1].plot(xs, p50, "-", color="#22c55e", linewidth=1.5, label="p50 ms")
        axes[1].plot(xs, p95, "-", color="#f59e0b", linewidth=1.5, label="p95 ms")
        axes[1].plot(xs, p99, "-", color="#ef4444", linewidth=1.5, label="p99 ms")
        axes[1].set_ylabel("Latency (ms)", color="#e2e8f0")
        axes[1].legend(loc="upper right", facecolor="#0f172a", edgecolor="#334155", labelcolor="#e2e8f0", fontsize=8)

        errs = [r.get("err_count", 0) for r in ts_rows]
        pods = [r.get("ready_pods", 0) for r in ts_rows]
        axes[2].bar(xs, errs, width=0.8, color="#ef4444", alpha=0.7, label="Errors / s")
        ax_pods = axes[2].twinx()
        ax_pods.plot(xs, pods, "-", color="#a78bfa", linewidth=2.0, label="Ready Pods")
        ax_pods.tick_params(colors="#cbd5e1")
        ax_pods.set_ylabel("Ready Pods", color="#a78bfa")
        axes[2].set_ylabel("Errors / s", color="#e2e8f0")
        axes[2].set_xlabel("Elapsed Seconds", color="#e2e8f0")
    else:
        axes[0].text(0.5, 0.5, "No time-series samples captured", color="#94a3b8", ha="center", va="center")

    cfg = summary.get("config") or {}
    totals = summary.get("totals") or {}
    title = (
        f"DEMO LOAD — Run {summary.get('run_id', '')} "
        f"[{cfg.get('loop_mode', '')}/{cfg.get('pattern', '')} | {cfg.get('signature', '')}]\n"
        f"Status: {summary.get('status', '')} | "
        f"Total: {totals.get('requests', 0)} reqs | Errors: {totals.get('errors', 0)}"
    )
    fig.suptitle(title, color="#f8fafc", fontsize=10, fontweight="bold", y=0.985)
    fig.text(
        0.99,
        0.01,
        "DEMO LOAD (Uncalibrated softmax scores excluded from error/latency SLA claims)",
        color="#f59e0b",
        fontsize=8,
        ha="right",
    )
    plt.tight_layout(rect=[0, 0.03, 1, 0.95])
    fig.savefig(png_path, facecolor=fig.get_facecolor())
    plt.close(fig)
