// Controller-Only Visual Load Tester UI: form validation, schedule preview, synced uPlots, and exports.

import { appState } from "./state.js";

const TOKEN_STORAGE_KEY = "sicip_dashboard_controller_token";
const SCENE_CLASSES = ["buildings", "forest", "glacier", "mountain", "sea", "street"];

const lgState = {
  initialized: false,
  config: null,
  runsLoaded: false,
  selectedRunId: null,
  displayedSummary: null,
  plots: {},
};

function getToken() {
  const inp = document.getElementById("lgTokenInput");
  const val = (inp ? inp.value : "").trim();
  if (val) sessionStorage.setItem(TOKEN_STORAGE_KEY, val);
  return val || sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

function setStatusMsg(text, isError = false) {
  const el = document.getElementById("lgFormStatus");
  if (!el) return;
  el.textContent = text || "";
  el.style.color = isError ? "#fca5a5" : "#fcd34d";
}

function parseCustomPoints(str) {
  return String(str || "")
    .split(",")
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const [tStr, vStr] = part.split(":").map((x) => Number(x.trim()));
      return [tStr, vStr];
    })
    .filter(([t, v]) => Number.isFinite(t) && Number.isFinite(v))
    .sort((a, b) => a[0] - b[0]);
}

function readFormPayload() {
  const loopMode = document.getElementById("lgLoopMode")?.value || "open";
  const pattern = document.getElementById("lgPattern")?.value || "constant";
  const durationSec = Number(document.getElementById("lgDuration")?.value || 30);
  const baseLevel = Number(document.getElementById("lgBaseLevel")?.value || 10);
  const peakLevel = Number(document.getElementById("lgPeakLevel")?.value || 20);
  const stepCount = Number(document.getElementById("lgStepCount")?.value || 4);
  const spikeStartSec = Number(document.getElementById("lgSpikeStart")?.value || 10);
  const spikeDurationSec = Number(document.getElementById("lgSpikeDur")?.value || 5);
  const sinePeriodSec = Number(document.getElementById("lgSinePeriod")?.value || 20);
  const thinkTimeMs = Number(document.getElementById("lgThinkTime")?.value || 0);
  const signature = document.getElementById("lgSignature")?.value || "serving_default";
  const classFilter = document.getElementById("lgClassFilter")?.value || "balanced";
  const keepAlive = Boolean(document.getElementById("lgKeepAlive")?.checked);
  const customPoints = pattern === "custom" ? parseCustomPoints(document.getElementById("lgCustomPoints")?.value) : [];

  return {
    loop_mode: loopMode,
    pattern,
    duration_sec: durationSec,
    base_level: baseLevel,
    peak_level: peakLevel,
    step_count: stepCount,
    spike_start_sec: spikeStartSec,
    spike_duration_sec: spikeDurationSec,
    sine_period_sec: sinePeriodSec,
    custom_points: customPoints,
    think_time_ms: thinkTimeMs,
    signature,
    class_filter: classFilter,
    keep_alive: keepAlive,
  };
}

function evalScheduleAt(cfg, tSec) {
  const dur = Math.max(1, cfg.duration_sec);
  const t = Math.max(0, Math.min(dur, tSec));
  switch (cfg.pattern) {
    case "constant":
      return cfg.base_level;
    case "ramp":
      return cfg.base_level + (cfg.peak_level - cfg.base_level) * (t / dur);
    case "step": {
      const steps = Math.max(2, cfg.step_count);
      const idx = Math.min(steps - 1, Math.floor((t / dur) * steps));
      return cfg.base_level + (cfg.peak_level - cfg.base_level) * (idx / (steps - 1));
    }
    case "spike":
      return t >= cfg.spike_start_sec && t <= cfg.spike_start_sec + cfg.spike_duration_sec
        ? cfg.peak_level
        : cfg.base_level;
    case "sine": {
      const period = Math.max(4, cfg.sine_period_sec);
      const wave = 0.5 * (1 - Math.cos((2 * Math.PI * t) / period));
      const low = Math.min(cfg.base_level, cfg.peak_level);
      const high = Math.max(cfg.base_level, cfg.peak_level);
      return low + (high - low) * wave;
    }
    case "custom": {
      const pts = cfg.custom_points || [];
      if (!pts.length) return cfg.base_level;
      if (t <= pts[0][0]) return pts[0][1];
      if (t >= pts[pts.length - 1][0]) return pts[pts.length - 1][1];
      for (let i = 0; i < pts.length - 1; i++) {
        const [t0, v0] = pts[i];
        const [t1, v1] = pts[i + 1];
        if (t >= t0 && t <= t1) {
          return t1 === t0 ? v1 : v0 + ((v1 - v0) * (t - t0)) / (t1 - t0);
        }
      }
      return pts[pts.length - 1][1];
    }
    default:
      return cfg.base_level;
  }
}

