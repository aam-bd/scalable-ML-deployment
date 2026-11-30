// Safe DOM renderers for Header, Availability Strips, Nodes, Pod Map, Workload, Events, and Detail Dialog.

import { appState, notify } from "./state.js";
import { renderDetailMiniChart } from "./charts.js";

const STATE_ICONS = {
  Ready: "✓",
  Running: "▶",
  ContainerCreating: "⚙",
  Pending: "⏳",
  Terminating: "⏹",
  Failed: "✖",
  Ghost: "◌",
};

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

function formatAge(isoStr) {
  if (!isoStr) return "--";
  const ms = Date.now() - Date.parse(isoStr);
  if (Number.isNaN(ms) || ms < 0) return "0s";
  const s = Math.floor(ms / 1000);
  if (s < 60) return `${s}s`;
  const m = Math.floor(s / 60);
  if (m < 60) return `${m}m`;
  const h = Math.floor(m / 60);
  if (h < 48) return `${h}h${m % 60}m`;
  return `${Math.floor(h / 24)}d`;
}

function formatTime(isoOrEpoch) {
  if (!isoOrEpoch) return "--:--:--";
  const d = typeof isoOrEpoch === "number" ? new Date(isoOrEpoch * 1000) : new Date(isoOrEpoch);
  if (Number.isNaN(d.getTime())) return "--:--:--";
  return d.toTimeString().slice(0, 8);
}

// ---------------------------------------------------------------------------
// 1. Header & Alert Banner
// ---------------------------------------------------------------------------
export function renderHeaderAndBanner() {
  const snap = appState.snapshot;
  const dot = document.getElementById("clusterStatusDot");
  const modeBadge = document.getElementById("modeBadge");
  const sseBadge = document.getElementById("sseBadge");
  const updBadge = document.getElementById("lastUpdatedBadge");
  const srcContainer = document.getElementById("sourceResolutions");
  const banner = document.getElementById("alertBanner");
  const bannerText = document.getElementById("alertBannerText");

  if (appState.replayActive || snap?.mode === "replay") {
    sseBadge.textContent = "REPLAY: offline";
    sseBadge.className = "pill replay-pill";
  } else if (appState.paused) {
    sseBadge.textContent = "SSE: PAUSED";
    sseBadge.className = "pill stale";
  } else if (appState.sseStatus === "connected") {
    sseBadge.textContent = "SSE: live";
    sseBadge.className = "pill ok";
  } else if (appState.sseStatus === "disconnected") {
    sseBadge.textContent = "SSE: disconnected";
    sseBadge.className = "pill disconnected";
  } else {
    sseBadge.textContent = "SSE: connecting";
    sseBadge.className = "pill";
  }

  if (!snap) {
    if (appState.sseStatus === "disconnected") {
      banner.classList.remove("hidden");
      bannerText.textContent = "Backend disconnected — retrying SSE stream...";
      dot.className = "status-dot down";
    }
    return;
  }

  const mode = (appState.replayActive ? "replay" : (snap.mode || "controller")).toUpperCase();
  modeBadge.textContent = `MODE: ${mode}`;
  modeBadge.className = `pill mode-pill mode-${mode.toLowerCase()}`;

  updBadge.textContent = `Updated: ${formatTime(snap.generated_at)}`;
  updBadge.title = snap.generated_at;

  // Render source resolutions + stale/disconnected pills
  srcContainer.textContent = "";
  const issues = [];
  const sources = snap.sources || {};
  for (const [key, src] of Object.entries(sources)) {
    const obs = src.observed_interval_sec != null ? ` (obs ${src.observed_interval_sec}s)` : "";
    const label = `${key}: ${src.resolution}${obs} [${src.status.toUpperCase()}]`;
    const pill = el("span", `pill ${src.status === "ok" ? "ok" : src.status === "stale" ? "stale" : src.status === "disconnected" ? "disconnected" : ""}`, label);
    pill.title = `Source TS: ${src.last_source_ts || "none"} | Age: ${src.age_sec ?? "--"}s`;
    srcContainer.appendChild(pill);

    if (src.status === "disconnected" || src.status === "stale") {
      issues.push(`${key} (${src.status}${src.age_sec != null ? `, ${src.age_sec}s old` : ""})`);
    }
  }

  const nodesNotReady = (snap.nodes || []).filter((n) => !n.ready).map((n) => n.name);
  const metricsSrc = sources.metrics_server;
  const nodesMetricsNote = document.getElementById("nodesMetricsRes");
  if (nodesMetricsNote && metricsSrc) {
    nodesMetricsNote.textContent = `metrics-server: ${metricsSrc.observed_interval_sec != null ? metricsSrc.observed_interval_sec + "s observed" : metricsSrc.resolution}`;
  }

  if (appState.sseStatus === "disconnected") {
    dot.className = "status-dot down";
    banner.classList.remove("hidden", "stale-only");
    bannerText.textContent = "BACKEND DISCONNECTED — Live updates paused until connection recovers. Data gaps shown uninterpolated.";
  } else if (issues.length > 0 || nodesNotReady.length > 0) {
    const hasDisc = issues.some((i) => i.includes("disconnected")) || nodesNotReady.length > 0;
    dot.className = hasDisc ? "status-dot down" : "status-dot degraded";
    banner.classList.remove("hidden");
    banner.classList.toggle("stale-only", !hasDisc);
    const parts = [];
    if (nodesNotReady.length) parts.push(`Node NotReady: ${nodesNotReady.join(", ")}`);
    if (issues.length) parts.push(`Sources degraded: ${issues.join("; ")}`);
    bannerText.textContent = parts.join(" | ");
  } else {
    dot.className = "status-dot ok";
    banner.classList.add("hidden");
  }
}

