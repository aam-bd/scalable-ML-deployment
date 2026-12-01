// Plain 2-second polling frontend for Simple Live Dashboard (zero external libraries).

const SERIES_COLORS = ["#38bdf8", "#10b981", "#f59e0b", "#a855f7", "#ec4899"];
const LEVEL_ICONS = { OK: "✓", INFO: "ℹ", WARN: "⚠", ISSUE: "✖" };

function el(tag, cls, text) {
  const node = document.createElement(tag);
  if (cls) node.className = cls;
  if (text !== undefined && text !== null) node.textContent = String(text);
  return node;
}

// Draw a simple crisp line or step chart onto a canvas (supports null gaps honestly).
function drawChart(canvasId, seriesList, yLabelSuffix, isStep = false, minTop = 5) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const allVals = [];
  for (const s of seriesList) {
    for (const v of s.values) {
      if (v !== null && v !== undefined && Number.isFinite(v)) allVals.push(v);
    }
  }
  const nPts = seriesList[0]?.values?.length || 0;
  if (nPts < 2 || allVals.length === 0) {
    ctx.fillStyle = "#64748b";
    ctx.font = "12px monospace";
    ctx.fillText("Waiting for samples...", 16, h / 2);
    return;
  }

  const maxY = Math.max(minTop, Math.ceil(Math.max(...allVals) * 1.18));
  const pad = { l: 42, r: 10, t: 16, b: 18 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  // Grid & Y labels
  ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
  ctx.fillStyle = "#94a3b8";
  ctx.font = "10px monospace";
  for (let i = 0; i <= 2; i++) {
    const frac = i / 2;
    const y = pad.t + ph * (1 - frac);
    ctx.beginPath();
    ctx.moveTo(pad.l, y);
    ctx.lineTo(pad.l + pw, y);
    ctx.stroke();
    ctx.fillText(`${Math.round(maxY * frac)}${yLabelSuffix}`, 4, y + 3);
  }

  // Series lines (never connect across null outages)
  seriesList.forEach((s, idx) => {
    ctx.save();
    ctx.strokeStyle = s.color || SERIES_COLORS[idx % SERIES_COLORS.length];
    ctx.lineWidth = 2;
    if (s.dashed) ctx.setLineDash([5, 4]);
    ctx.beginPath();
    let started = false;
    let prevX = 0;
    let prevY = 0;
    s.values.forEach((v, i) => {
      if (v === null || v === undefined) {
        started = false;
        return;
      }
      const x = pad.l + (i / (nPts - 1)) * pw;
      const y = pad.t + ph * (1 - Math.max(0, Math.min(maxY, v)) / maxY);
      if (!started) {
        ctx.moveTo(x, y);
        started = true;
      } else {
        if (isStep) ctx.lineTo(x, prevY);
        ctx.lineTo(x, y);
      }
      prevX = x;
      prevY = y;
    });
    ctx.stroke();
    ctx.restore();
  });

  // Top-right compact legend
  let lx = pad.l + 4;
  ctx.font = "10px monospace";
  seriesList.forEach((s, idx) => {
    ctx.fillStyle = s.color || SERIES_COLORS[idx % SERIES_COLORS.length];
    ctx.fillText(`■ ${s.name}`, lx, 11);
    lx += ctx.measureText(`■ ${s.name}`).width + 12;
  });
}

function renderGraphs(ticks) {
  if (!ticks || !ticks.length) return;
  // Build unique sorted pod keys seen across the 10-minute window
  const rpsKeys = new Set();
  const cpuKeys = new Set();
  for (const tk of ticks) {
    Object.keys(tk.rps_per_pod || {}).forEach((k) => rpsKeys.add(k));
    Object.keys(tk.cpu_per_pod || {}).forEach((k) => cpuKeys.add(k));
  }

  const rpsSeries = Array.from(rpsKeys).sort().map((pod, i) => ({
    name: pod,
    color: SERIES_COLORS[i % SERIES_COLORS.length],
    values: ticks.map((t) => t.rps_per_pod?.[pod] ?? null),
  }));
  if (!rpsSeries.length) rpsSeries.push({ name: "total", color: "#38bdf8", values: ticks.map((t) => t.total_rps) });
  drawChart("gRps", rpsSeries, "", false, 10);

  drawChart("gResp", [{ name: "probe", color: "#f59e0b", values: ticks.map((t) => t.resp_ms) }], "ms", false, 50);

  const cpuSeries = Array.from(cpuKeys).sort().map((pod, i) => ({
    name: pod,
    color: SERIES_COLORS[i % SERIES_COLORS.length],
    values: ticks.map((t) => t.cpu_per_pod?.[pod] ?? null),
  }));
  if (!cpuSeries.length) cpuSeries.push({ name: "waiting", color: "#64748b", values: ticks.map(() => null) });
  drawChart("gCpu", cpuSeries, "%", false, 100);

  drawChart(
    "gPods",
    [
      { name: "ready", color: "#10b981", values: ticks.map((t) => t.ready_pods) },
      { name: "autoscaler target", color: "#a855f7", dashed: true, values: ticks.map((t) => t.hpa_desired) },
    ],
    "",
    true,
    5
  );
}