function getSchedulePeak(cfg) {
  let maxVal = 0;
  for (let i = 0; i <= 60; i++) {
    const t = (cfg.duration_sec * i) / 60;
    maxVal = Math.max(maxVal, evalScheduleAt(cfg, t));
  }
  return maxVal;
}

function drawSchedulePreview() {
  const canvas = document.getElementById("lgPreviewCanvas");
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);

  const cfg = readFormPayload();
  const caps = lgState.config?.caps || { max_rps: 250, max_users: 32, confirm_rps: 80 };
  const cap = cfg.loop_mode === "open" ? caps.max_rps : caps.max_users;
  const pad = { l: 32, r: 8, t: 8, b: 16 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  // Threshold reference line in open-loop mode
  if (cfg.loop_mode === "open" && caps.confirm_rps <= cap) {
    const yWarn = pad.t + ph * (1 - caps.confirm_rps / cap);
    ctx.save();
    ctx.strokeStyle = "rgba(245, 158, 11, 0.55)";
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(pad.l, yWarn);
    ctx.lineTo(pad.l + pw, yWarn);
    ctx.stroke();
    ctx.restore();
  }

  ctx.save();
  ctx.strokeStyle = "#38bdf8";
  ctx.lineWidth = 2;
  ctx.beginPath();
  for (let i = 0; i <= 80; i++) {
    const frac = i / 80;
    const t = cfg.duration_sec * frac;
    const val = Math.min(cap, Math.max(0, evalScheduleAt(cfg, t)));
    const x = pad.l + pw * frac;
    const y = pad.t + ph * (1 - val / Math.max(1, cap));
    if (i === 0) ctx.moveTo(x, y);
    else ctx.lineTo(x, y);
  }
  ctx.stroke();
  ctx.restore();

  if (cfg.pattern === "custom") {
    ctx.fillStyle = "#fde68a";
    for (const [t, val] of cfg.custom_points) {
      const x = pad.l + pw * (Math.max(0, Math.min(cfg.duration_sec, t)) / Math.max(1, cfg.duration_sec));
      const y = pad.t + ph * (1 - Math.max(0, Math.min(cap, val)) / Math.max(1, cap));
      ctx.beginPath();
      ctx.arc(x, y, 3.2, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  ctx.fillStyle = "#94a3b8";
  ctx.font = "10px monospace";
  ctx.fillText(String(cap), 4, pad.t + 8);
  ctx.fillText("0", 14, h - pad.b);
  ctx.fillText(`0s`, pad.l, h - 3);
  ctx.fillText(`${cfg.duration_sec}s`, w - 30, h - 3);
}

function syncDynamicFieldBounds() {
  const cfg = readFormPayload();
  const caps = lgState.config?.caps || { max_rps: 250, max_users: 32, max_duration_sec: 300, confirm_rps: 80 };
  const cap = cfg.loop_mode === "open" ? caps.max_rps : caps.max_users;
  const unit = cfg.loop_mode === "open" ? "RPS" : "Users";

  const baseLabel = document.getElementById("lgBaseLabel");
  const peakLabel = document.getElementById("lgPeakLabel");
  if (baseLabel) baseLabel.textContent = `Base ${unit}`;
  if (peakLabel) peakLabel.textContent = `Peak / End ${unit}`;

  for (const id of ["lgBaseRange", "lgBaseLevel", "lgPeakRange", "lgPeakLevel"]) {
    const el = document.getElementById(id);
    if (el) {
      el.max = String(cap);
      if (Number(el.value) > cap) el.value = String(cap);
    }
  }

  document.getElementById("lgThinkTimeWrap")?.classList.toggle("hidden", cfg.loop_mode !== "closed");
  document.getElementById("lgStepCountWrap")?.classList.toggle("hidden", cfg.pattern !== "step");
  document.getElementById("lgSpikeStartWrap")?.classList.toggle("hidden", cfg.pattern !== "spike");
  document.getElementById("lgSpikeDurWrap")?.classList.toggle("hidden", cfg.pattern !== "spike");
  document.getElementById("lgSinePeriodWrap")?.classList.toggle("hidden", cfg.pattern !== "sine");
  document.getElementById("lgCustomPointsWrap")?.classList.toggle("hidden", cfg.pattern !== "custom");

  const capHint = document.getElementById("lgCapHint");
  if (capHint) {
    capHint.textContent = `Caps: max ${caps.max_rps} RPS / ${caps.max_users} users / ${caps.max_duration_sec}s | Confirm >= ${caps.confirm_rps} RPS | Auto-stop > ${caps.error_stop_pct || 20}% err (${caps.error_stop_window_sec || 10}s)`;
  }
  drawSchedulePreview();
}

function validateFormControls() {
  const tokenEl = document.getElementById("lgTokenInput");
  if (tokenEl) {
    tokenEl.setCustomValidity(getToken() ? "" : "Controller token is required to start load tests.");
  }

  const customEl = document.getElementById("lgCustomPoints");
  if (customEl) {
    const pattern = document.getElementById("lgPattern")?.value;
    if (pattern === "custom") {
      const pts = parseCustomPoints(customEl.value);
      customEl.setCustomValidity(pts.length >= 2 ? "" : "Enter at least 2 valid time:level points.");
    } else {
      customEl.setCustomValidity("");
    }
  }

  const form = document.getElementById("loadgenForm");
  if (!form) return false;
  if (!form.checkValidity()) {
    const firstInvalid = form.querySelector(":invalid");
    if (firstInvalid) {
      firstInvalid.focus();
      setStatusMsg(firstInvalid.validationMessage || "Check highlighted form field.", true);
    }
    return false;
  }
  return true;
}

async function fetchConfigAndRuns() {
  try {
    const [cfgResp, runsResp] = await Promise.all([
      fetch("/api/loadtest/config"),
      fetch("/api/loadtest/runs?limit=20"),
    ]);
    if (cfgResp.ok) {
      lgState.config = await cfgResp.json();
      const targetHint = document.getElementById("lgTargetHint");
      if (targetHint) targetHint.textContent = `Target: ${lgState.config.target_url}`;
      const durEl = document.getElementById("lgDuration");
      if (durEl) durEl.max = String(lgState.config.caps.max_duration_sec);
      syncDynamicFieldBounds();
    }
    if (runsResp.ok) {
      const data = await runsResp.json();
      populateRunsSelect(data.runs || []);
      const params = new URLSearchParams(window.location.search);
      const deepRun = params.get("run");
      if (deepRun) {
        const sel = document.getElementById("lgRunSelect");
        if (sel) sel.value = deepRun;
        lgState.selectedRunId = deepRun;
        updateExportButtonsState();
        const rResp = await fetch(`/api/loadtest/runs/${encodeURIComponent(deepRun)}`);
        if (rResp.ok) {
          lgState.displayedSummary = await rResp.json();
          renderLoadgenSnapshot(lgState.displayedSummary);
        }
      }
    }
  } catch (e) {
    console.warn("Loadgen config fetch warning:", e);
  }
}

function populateRunsSelect(runs) {
  const sel = document.getElementById("lgRunSelect");
  if (!sel) return;
  const current = sel.value;
  sel.textContent = "";
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = runs.length ? `Saved DEMO LOAD runs (${runs.length})` : "No saved runs yet";
  sel.appendChild(placeholder);
  for (const r of runs) {
    const opt = document.createElement("option");
    opt.value = r.run_id;
    const tot = r.totals || {};
    opt.textContent = `${r.run_id} [${r.status}] ${tot.requests || 0} req @ ${tot.avg_rps || 0} RPS`;
    sel.appendChild(opt);
  }
  if (current) sel.value = current;
  updateExportButtonsState();
}

function updateExportButtonsState() {
  const sel = document.getElementById("lgRunSelect");
  const runId = sel?.value || lgState.selectedRunId;
  const enabled = Boolean(runId);
  for (const id of ["lgExportJsonBtn", "lgExportCsvBtn", "lgExportPngBtn"]) {
    const btn = document.getElementById(id);
    if (btn) btn.disabled = !enabled;
  }
}

async function startLoadTestConfirmed(payload) {
  const token = getToken();
  setStatusMsg("Starting DEMO LOAD...");
  try {
    const resp = await fetch("/api/loadtest/start", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Controller-Token": token,
      },
      body: JSON.stringify(payload),
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setStatusMsg(body.detail || `Start failed (HTTP ${resp.status})`, true);
      return;
    }
    lgState.displayedSummary = null;
    lgState.selectedRunId = body.run_id || null;
    setStatusMsg(`Running DEMO LOAD (${body.run_id})`);
    if (body) renderLoadgenSnapshot(body);
  } catch (e) {
    setStatusMsg(`Network error: ${e.message}`, true);
  }
}

async function stopLoadTest() {
  const token = getToken();
  if (!token) {
    setStatusMsg("Enter Controller Token to stop active run.", true);
    document.getElementById("lgTokenInput")?.focus();
    return;
  }
  setStatusMsg("Stopping active load test...");
  try {
    const resp = await fetch("/api/loadtest/stop", {
      method: "POST",
      headers: { "X-Controller-Token": token },
    });
    const body = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setStatusMsg(body.detail || `Stop failed (HTTP ${resp.status})`, true);
      return;
    }
    setStatusMsg(`Stopped run ${body.run_id || ""}`);
    await fetchConfigAndRuns();
  } catch (e) {
    setStatusMsg(`Stop failed: ${e.message}`, true);
  }
}

async function uploadCustomImage() {
  const input = document.getElementById("lgUploadInput");
  const file = input?.files?.[0];
  if (!file) {
    setStatusMsg("Choose an image file first.", true);
    return;
  }
  const token = getToken();
  if (!token) {
    setStatusMsg("Enter Controller Token before uploading.", true);
    document.getElementById("lgTokenInput")?.focus();
    return;
  }
  const fd = new FormData();
  fd.append("file", file);
  try {
    const resp = await fetch("/api/loadtest/upload-image", {
      method: "POST",
      headers: { "X-Controller-Token": token },
      body: fd,
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setStatusMsg(data.detail || `Upload failed (HTTP ${resp.status})`, true);
      return;
    }
    const clsSel = document.getElementById("lgClassFilter");
    if (clsSel) clsSel.value = "custom";
    setStatusMsg(`Uploaded custom image: ${data.filename}`);
  } catch (e) {
    setStatusMsg(`Upload error: ${e.message}`, true);
  }
}

function wireEventsOnce() {
  const savedTok = sessionStorage.getItem(TOKEN_STORAGE_KEY);
  const tokenInp = document.getElementById("lgTokenInput");
  if (tokenInp && savedTok && !tokenInp.value) tokenInp.value = savedTok;

  const pairSync = (rangeId, numId) => {
    const r = document.getElementById(rangeId);
    const n = document.getElementById(numId);
    r?.addEventListener("input", () => { if (n) n.value = r.value; drawSchedulePreview(); });
    n?.addEventListener("input", () => { if (r) r.value = n.value; drawSchedulePreview(); });
  };
  pairSync("lgBaseRange", "lgBaseLevel");
  pairSync("lgPeakRange", "lgPeakLevel");

  for (const id of ["lgLoopMode", "lgPattern", "lgDuration", "lgStepCount", "lgSpikeStart", "lgSpikeDur", "lgSinePeriod", "lgCustomPoints"]) {
    document.getElementById(id)?.addEventListener("input", syncDynamicFieldBounds);
    document.getElementById(id)?.addEventListener("change", syncDynamicFieldBounds);
  }

  document.getElementById("lgPreviewCanvas")?.addEventListener("click", (ev) => {
    if (document.getElementById("lgPattern")?.value !== "custom") return;
    const canvas = ev.currentTarget;
    const rect = canvas.getBoundingClientRect();
    const xRel = (ev.clientX - rect.left) / Math.max(1, rect.width);
    const yRel = (ev.clientY - rect.top) / Math.max(1, rect.height);
    const cfg = readFormPayload();
    const caps = lgState.config?.caps || { max_rps: 250, max_users: 32 };
    const cap = cfg.loop_mode === "open" ? caps.max_rps : caps.max_users;
    const tVal = Math.max(0, Math.min(cfg.duration_sec, Math.round(xRel * cfg.duration_sec)));
    const lvlVal = Math.max(1, Math.min(cap, Math.round((1 - yRel) * cap)));
    const pts = parseCustomPoints(document.getElementById("lgCustomPoints")?.value).filter(([t]) => Math.abs(t - tVal) >= 1);
    pts.push([tVal, lvlVal]);
    pts.sort((a, b) => a[0] - b[0]);
    const cpInput = document.getElementById("lgCustomPoints");
    if (cpInput) cpInput.value = pts.map(([t, v]) => `${t}:${v}`).join(", ");
    drawSchedulePreview();
  });

  const form = document.getElementById("loadgenForm");
  form?.addEventListener("input", (e) => {
    if (e.target && typeof e.target.setCustomValidity === "function") e.target.setCustomValidity("");
  });
  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!validateFormControls()) return;
    const payload = readFormPayload();
    const confirmRps = lgState.config?.caps?.confirm_rps ?? 80;
    const peak = getSchedulePeak(payload);

    if (payload.loop_mode === "open" && peak >= confirmRps) {
      const dlg = document.getElementById("loadgenConfirmDialog");
      const msg = document.getElementById("lgConfirmMessage");
      if (msg) {
        msg.textContent = `Peak scheduled load is ${peak.toFixed(1)} RPS (>= ${confirmRps} RPS threshold) using ${payload.signature} for ${payload.duration_sec}s. All telemetry will be labeled DEMO LOAD. Proceed?`;
      }
      if (dlg && typeof dlg.showModal === "function") {
        dlg._pendingPayload = payload;
        dlg.showModal();
        return;
      }
    }
    await startLoadTestConfirmed(payload);
  });

  document.getElementById("lgConfirmCancelBtn")?.addEventListener("click", () => {
    document.getElementById("loadgenConfirmDialog")?.close();
  });
  document.getElementById("lgConfirmProceedBtn")?.addEventListener("click", async () => {
    const dlg = document.getElementById("loadgenConfirmDialog");
    const payload = dlg?._pendingPayload;
    dlg?.close();
    if (payload) await startLoadTestConfirmed(payload);
  });

  document.getElementById("lgStopBtn")?.addEventListener("click", stopLoadTest);
  document.getElementById("lgUploadBtn")?.addEventListener("click", uploadCustomImage);

  document.getElementById("lgRunSelect")?.addEventListener("change", async (e) => {
    const runId = e.target.value;
    lgState.selectedRunId = runId || null;
    updateExportButtonsState();
    if (!runId) return;
    const resp = await fetch(`/api/loadtest/runs/${encodeURIComponent(runId)}`);
    if (resp.ok) {
      lgState.displayedSummary = await resp.json();
      renderLoadgenSnapshot(lgState.displayedSummary);
    }
  });

  const exportFmt = (fmt) => {
    const runId = document.getElementById("lgRunSelect")?.value || lgState.selectedRunId;
    if (!runId) return;
    window.open(`/api/loadtest/runs/${encodeURIComponent(runId)}/export?format=${fmt}`, "_blank");
  };
  document.getElementById("lgExportJsonBtn")?.addEventListener("click", () => exportFmt("json"));
  document.getElementById("lgExportCsvBtn")?.addEventListener("click", () => exportFmt("csv"));
  document.getElementById("lgExportPngBtn")?.addEventListener("click", () => exportFmt("png"));
}