// ---------------------------------------------------------------------------
// 2. Availability Strips
// ---------------------------------------------------------------------------
function makeUptimeItem(name, samples) {
  const valid = (samples || []).filter((v) => v === 0 || v === 1);
  const pct = valid.length ? ((100.0 * valid.reduce((a, b) => a + b, 0)) / valid.length).toFixed(1) + "%" : "--%";
  const pctColor = valid.length && valid.every((v) => v === 1) ? "var(--green)" : valid.length ? "var(--amber)" : "var(--text-muted)";

  const item = el("div", "avail-item");
  const top = el("div", "avail-top");
  top.appendChild(el("span", "avail-name", name));
  const pctSpan = el("span", "avail-pct", pct);
  pctSpan.style.color = pctColor;
  top.appendChild(pctSpan);
  item.appendChild(top);

  const blocks = el("div", "uptime-blocks");
  // Downsample visually into <= 40 discrete blocks without smoothing failures (any 0 in bucket -> down)
  const targetBuckets = 36;
  if (!samples || samples.length === 0) {
    for (let i = 0; i < targetBuckets; i++) blocks.appendChild(el("div", "uptime-block"));
  } else {
    const step = Math.max(1, samples.length / targetBuckets);
    for (let i = 0; i < targetBuckets; i++) {
      const start = Math.floor(i * step);
      const end = Math.min(samples.length, Math.floor((i + 1) * step) + 1);
      const slice = samples.slice(start, end).filter((v) => v === 0 || v === 1);
      const cls = slice.length === 0 ? "uptime-block" : slice.includes(0) ? "uptime-block down" : "uptime-block up";
      blocks.appendChild(el("div", cls));
    }
  }
  item.appendChild(blocks);
  return item;
}

export function renderAvailability() {
  const container = document.getElementById("availabilityStrips");
  const note = document.getElementById("availWindowNote");
  if (!container) return;

  note.textContent = `Window: ${appState.windowKey}`;
  container.textContent = "";

  container.appendChild(makeUptimeItem("Service NodePort Probe (1s)", appState.series.probeUp));

  const nodes = (appState.snapshot && appState.snapshot.nodes) || [];
  for (const n of nodes) {
    const samples = appState.series.nodeReady.get(n.name) || [];
    container.appendChild(makeUptimeItem(`Node: ${n.name}`, samples));
  }
}

