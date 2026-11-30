// Synchronized, gap-honest uPlot time-series charts (no smoothing, no interpolation).

import { appState } from "./state.js";

const PALETTE = [
  "#38bdf8", // sky
  "#10b981", // emerald
  "#f59e0b", // amber
  "#a855f7", // purple
  "#ec4899", // pink
  "#14b8a6", // teal
  "#f97316", // orange
  "#6366f1", // indigo
];

const syncGroup = typeof uPlot !== "undefined" ? uPlot.sync("clusterSync") : null;
const instances = {};

function shortName(name) {
  const parts = String(name).split("-");
  return parts.length > 2 ? parts[parts.length - 1] : name;
}

function makeBaseOpts(mountEl, seriesDefs, extraOpts = {}) {
  const width = Math.max(300, mountEl.clientWidth - 4);
  const stepped = uPlot.paths && uPlot.paths.stepped ? uPlot.paths.stepped({ align: 1 }) : undefined;

  const opts = {
    width,
    height: extraOpts.height || 165,
    cursor: {
      sync: { key: "clusterSync" },
      drag: { x: false, y: false },
    },
    scales: {
      x: { time: true },
      y: extraOpts.yScale || { auto: true },
    },
    axes: [
      {
        stroke: "#94a3b8",
        grid: { stroke: "rgba(148, 163, 184, 0.14)" },
        ticks: { stroke: "#475569" },
      },
      {
        stroke: "#94a3b8",
        grid: { stroke: "rgba(148, 163, 184, 0.14)" },
        ticks: { stroke: "#475569" },
        size: 46,
      },
    ],
    series: [
      { label: "Time" },
      ...seriesDefs.map((sd, idx) => ({
        label: sd.label,
        stroke: sd.color || PALETTE[idx % PALETTE.length],
        width: sd.width || 2,
        dash: sd.dash || undefined,
        spanGaps: false, // STRICT: never interpolate across missing/disconnected intervals
        paths: sd.stepped ? stepped : undefined,
        points: { show: false },
      })),
    ],
    hooks: {
      draw: [
        (u) => {
          const ctx = u.ctx;
          const top = u.bbox.top;
          const height = u.bbox.height;

          // Draw vertical scale/rollout event markers
          if (extraOpts.drawMarkers) {
            for (const ev of appState.events || []) {
              const reason = ev.reason || "";
              const isScale = reason === "ScalingReplicaSet" || reason === "SuccessfulRescale";
              const isAlert = ev.type === "Warning" || reason === "NodeNotReady" || reason === "ServiceDown";
              if (!isScale && !isAlert) continue;

              const evSec = Math.floor(Date.parse(ev.source_ts) / 1000) || Math.floor(ev.ts || 0);
              if (evSec < u.scales.x.min || evSec > u.scales.x.max) continue;

              const xPos = u.valToPos(evSec, "x", true);
              ctx.save();
              ctx.strokeStyle = isAlert ? "rgba(239, 68, 68, 0.7)" : "rgba(168, 85, 247, 0.65)";
              ctx.lineWidth = 1.5;
              ctx.setLineDash([4, 3]);
              ctx.beginPath();
              ctx.moveTo(xPos, top);
              ctx.lineTo(xPos, top + height);
              ctx.stroke();
              ctx.restore();
            }
          }

          // Highlight selected event timestamp if any
          if (appState.highlightedTs) {
            const hlSec = appState.highlightedTs;
            if (hlSec >= u.scales.x.min && hlSec <= u.scales.x.max) {
              const xPos = u.valToPos(hlSec, "x", true);
              ctx.save();
              ctx.strokeStyle = "#38bdf8";
              ctx.lineWidth = 2.5;
              ctx.beginPath();
              ctx.moveTo(xPos, top);
              ctx.lineTo(xPos, top + height);
              ctx.stroke();
              ctx.restore();
            }
          }
        },
      ],
    },
  };

  return opts;
}