function renderState(data) {
  // 1. Health Banner
  const hb = document.getElementById("healthBanner");
  const hColor = (data.health?.color || "YELLOW").toLowerCase();
  hb.className = `health-banner ${hColor}`;
  const hIcon = hColor === "green" ? "✓ HEALTHY" : hColor === "red" ? "✖ UNHEALTHY" : "⚠ DEGRADED";
  document.getElementById("healthBadge").textContent = hIcon;
  document.getElementById("healthMsg").textContent = data.health?.message || "";
  const sw = document.getElementById("sourcesWarn");
  sw.textContent = data.sources_warning || "";
  sw.classList.toggle("hidden", !data.sources_warning);

  // 2. Summary Numbers
  const s = data.summary || {};
  document.getElementById("sumNodes").textContent = s.nodes_up ?? "no data";
  document.getElementById("sumPods").textContent = s.pods_ready ?? "no data";
  document.getElementById("sumRps").textContent = s.rps !== null && s.rps !== undefined ? `${s.rps}` : "no data";
  document.getElementById("sumResp").textContent = s.response_ms !== null && s.response_ms !== undefined ? `${s.response_ms} ms` : "no data";
  document.getElementById("sumErr").textContent = String(s.errors_1m ?? 0);

  // 3. Nodes and Pods
  const ng = document.getElementById("nodesGrid");
  ng.textContent = "";
  for (const node of data.nodes || []) {
    const card = el("div", `node-card ${node.ready ? (node.serving_now ? "serving" : "") : "down"}`);
    const head = el("div", "node-head");
    head.appendChild(el("span", "", `${node.name}${node.role === "control-plane" ? " (control plane)" : ""}`));
    head.appendChild(el("span", `badge ${node.ready ? "ok" : "err"}`, node.ready ? (node.serving_now ? "Ready • Serving" : "Ready") : "Not Ready"));
    card.appendChild(head);

    const wrap = el("div", "pods-wrap");
    if (!node.pods.length) {
      wrap.appendChild(el("span", "caption", node.role === "control-plane" ? "Runs Kubernetes control plane" : "No pods running here"));
    } else {
      for (const p of node.pods) {
        const chip = el("div", `pod-chip ${p.state}`);
        const dot = el("span", `serving-dot ${p.serving_now ? "active" : ""}`);
        dot.title = p.serving_now ? "Serving requests right now" : "Idle";
        const hitsTxt = p.hits !== null && p.hits !== undefined ? p.hits.toLocaleString() : "no data";
        const cpuTxt = p.cpu_pct !== null && p.cpu_pct !== undefined ? `${p.cpu_pct}% CPU` : "--";
        chip.append(dot, el("span", "", `${p.short} (${p.state}) • hits: ${hitsTxt} • ${cpuTxt}`));
        wrap.appendChild(chip);
      }
    }
    card.appendChild(wrap);
    ng.appendChild(card);
  }

  // 4. Graphs
  renderGraphs(data.graphs || []);

  // 5. Demo Load Status
  const dl = data.demo_load || {};
  document.querySelectorAll("[data-preset]").forEach((btn) => {
    const active = dl.active && dl.preset && btn.dataset.preset === dl.preset.toLowerCase();
    btn.classList.toggle("active", Boolean(active));
    btn.disabled = Boolean(dl.active);
  });
  document.getElementById("stopLoadBtn").disabled = !dl.active;
  document.getElementById("loadStatus").textContent = dl.active
    ? `Demo load: ${dl.preset}, running, ${dl.seconds_left} s left, ${dl.rps_sent} requests/sec sent, ${dl.failed} failed (DEMO LOAD, not a benchmark)`
    : "Idle — DEMO LOAD, not a benchmark (fixed 60 s run, stops if >20% fail)";

  // 6. System Log & User Activity Log
  const sysEl = document.getElementById("sysLog");
  sysEl.textContent = "";
  for (const row of data.system_log || []) {
    const r = el("div", `log-row ${row.level}`);
    r.append(el("span", "", row.ts), el("span", "", `${LEVEL_ICONS[row.level] || "•"} ${row.level}`), el("span", "", row.text));
    sysEl.appendChild(r);
  }

  const ua = data.user_activity || {};
  document.getElementById("userCounters").textContent = `Visitors: ${ua.visitors || 0}   Predictions: ${ua.predictions || 0}   Last: ${ua.last_class || "--"}`;
  const usrEl = document.getElementById("userLog");
  usrEl.textContent = "";
  for (const row of ua.lines || []) {
    const r = el("div", "log-row user");
    r.append(el("span", "", row.ts), el("span", "", row.text));
    usrEl.appendChild(r);
  }

  const host = window.location.hostname || "127.0.0.1";
  document.getElementById("clsLink").textContent = `http://${host}:${data.classifier_port || 8091}`;
}

async function poll() {
  try {
    const resp = await fetch("/api/state");
    if (resp.ok) renderState(await resp.json());
  } catch (e) {
    document.getElementById("healthBanner").className = "health-banner red";
    document.getElementById("healthBadge").textContent = "✖ DISCONNECTED";
    document.getElementById("healthMsg").textContent = "Cannot reach dashboard backend on 127.0.0.1:8090";
  }
}

document.querySelectorAll("[data-preset]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    await fetch("/api/load/start", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ preset: btn.dataset.preset }),
    });
    poll();
  });
});

document.getElementById("stopLoadBtn").addEventListener("click", async () => {
  await fetch("/api/load/stop", { method: "POST" });
  poll();
});

poll();
setInterval(poll, 2000);