// ---------------------------------------------------------------------------
// 3. Node Stacked Allocation Cards
// ---------------------------------------------------------------------------
function makeStackedBar(label, used, req, alloc, limit, unit) {
  const block = el("div", "bar-block");
  const lbls = el("div", "bar-labels");
  lbls.appendChild(el("span", "", `${label}: ${used.toFixed(0)}${unit} used / ${req.toFixed(0)}${unit} req`));
  lbls.appendChild(el("span", "", `Alloc: ${alloc.toFixed(0)}${unit} (Lim: ${limit.toFixed(0)}${unit})`));
  block.appendChild(lbls);

  const track = el("div", "stacked-track");
  const reqPct = alloc > 0 ? Math.min(100, (100 * req) / alloc) : 0;
  const usedPct = alloc > 0 ? Math.min(100, (100 * used) / alloc) : 0;

  const reqBar = el("div", "bar-req");
  reqBar.style.width = `${reqPct.toFixed(1)}%`;
  const usedBar = el("div", `bar-used ${usedPct > 85 ? "crit" : usedPct > 65 ? "high" : ""}`);
  usedBar.style.width = `${usedPct.toFixed(1)}%`;

  track.appendChild(reqBar);
  track.appendChild(usedBar);
  block.appendChild(track);
  return block;
}

export function renderNodes() {
  const container = document.getElementById("nodesContainer");
  if (!container || !appState.snapshot) return;
  container.textContent = "";

  for (const n of appState.snapshot.nodes || []) {
    const card = el("button", `node-card ${n.ready ? "" : "not-ready"}`);
    card.type = "button";
    card.addEventListener("click", () => openDetailModal("node", n.name));

    const top = el("div", "node-card-top");
    const left = el("div");
    left.appendChild(el("div", "node-title", n.name));
    left.appendChild(el("div", "node-meta", `${(n.roles || []).join(",")} • ${n.internal_ip || "no-ip"} • ${n.pod_count} pods`));
    top.appendChild(left);

    const badge = el("span", `pill ${n.ready ? "ok" : "disconnected"}`, n.ready ? "Ready" : "NotReady");
    top.appendChild(badge);
    card.appendChild(top);

    card.appendChild(makeStackedBar("CPU", n.used_cpu_m, n.requests_cpu_m, n.allocatable_cpu_m, n.limits_cpu_m, "m"));
    card.appendChild(makeStackedBar("Mem", n.used_mem_mib, n.requests_mem_mib, n.allocatable_mem_mib, n.limits_mem_mib, "Mi"));

    container.appendChild(card);
  }
}

// ---------------------------------------------------------------------------
// 4. Pod Map with Color + Icon + Ghost Trail + Accessible Tooltip
// ---------------------------------------------------------------------------
const tooltipEl = document.getElementById("podTooltip");

function showPodTooltip(pod, triggerEl, isGhost = false) {
  if (!tooltipEl) return;
  tooltipEl.textContent = "";
  const lines = [
    `${pod.name}${isGhost ? " (GHOST)" : ""}`,
    `State: ${isGhost ? "Removed/Rescheduled" : pod.state_badge} | Node: ${pod.node_name || "Pending"}`,
    `Image Tag: ${pod.image_tag || "--"} | Model: ${pod.tf_serving ? `v${pod.tf_serving.model_version || "?"} (${pod.tf_serving.model_state})` : "--"}`,
    `CPU: ${pod.used_cpu_m}m (Req ${pod.requests_cpu_m}m / Lim ${pod.limits_cpu_m}m)`,
    `Mem: ${pod.used_mem_mib}Mi (Req ${pod.requests_mem_mib}Mi / Lim ${pod.limits_mem_mib}Mi)`,
    `Restarts: ${pod.restarts} | Age: ${formatAge(pod.creation_timestamp)}`,
  ];
  for (const ln of lines) tooltipEl.appendChild(el("div", "", ln));

  const rect = triggerEl.getBoundingClientRect();
  tooltipEl.classList.remove("hidden");
  const top = Math.max(8, rect.top - tooltipEl.offsetHeight - 8);
  const left = Math.min(window.innerWidth - tooltipEl.offsetWidth - 12, Math.max(8, rect.left));
  tooltipEl.style.top = `${top < 8 ? rect.bottom + 8 : top}px`;
  tooltipEl.style.left = `${left}px`;
  triggerEl.setAttribute("aria-describedby", "podTooltip");
}

function hidePodTooltip(triggerEl) {
  if (tooltipEl) tooltipEl.classList.add("hidden");
  if (triggerEl) triggerEl.removeAttribute("aria-describedby");
}