function renderSyncedPlot(key, mountId, seriesDefs, data, markers = []) {
  if (typeof uPlot === "undefined") return;
  const mount = document.getElementById(mountId);
  if (!mount || !data[0] || data[0].length === 0) return;

  const sig = seriesDefs.map((s) => s.label).join("|");
  const existing = lgState.plots[key];
  if (existing && existing._sig === sig) {
    existing._markers = markers;
    existing.setData(data);
    return;
  }
  if (existing) existing.destroy();
  mount.textContent = "";

  const width = Math.max(300, mount.clientWidth - 4);
  const stepped = uPlot.paths && uPlot.paths.stepped ? uPlot.paths.stepped({ align: 1 }) : undefined;
  const opts = {
    width,
    height: 165,
    cursor: { sync: { key: "clusterSync" }, drag: { x: false, y: false } },
    scales: { x: { time: true }, y: { range: (u, min, max) => [0, Math.max(5, (max || 5) * 1.15)] } },
    axes: [
      { stroke: "#94a3b8", grid: { stroke: "rgba(148, 163, 184, 0.14)" } },
      { stroke: "#94a3b8", grid: { stroke: "rgba(148, 163, 184, 0.14)" }, size: 46 },
    ],
    series: [
      { label: "Time" },
      ...seriesDefs.map((sd) => ({
        label: sd.label,
        stroke: sd.color,
        width: sd.width || 2,
        dash: sd.dash || undefined,
        paths: sd.stepped ? stepped : undefined,
        spanGaps: false,
        points: { show: false },
      })),
    ],
    hooks: {
      draw: [
        (u) => {
          const ctx = u.ctx;
          for (const mk of u._markers || []) {
            if (mk.ts < u.scales.x.min || mk.ts > u.scales.x.max) continue;
            const xPos = u.valToPos(mk.ts, "x", true);
            ctx.save();
            ctx.strokeStyle = mk.type === "auto_stop" ? "#ef4444" : mk.type === "start" ? "#10b981" : "#f59e0b";
            ctx.lineWidth = 1.6;
            ctx.setLineDash([4, 3]);
            ctx.beginPath();
            ctx.moveTo(xPos, u.bbox.top);
            ctx.lineTo(xPos, u.bbox.top + u.bbox.height);
            ctx.stroke();
            ctx.restore();
          }
        },
      ],
    },
  };
  const chart = new uPlot(opts, data, mount);
  chart._sig = sig;
  chart._markers = markers;
  if (typeof uPlot.sync === "function") uPlot.sync("clusterSync").sub(chart);
  lgState.plots[key] = chart;
}