function renderPlot(key, mountId, seriesMapOrList, extraOpts = {}) {
  const mount = document.getElementById(mountId);
  if (!mount || typeof uPlot === "undefined") return;

  const ts = appState.series.timestamps;
  if (!ts.length) {
    if (instances[key]) {
      instances[key].destroy();
      delete instances[key];
    }
    mount.textContent = "Awaiting telemetry samples...";
    return;
  }

  let seriesDefs = [];
  let data = [ts];

  if (Array.isArray(seriesMapOrList)) {
    seriesDefs = seriesMapOrList.map((s) => ({
      label: s.label,
      color: s.color,
      dash: s.dash,
      stepped: s.stepped,
    }));
    for (const s of seriesMapOrList) {
      data.push(s.values);
    }
  } else {
    const keys = Array.from(seriesMapOrList.keys()).sort();
    seriesDefs = keys.map((k, idx) => ({
      label: extraOpts.shortLabels ? shortName(k) : k,
      color: PALETTE[idx % PALETTE.length],
    }));
    for (const k of keys) {
      data.push(seriesMapOrList.get(k));
    }
  }

  // Fallback placeholder series if empty map (e.g., before first pod telemetry)
  if (seriesDefs.length === 0) {
    seriesDefs = [{ label: "None", color: "#475569" }];
    data.push(new Array(ts.length).fill(null));
  }

  const sig = seriesDefs.map((s) => s.label).join("|");
  const existing = instances[key];

  if (existing && existing._sig === sig) {
    existing.setData(data);
  } else {
    if (existing) existing.destroy();
    mount.textContent = "";
    const opts = makeBaseOpts(mount, seriesDefs, extraOpts);
    const chart = new uPlot(opts, data, mount);
    chart._sig = sig;
    if (syncGroup) syncGroup.sub(chart);
    instances[key] = chart;
  }
}

export function updateAllCharts() {
  const s = appState.series;

  renderPlot("nodeCpu", "chartNodeCpu", s.nodeCpuPct, {
    yScale: { range: [0, 100] },
  });

  renderPlot("nodeMem", "chartNodeMem", s.nodeMemPct, {
    yScale: { range: [0, 100] },
  });

  renderPlot("podCpu", "chartPodCpu", s.podCpuM, {
    shortLabels: true,
    yScale: { auto: true, range: (u, min, max) => [0, Math.max(100, max * 1.15)] },
  });

  renderPlot(
    "replicas",
    "chartReplicas",
    [
      { label: "Desired", values: s.deployDesired, color: "#a855f7", dash: [5, 4], stepped: true },
      { label: "Ready", values: s.deployReady, color: "#10b981", stepped: true },
    ],
    {
      drawMarkers: true,
      yScale: { range: (u, min, max) => [0, Math.max(5, Math.ceil((max || 1) + 1))] },
    }
  );

  renderPlot(
    "probeLatency",
    "chartProbeLatency",
    [{ label: "NodePort Latency (ms)", values: s.probeLatencyMs, color: "#f59e0b" }],
    {
      drawMarkers: true,
      yScale: { range: (u, min, max) => [0, Math.max(50, (max || 50) * 1.2)] },
    }
  );

  renderPlot("podRps", "chartPodRps", s.podRps, {
    shortLabels: true,
    yScale: { range: (u, min, max) => [0, Math.max(5, (max || 5) * 1.15)] },
  });
}

export function resizeAllCharts() {
  for (const [key, chart] of Object.entries(instances)) {
    const parent = chart.root.parentElement;
    if (parent && parent.clientWidth > 0) {
      chart.setSize({ width: Math.max(300, parent.clientWidth - 4), height: chart.height });
    }
  }
}

export function renderDetailMiniChart(mountEl, title, values, color = "#38bdf8") {
  if (!mountEl || typeof uPlot === "undefined" || !appState.series.timestamps.length) {
    mountEl.textContent = "No history available yet.";
    return null;
  }
  mountEl.textContent = "";
  const opts = makeBaseOpts(
    mountEl,
    [{ label: title, color }],
    { height: 170, yScale: { auto: true } }
  );
  return new uPlot(opts, [appState.series.timestamps, values], mountEl);
}