export function renderPodMap() {
  const container = document.getElementById("podMapContainer");
  if (!container || !appState.snapshot) return;
  container.textContent = "";

  const groups = new Map();
  for (const n of appState.snapshot.nodes || []) {
    groups.set(n.name, { ready: n.ready, pods: [], ghosts: [] });
  }
  groups.set("Unscheduled", { ready: true, pods: [], ghosts: [] });

  for (const p of appState.snapshot.pods || []) {
    const key = p.node_name && groups.has(p.node_name) ? p.node_name : "Unscheduled";
    groups.get(key).pods.push(p);
  }
  for (const g of appState.ghostPods.values()) {
    const key = g.pod.node_name && groups.has(g.pod.node_name) ? g.pod.node_name : "Unscheduled";
    groups.get(key).ghosts.push(g);
  }

  for (const [nodeName, grp] of groups.entries()) {
    if (nodeName === "Unscheduled" && grp.pods.length === 0 && grp.ghosts.length === 0) continue;

    const box = el("div", "pod-node-group");
    const hdr = el("div", "pod-node-group-hdr");
    hdr.appendChild(el("span", "", nodeName));
    hdr.appendChild(el("span", "", `${grp.pods.length} active`));
    box.appendChild(hdr);

    const tiles = el("div", "pod-tiles");
    if (grp.pods.length === 0 && grp.ghosts.length === 0) {
      tiles.appendChild(el("span", "sub-note", "No pods scheduled"));
    }

    for (const p of grp.pods) {
      const state = p.state_badge || "Pending";
      const icon = STATE_ICONS[state] || "•";
      const shortPod = p.name.split("-").slice(-1)[0];
      const tile = el("button", `pod-tile state-${state}`);
      tile.type = "button";
      tile.appendChild(el("span", "pod-icon", icon));
      tile.appendChild(el("span", "", `${shortPod} (${p.image_tag})`));

      tile.addEventListener("mouseenter", () => showPodTooltip(p, tile, false));
      tile.addEventListener("mouseleave", () => hidePodTooltip(tile));
      tile.addEventListener("focus", () => showPodTooltip(p, tile, false));
      tile.addEventListener("blur", () => hidePodTooltip(tile));
      tile.addEventListener("click", () => openDetailModal("pod", p.name));
      tiles.appendChild(tile);
    }

    for (const g of grp.ghosts) {
      const p = g.pod;
      const shortPod = p.name.split("-").slice(-1)[0];
      const ago = Math.round((Date.now() - g.removedAt) / 1000);
      const tile = el("button", "pod-tile state-Ghost");
      tile.type = "button";
      tile.appendChild(el("span", "pod-icon", STATE_ICONS.Ghost));
      tile.appendChild(el("span", "", `${shortPod} (-${ago}s)`));
      tile.addEventListener("mouseenter", () => showPodTooltip(p, tile, true));
      tile.addEventListener("mouseleave", () => hidePodTooltip(tile));
      tiles.appendChild(tile);
    }

    box.appendChild(tiles);
    container.appendChild(box);
  }
}