function drawBarHistogram(canvasId, bins, barColorFn) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!bins || !bins.length) return;

  const maxVal = Math.max(1, ...bins.map((b) => b.count || 0));
  const pad = { l: 10, r: 10, t: 16, b: 24 };
  const bw = (w - pad.l - pad.r) / bins.length;
  const ph = h - pad.t - pad.b;

  bins.forEach((b, i) => {
    const val = b.count || 0;
    const bh = (val / maxVal) * ph;
    const x = pad.l + i * bw + 3;
    const y = pad.t + ph - bh;
    ctx.fillStyle = barColorFn(b, i);
    ctx.fillRect(x, y, Math.max(6, bw - 6), bh);
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "9px monospace";
    if (val > 0) ctx.fillText(String(val), x + 1, Math.max(10, y - 3));
    ctx.fillStyle = "#94a3b8";
    ctx.fillText(String(b.bin).replace("ms", ""), x, h - 7);
  });
}

function drawScatter(canvasId, points) {
  const canvas = document.getElementById(canvasId);
  if (!canvas) return;
  const ctx = canvas.getContext("2d");
  const w = canvas.width;
  const h = canvas.height;
  ctx.clearRect(0, 0, w, h);
  if (!points || !points.length) {
    ctx.fillStyle = "#64748b";
    ctx.font = "11px monospace";
    ctx.fillText("No requests recorded yet.", 14, h / 2);
    return;
  }

  const minT = Math.min(...points.map((p) => p.t));
  const maxT = Math.max(minT + 1, ...points.map((p) => p.t));
  const maxLat = Math.max(50, ...points.map((p) => p.lat_ms));
  const pad = { l: 34, r: 10, t: 10, b: 18 };
  const pw = w - pad.l - pad.r;
  const ph = h - pad.t - pad.b;

  for (const p of points) {
    const x = pad.l + ((p.t - minT) / (maxT - minT)) * pw;
    const y = pad.t + ph * (1 - Math.min(1, p.lat_ms / maxLat));
    ctx.fillStyle = !p.ok ? "#ef4444" : p.lat_ms < 50 ? "#10b981" : p.lat_ms < 250 ? "#f59e0b" : "#fb7185";
    ctx.beginPath();
    ctx.arc(x, y, p.ok ? 2.4 : 3.2, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.fillStyle = "#94a3b8";
  ctx.font = "9px monospace";
  ctx.fillText(`${Math.round(maxLat)}ms`, 2, 12);
  ctx.fillText("0ms", 6, h - pad.b);
}

function renderLoadgenSnapshot(raw) {
  if (!raw) return;
  const data = raw.status === "idle" && raw.last_run ? raw.last_run : raw;
  const isRunning = Boolean(raw.active);

  const startBtn = document.getElementById("lgStartBtn");
  const stopBtn = document.getElementById("lgStopBtn");
  if (startBtn) startBtn.disabled = isRunning;
  if (stopBtn) stopBtn.disabled = !isRunning;

  const stBadge = document.getElementById("lgStatusBadge");
  if (stBadge) {
    const statusText = (data.status || "idle").toUpperCase();
    stBadge.textContent = data.abort_reason ? `${statusText}: ${data.abort_reason}` : statusText;
    stBadge.className = "pill " + (isRunning ? "ok" : data.status === "auto_stopped" || data.status === "failed" ? "disconnected" : "");
  }

  const gh = data.generator_health || {};
  const ghBadge = document.getElementById("lgGenHealthBadge");
  if (ghBadge) {
    ghBadge.textContent = `Gen Lag: ${gh.latest_loop_lag_ms ?? "--"} ms | CPU: ${gh.latest_cpu_pct ?? "--"}%${gh.saturated ? " (SATURATED)" : ""}`;
    ghBadge.className = "pill " + (gh.saturated ? "disconnected" : "");
  }

  if (data.run_id) {
    lgState.selectedRunId = data.run_id;
    updateExportButtonsState();
  }

  // KPI strip
  const kpiEl = document.getElementById("lgKpiStrip");
  if (kpiEl) {
    kpiEl.textContent = "";
    const tot = data.totals || {};
    const lat = data.latency_ms || {};
    const items = [
      ["Run ID", data.run_id || "--"],
      ["Requests", `${tot.requests || 0} (${tot.ok || 0} ok)`],
      ["Errors", `${tot.errors || 0} (${tot.error_rate_pct || 0}%)`],
      ["Avg RPS / InFlight", `${tot.avg_rps || 0} / ${raw.inflight || 0}`],
      ["p50 / p95 / p99", `${lat.p50 || 0} / ${lat.p95 || 0} / ${lat.p99 || 0} ms`],
      ["Elapsed", `${data.elapsed_sec || 0}s`],
    ];
    for (const [k, v] of items) {
      const box = document.createElement("div");
      box.className = "lg-kpi-box";
      const kEl = document.createElement("div");
      kEl.className = "kv-k";
      kEl.textContent = k;
      const vEl = document.createElement("div");
      vEl.className = "kv-v";
      vEl.textContent = v;
      box.append(kEl, vEl);
      kpiEl.appendChild(box);
    }
  }

  const tsRows = data.timeseries || [];
  if (tsRows.length) {
    const xs = tsRows.map((r) => r.ts);
    const markers = data.markers || [];
    renderSyncedPlot(
      "lgRps",
      "chartLgRps",
      [
        { label: "Target Level", color: "#94a3b8", dash: [4, 3] },
        { label: "Achieved RPS", color: "#38bdf8", width: 2.2 },
        { label: "In-Flight", color: "#a855f7", width: 1.5 },
      ],
      [xs, tsRows.map((r) => r.target_level), tsRows.map((r) => r.achieved_rps), tsRows.map((r) => r.inflight)],
      markers
    );
    renderSyncedPlot(
      "lgLatency",
      "chartLgLatency",
      [
        { label: "p50 (ms)", color: "#10b981" },
        { label: "p95 (ms)", color: "#f59e0b" },
        { label: "p99 (ms)", color: "#ef4444" },
        { label: "Ready Pods x10", color: "#38bdf8", stepped: true, dash: [3, 3] },
      ],
      [
        xs,
        tsRows.map((r) => r.p50_ms),
        tsRows.map((r) => r.p95_ms),
        tsRows.map((r) => r.p99_ms),
        tsRows.map((r) => (r.ready_pods || 0) * 10),
      ],
      markers
    );
    renderSyncedPlot(
      "lgErrors",
      "chartLgErrors",
      [
        { label: "HTTP 4xx", color: "#f59e0b" },
        { label: "HTTP 5xx", color: "#ef4444" },
        { label: "Timeout", color: "#fb7185" },
        { label: "Connect/Other", color: "#a855f7" },
      ],
      [
        xs,
        tsRows.map((r) => r.err_types?.http_4xx || 0),
        tsRows.map((r) => r.err_types?.http_5xx || 0),
        tsRows.map((r) => r.err_types?.timeout || 0),
        tsRows.map((r) => (r.err_types?.connect || 0) + (r.err_types?.other || 0)),
      ],
      markers
    );
  }

  drawBarHistogram("lgLatHistCanvas", data.latency_histogram || [], (b) =>
    String(b.bin).startsWith(">") || String(b.bin).startsWith("500") ? "#ef4444" : "#38bdf8"
  );
  drawScatter("lgScatterCanvas", raw.recent_requests || []);
  drawBarHistogram("lgConfHistCanvas", data.confidence_histogram || [], () => "#10b981");

  // Per-pod TF Serving delta attribution
  const podEl = document.getElementById("lgPodDeltas");
  if (podEl) {
    podEl.textContent = "";
    const deltas = data.pod_deltas || [];
    if (!deltas.length) {
      podEl.textContent = "Awaiting TF Serving pod counter poll (~5s)...";
    } else {
      for (const d of deltas) {
        const row = document.createElement("div");
        row.className = "lg-bar-row";
        const name = document.createElement("span");
        name.textContent = d.pod.split("-").slice(-1)[0];
        name.title = d.pod;
        const track = document.createElement("div");
        track.className = "lg-bar-track";
        const fill = document.createElement("div");
        fill.className = "lg-bar-fill";
        fill.style.width = `${Math.min(100, d.share_pct || 0)}%`;
        track.appendChild(fill);
        const stat = document.createElement("span");
        stat.textContent = `${d.delta_requests} (${d.share_pct}%)`;
        row.append(name, track, stat);
        podEl.appendChild(row);
      }
    }
  }

  // Recent prediction thumbnails
  const stripEl = document.getElementById("lgPredStrip");
  if (stripEl) {
    stripEl.textContent = "";
    for (const p of raw.recent_predictions || []) {
      const tile = document.createElement("div");
      tile.className = "lg-pred-tile";
      const img = document.createElement("img");
      img.src = p.thumb_data_uri;
      img.alt = p.pred_class || "prediction";
      const cls = document.createElement("div");
      cls.textContent = p.pred_class || "--";
      const conf = document.createElement("div");
      conf.textContent = p.confidence != null ? `${(p.confidence * 100).toFixed(1)}%` : "--";
      tile.append(img, cls, conf);
      stripEl.appendChild(tile);
    }
  }

  // Class counts breakdown
  const ccEl = document.getElementById("lgClassCounts");
  if (ccEl) {
    ccEl.textContent = "";
    const counts = data.class_counts || {};
    const maxC = Math.max(1, ...Object.values(counts));
    for (const cls of SCENE_CLASSES) {
      const val = counts[cls] || 0;
      const row = document.createElement("div");
      row.className = "lg-bar-row";
      const nm = document.createElement("span");
      nm.textContent = cls;
      const tr = document.createElement("div");
      tr.className = "lg-bar-track";
      const fl = document.createElement("div");
      fl.className = "lg-bar-fill";
      fl.style.width = `${(val / maxC) * 100}%`;
      tr.appendChild(fl);
      const ct = document.createElement("span");
      ct.textContent = String(val);
      row.append(nm, tr, ct);
      ccEl.appendChild(row);
    }
  }
}

export function renderLoadgen() {
  const sec = document.getElementById("loadgenSection");
  if (!sec) return;
  const snap = appState.snapshot;
  const isController = snap?.mode === "controller";
  sec.classList.toggle("hidden", !isController);
  if (!isController) return;

  if (!lgState.initialized) {
    lgState.initialized = true;
    wireEventsOnce();
    fetchConfigAndRuns();
  }

  const lt = lgState.displayedSummary && !snap.loadtest?.active ? lgState.displayedSummary : snap.loadtest;
  if (lt) renderLoadgenSnapshot(lt);

  // Refresh run dropdown when a run transitions from active to idle
  if (lgState._wasRunning && snap.loadtest && !snap.loadtest.active) {
    fetchConfigAndRuns();
  }
  lgState._wasRunning = Boolean(snap.loadtest?.active);
}

export function resizeLoadgenCharts() {
  for (const chart of Object.values(lgState.plots)) {
    const parent = chart.root?.parentElement;
    if (parent && parent.clientWidth > 0) {
      chart.setSize({ width: Math.max(300, parent.clientWidth - 4), height: chart.height });
    }
  }
}