// ---------------------------------------------------------------------------
// 5. Workload, HPA & Rollout Progress Panel
// ---------------------------------------------------------------------------
export function renderWorkloadPanel() {
  const container = document.getElementById("workloadContainer");
  const imgNote = document.getElementById("workloadImage");
  if (!container || !appState.snapshot) return;
  container.textContent = "";

  const wl = appState.snapshot.workloads || {};
  const dep = (wl.deployments || [])[0];
  const hpa = (wl.hpas || [])[0];
  const rsList = (wl.replicasets || []).filter((r) => r.desired_replicas > 0 || r.ready_replicas > 0);

  if (imgNote) imgNote.textContent = dep && dep.image ? dep.image : "No active deployment";

  // Box 1: Deployment Replicas
  const b1 = el("div", "wl-box");
  b1.appendChild(el("div", "wl-title", "Deployment Replicas"));
  if (dep) {
    const stats = el("div", "wl-stats");
    for (const [k, v] of [
      ["Desired", dep.desired_replicas],
      ["Current", dep.current_replicas ?? dep.ready_replicas],
      ["Ready", dep.ready_replicas],
      ["Updated", dep.updated_replicas],
    ]) {
      const s = el("span", "wl-stat");
      s.appendChild(el("strong", "", v));
      s.appendChild(document.createTextNode(` ${k}`));
      stats.appendChild(s);
    }
    b1.appendChild(stats);
  } else {
    b1.appendChild(el("div", "sub-note", "No deployment detected"));
  }
  container.appendChild(b1);

  // Box 2: HPA CPU vs Target
  const b2 = el("div", "wl-box");
  b2.appendChild(el("div", "wl-title", "HPA v2 Autoscaler"));
  if (hpa) {
    const curCpu = hpa.current_cpu_pct ?? 0;
    const tgtCpu = hpa.target_cpu_pct ?? 50;
    b2.appendChild(el("div", "sub-note", `CPU: ${hpa.current_cpu_pct ?? "--"}% vs Target: ${tgtCpu}% | Min: ${hpa.min_replicas} / Max: ${hpa.max_replicas}`));

    const gauge = el("div", "hpa-gauge");
    const maxScale = Math.max(100, tgtCpu * 2, curCpu * 1.1);
    const fill = el("div", `hpa-fill ${curCpu > tgtCpu ? "above-target" : ""}`);
    fill.style.width = `${Math.min(100, (100 * curCpu) / maxScale).toFixed(1)}%`;
    const tgtLine = el("div", "hpa-target-line");
    tgtLine.style.insetInlineStart = `${Math.min(98, (100 * tgtCpu) / maxScale).toFixed(1)}%`;
    gauge.appendChild(fill);
    gauge.appendChild(tgtLine);
    b2.appendChild(gauge);

    const lastScale = appState.events.find((e) => e.reason === "SuccessfulRescale" || e.reason === "ScalingReplicaSet");
    b2.appendChild(el("div", "sub-note", lastScale ? `Last scale (${formatTime(lastScale.source_ts)}): ${lastScale.message.slice(0, 68)}` : "No recent scale events"));
  } else {
    b2.appendChild(el("div", "sub-note", "HPA disabled (static overlay)"));
  }
  container.appendChild(b2);

  // Box 3: Rollout Progress (Old vs New ReplicaSets)
  const b3 = el("div", "wl-box");
  b3.appendChild(el("div", "wl-title", "Rollout Progress (ReplicaSets)"));
  if (rsList.length === 0) {
    b3.appendChild(el("div", "sub-note", "No active ReplicaSets"));
  } else {
    const sorted = [...rsList].sort((a, b) => Number(b.revision || 0) - Number(a.revision || 0));
    sorted.forEach((rs, idx) => {
      const role = sorted.length > 1 ? (idx === 0 ? "NEW" : "OLD") : "ACTIVE";
      const tag = rs.image && rs.image.includes(":") ? rs.image.split(":").pop() : "--";
      b3.appendChild(el("div", "sub-note", `[${role} rev ${rs.revision || "?"}] ${tag}: ${rs.ready_replicas}/${rs.desired_replicas} ready`));
    });
  }
  container.appendChild(b3);
}

// ---------------------------------------------------------------------------
// 6. Event Timeline
// ---------------------------------------------------------------------------
function classifyEvent(ev) {
  const r = ev.reason || "";
  if (ev.source === "dashboard action") return "action";
  if (ev.type === "Warning" || r === "Unhealthy" || r === "NodeNotReady" || r === "ServiceDown") return "warning";
  if (r === "ScalingReplicaSet" || r === "SuccessfulRescale") return "scaling";
  if (r === "Scheduled" || r === "Pulled" || r === "Started" || r === "Killing") return "scheduling";
  if (r === "Rollout" || r === "ScalingReplicaSet") return "rollout";
  return "other";
}

export function renderEvents() {
  const container = document.getElementById("eventsContainer");
  if (!container) return;
  container.textContent = "";

  const filter = appState.eventFilter;
  const filtered = appState.events.filter((ev) => {
    if (filter === "all") return true;
    if (filter === "rollout") {
      const msg = (ev.message || "").toLowerCase();
      return ev.reason === "ScalingReplicaSet" || msg.includes("replicaset") || ev.reason === "Killing";
    }
    return classifyEvent(ev) === filter;
  });

  if (!filtered.length) {
    container.appendChild(el("div", "sub-note", "No matching events in buffer."));
    return;
  }

  for (const ev of filtered.slice(0, 80)) {
    const cls = classifyEvent(ev);
    const evSec = Math.floor(Date.parse(ev.source_ts) / 1000) || Math.floor(ev.ts || 0);
    const isHl = appState.highlightedTs && Math.abs(appState.highlightedTs - evSec) <= 2;

    const row = el("div", `event-row ${ev.type === "Warning" ? "Warning" : cls === "scaling" ? "Scaling" : cls === "action" ? "Action" : ""} ${isHl ? "highlighted" : ""}`);
    row.appendChild(el("span", "sub-note", formatTime(ev.source_ts || ev.ts)));
    row.appendChild(el("span", "", ev.source === "dashboard action" ? `dashboard action: ${ev.reason || "Action"}` : (ev.reason || ev.type)));
    row.appendChild(el("span", "sub-note", ev.object_ref || "--"));
    row.appendChild(el("span", "", ev.message || ""));

    row.addEventListener("click", () => {
      appState.highlightedTs = evSec;
      notify();
    });
    container.appendChild(row);
  }
}

// ---------------------------------------------------------------------------
// 7. Native <dialog> Node / Pod Inspector
// ---------------------------------------------------------------------------
let _miniChart = null;

export function openDetailModal(type, name) {
  const dialog = document.getElementById("detailDialog");
  const title = document.getElementById("detailDialogTitle");
  const body = document.getElementById("detailDialogBody");
  if (!dialog || !appState.snapshot) return;

  if (_miniChart) {
    _miniChart.destroy();
    _miniChart = null;
  }
  body.textContent = "";

  if (type === "node") {
    const n = (appState.snapshot.nodes || []).find((x) => x.name === name);
    if (!n) return;
    title.textContent = `Node Inspector: ${n.name}`;
    const kvs = [
      ["Status", n.ready ? "Ready" : "NotReady"],
      ["Roles", (n.roles || []).join(", ")],
      ["Internal IP", n.internal_ip || "--"],
      ["Pod Count", n.pod_count],
      ["CPU Used / Req / Alloc", `${n.used_cpu_m}m / ${n.requests_cpu_m}m / ${n.allocatable_cpu_m}m`],
      ["Mem Used / Req / Alloc", `${n.used_mem_mib}Mi / ${n.requests_mem_mib}Mi / ${n.allocatable_mem_mib}Mi`],
    ];
    const grid = el("div", "detail-kv");
    for (const [k, v] of kvs) {
      const box = el("div", "kv-box");
      box.appendChild(el("div", "kv-k", k));
      box.appendChild(el("div", "kv-v", v));
      grid.appendChild(box);
    }
    body.appendChild(grid);

    const chartMount = el("div", "chart-mount");
    body.appendChild(el("div", "chart-title", "Node CPU History (% of Allocatable)"));
    body.appendChild(chartMount);
    if (!dialog.open) dialog.showModal();
    _miniChart = renderDetailMiniChart(chartMount, `${n.name} CPU %`, appState.series.nodeCpuPct.get(n.name) || [], "#38bdf8");
  } else if (type === "pod") {
    const p = (appState.snapshot.pods || []).find((x) => x.name === name);
    if (!p) return;
    title.textContent = `Pod Inspector: ${p.name}`;
    const tf = p.tf_serving || {};
    const kvs = [
      ["Lifecycle State", p.state_badge],
      ["Node", p.node_name || "Pending"],
      ["Image Tag", p.image_tag],
      ["Model Version / State", tf.model_version ? `v${tf.model_version} (${tf.model_state})` : "--"],
      ["TF Serving OK Count", tf.request_count_ok ?? "--"],
      ["TF Serving RPS", tf.rps ?? "--"],
      ["CPU Used / Req / Lim", `${p.used_cpu_m}m / ${p.requests_cpu_m}m / ${p.limits_cpu_m}m`],
      ["Mem Used / Req / Lim", `${p.used_mem_mib}Mi / ${p.requests_mem_mib}Mi / ${p.limits_mem_mib}Mi`],
      ["Restarts / Age", `${p.restarts} / ${formatAge(p.creation_timestamp)}`],
    ];
    const grid = el("div", "detail-kv");
    for (const [k, v] of kvs) {
      const box = el("div", "kv-box");
      box.appendChild(el("div", "kv-k", k));
      box.appendChild(el("div", "kv-v", v));
      grid.appendChild(box);
    }
    body.appendChild(grid);

    const chartMount = el("div", "chart-mount");
    body.appendChild(el("div", "chart-title", "Pod CPU Usage History (millicores)"));
    body.appendChild(chartMount);
    if (!dialog.open) dialog.showModal();
    _miniChart = renderDetailMiniChart(chartMount, `${p.name} CPU (m)`, appState.series.podCpuM.get(p.name) || [], "#10b981");
  }
}
