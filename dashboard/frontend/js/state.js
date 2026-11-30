// Client-side state store, SSE listener, ghost-trail tracker, and SQLite history loader.

const GHOST_TTL_MS = 45000;

export const appState = {
  snapshot: null,
  sseStatus: "connecting", // connecting | connected | disconnected | replay
  replayActive: false,
  paused: false,
  windowKey: "5m",
  eventFilter: "all",
  highlightedTs: null,
  selectedDetail: null, // { type: 'node'|'pod', name: string }
  events: [],
  previousPodMap: new Map(),
  ghostPods: new Map(), // name -> { pod, removedAt }

  // Time-series buffers organized cleanly for uPlot (sorted Unix epoch seconds)
  series: {
    timestamps: [],
    nodeCpuPct: new Map(),     // node -> [val|null]
    nodeMemPct: new Map(),     // node -> [val|null]
    nodeReady: new Map(),      // node -> [1|0|null]
    podCpuM: new Map(),        // pod -> [val|null]
    podRps: new Map(),         // pod -> [val|null]
    deployDesired: [],         // [val|null]
    deployReady: [],           // [val|null]
    probeLatencyMs: [],        // [val|null]
    probeUp: [],               // [1|0|null]
  },

  listeners: new Set(),
};

export function subscribe(fn) {
  appState.listeners.add(fn);
  return () => appState.listeners.delete(fn);
}

export function notify() {
  for (const fn of appState.listeners) {
    try { fn(appState); } catch (e) { console.error("Listener error:", e); }
  }
}

export function windowToSeconds(key) {
  return { "5m": 300, "15m": 900, "1h": 3600, "session": 86400 }[key] || 300;
}

export function updateGhostPods(currentPods) {
  const now = Date.now();
  const currentNames = new Set(currentPods.map((p) => p.name));

  // Detect pods that vanished since last snapshot -> move to ghostPods
  for (const [name, oldPod] of appState.previousPodMap.entries()) {
    if (!currentNames.has(name)) {
      appState.ghostPods.set(name, { pod: oldPod, removedAt: now });
    }
  }
  // Remove ghosts whose pod reappeared or expired past TTL
  for (const [name, entry] of appState.ghostPods.entries()) {
    if (currentNames.has(name) || now - entry.removedAt > GHOST_TTL_MS) {
      appState.ghostPods.delete(name);
    }
  }

  appState.previousPodMap.clear();
  for (const p of currentPods) {
    appState.previousPodMap.set(p.name, p);
  }
}

export async function loadHistoryWindow(windowKey) {
  appState.windowKey = windowKey;
  try {
    const [histResp, evResp] = await Promise.all([
      fetch(`/api/history?window=${encodeURIComponent(windowKey)}`),
      fetch(`/api/events?limit=150`),
    ]);
    if (histResp.ok) {
      const hData = await histResp.json();
      hydrateSeriesFromHistory(hData.records || []);
    }
    if (evResp.ok) {
      const eData = await evResp.json();
      appState.events = eData.events || [];
    }
  } catch (err) {
    console.warn("Failed loading history window:", err);
  }
  notify();
}

function hydrateSeriesFromHistory(records) {
  // Group records onto aligned 1s integer buckets without smoothing or interpolation
  const s = appState.series;
  s.timestamps = [];
  s.nodeCpuPct.clear();
  s.nodeMemPct.clear();
  s.nodeReady.clear();
  s.podCpuM.clear();
  s.podRps.clear();
  s.deployDesired = [];
  s.deployReady = [];
  s.probeLatencyMs = [];
  s.probeUp = [];

  if (!records.length) return;

  const bucketMap = new Map(); // sec -> map of metric keys
  for (const rec of records) {
    const sec = Math.floor(rec.ts);
    if (!bucketMap.has(sec)) bucketMap.set(sec, {});
    const b = bucketMap.get(sec);
    const lbl = rec.labels || {};

    if (rec.metric === "node_cpu_m" && lbl.node) {
      b[`ncpu:${lbl.node}`] = rec.value;
    } else if (rec.metric === "node_mem_mib" && lbl.node) {
      b[`nmem:${lbl.node}`] = rec.value;
    } else if (rec.metric === "node_ready" && lbl.node) {
      b[`nrdy:${lbl.node}`] = rec.value;
    } else if (rec.metric === "pod_cpu_m" && lbl.pod) {
      b[`pcpu:${lbl.pod}`] = rec.value;
    } else if (rec.metric === "pod_tf_rps" && lbl.pod) {
      b[`prps:${lbl.pod}`] = rec.value;
    } else if (rec.metric === "deploy_desired_replicas") {
      b.ddes = rec.value;
    } else if (rec.metric === "deploy_ready_replicas") {
      b.drdy = rec.value;
    } else if (rec.metric === "probe_latency_ms") {
      b.plat = rec.value;
    } else if (rec.metric === "probe_up") {
      b.pup = rec.value;
    }
  }

  // Convert allocatable lookup if snapshot already present
  const nodeAllocCpu = new Map();
  const nodeAllocMem = new Map();
  if (appState.snapshot) {
    for (const n of appState.snapshot.nodes || []) {
      nodeAllocCpu.set(n.name, n.allocatable_cpu_m || 1000);
      nodeAllocMem.set(n.name, n.allocatable_mem_mib || 1000);
    }
  }

  const sortedSecs = Array.from(bucketMap.keys()).sort((a, b) => a - b);
  let prevSec = null;
  for (const sec of sortedSecs) {
    // Insert explicit null gap marker whenever a telemetry outage exceeds 10s
    if (prevSec !== null && sec - prevSec > 10) {
      appendBucketRow(prevSec + 1, {}, nodeAllocCpu, nodeAllocMem);
    }
    const b = bucketMap.get(sec);
    appendBucketRow(sec, b, nodeAllocCpu, nodeAllocMem);
    prevSec = sec;
  }
}

function appendBucketRow(sec, b, nodeAllocCpu, nodeAllocMem) {
  const s = appState.series;
  const idx = s.timestamps.length;
  s.timestamps.push(sec);
  s.deployDesired.push(b.ddes ?? null);
  s.deployReady.push(b.drdy ?? null);
  s.probeLatencyMs.push(b.plat ?? null);
  s.probeUp.push(b.pup ?? null);

  for (const [k, v] of Object.entries(b)) {
    if (k.startsWith("ncpu:")) {
      const node = k.slice(5);
      const alloc = nodeAllocCpu.get(node);
      const pct = alloc ? +(100 * v / alloc).toFixed(1) : null;
      ensureSeriesLen(s.nodeCpuPct, node, idx).push(pct);
    } else if (k.startsWith("nmem:")) {
      const node = k.slice(5);
      const alloc = nodeAllocMem.get(node);
      const pct = alloc ? +(100 * v / alloc).toFixed(1) : null;
      ensureSeriesLen(s.nodeMemPct, node, idx).push(pct);
    } else if (k.startsWith("nrdy:")) {
      ensureSeriesLen(s.nodeReady, k.slice(5), idx).push(v);
    } else if (k.startsWith("pcpu:")) {
      ensureSeriesLen(s.podCpuM, k.slice(5), idx).push(v);
    } else if (k.startsWith("prps:")) {
      ensureSeriesLen(s.podRps, k.slice(5), idx).push(v);
    }
  }

  // Pad missing entities with null at this index (no interpolation!)
  for (const map of [s.nodeCpuPct, s.nodeMemPct, s.nodeReady, s.podCpuM, s.podRps]) {
    for (const arr of map.values()) {
      while (arr.length < s.timestamps.length) arr.push(null);
    }
  }

  // Trim outside window
  const cutoff = sec - windowToSeconds(appState.windowKey);
  while (s.timestamps.length > 0 && s.timestamps[0] < cutoff) {
    s.timestamps.shift();
    s.deployDesired.shift();
    s.deployReady.shift();
    s.probeLatencyMs.shift();
    s.probeUp.shift();
    for (const map of [s.nodeCpuPct, s.nodeMemPct, s.nodeReady, s.podCpuM, s.podRps]) {
      for (const arr of map.values()) arr.shift();
    }
  }
}

function ensureSeriesLen(map, key, targetIdx) {
  if (!map.has(key)) {
    map.set(key, new Array(targetIdx).fill(null));
  }
  const arr = map.get(key);
  while (arr.length < targetIdx) arr.push(null);
  return arr;
}

export function ingestLiveSnapshot(snap) {
  appState.snapshot = snap;
  updateGhostPods(snap.pods || []);

  if (Array.isArray(snap.recent_events) && snap.recent_events.length > 0) {
    // Merge unique events preserving chronological order
    const seen = new Set(appState.events.map((e) => `${e.source_ts}:${e.reason}:${e.object_ref}:${e.message}`));
    for (let i = snap.recent_events.length - 1; i >= 0; i--) {
      const ev = snap.recent_events[i];
      const key = `${ev.source_ts}:${ev.reason}:${ev.object_ref}:${ev.message}`;
      if (!seen.has(key)) {
        appState.events.unshift(ev);
        seen.add(key);
      }
    }
    if (appState.events.length > 200) appState.events.length = 200;
  }

  // Append point to live series buffers
  const sec = Math.floor(Date.parse(snap.generated_at) / 1000) || Math.floor(Date.now() / 1000);
  const s = appState.series;
  if (s.timestamps.length > 0 && s.timestamps[s.timestamps.length - 1] === sec) {
    return;
  }

  const b = {};
  const nodeAllocCpu = new Map();
  const nodeAllocMem = new Map();
  for (const n of snap.nodes || []) {
    nodeAllocCpu.set(n.name, n.allocatable_cpu_m || 1000);
    nodeAllocMem.set(n.name, n.allocatable_mem_mib || 1000);
    b[`ncpu:${n.name}`] = n.used_cpu_m;
    b[`nmem:${n.name}`] = n.used_mem_mib;
    b[`nrdy:${n.name}`] = n.ready ? 1 : 0;
  }
  for (const p of snap.pods || []) {
    b[`pcpu:${p.name}`] = p.used_cpu_m;
    if (p.tf_serving && p.tf_serving.rps !== null && p.tf_serving.rps !== undefined) {
      b[`prps:${p.name}`] = p.tf_serving.rps;
    }
  }
  const deps = (snap.workloads && snap.workloads.deployments) || [];
  if (deps.length > 0) {
    b.ddes = deps[0].desired_replicas;
    b.drdy = deps[0].ready_replicas;
  }
  if (snap.probe && snap.probe.up !== null) {
    b.pup = snap.probe.up ? 1 : 0;
    b.plat = snap.probe.latency_ms;
  }

  appendBucketRow(sec, b, nodeAllocCpu, nodeAllocMem);
}

let _eventSource = null;

export function resetSeriesBuffers() {
  const s = appState.series;
  s.timestamps = [];
  s.nodeCpuPct.clear();
  s.nodeMemPct.clear();
  s.nodeReady.clear();
  s.podCpuM.clear();
  s.podRps.clear();
  s.deployDesired = [];
  s.deployReady = [];
  s.probeLatencyMs = [];
  s.probeUp = [];
  appState.events = [];
  appState.previousPodMap.clear();
  appState.ghostPods.clear();
}

export function stopSseStream() {
  if (_eventSource) {
    _eventSource.close();
    _eventSource = null;
  }
}

export function startSseStream() {
  if (_eventSource) _eventSource.close();
  if (appState.replayActive) return;
  appState.sseStatus = "connecting";
  notify();

  const isOneshot = new URLSearchParams(window.location.search).get("oneshot") === "1";

  _eventSource = new EventSource("/api/stream");
  _eventSource.onopen = () => {
    appState.sseStatus = "connected";
    notify();
  };
  _eventSource.onmessage = (ev) => {
    if (appState.replayActive) return;
    appState.sseStatus = "connected";
    if (appState.paused) return;
    try {
      const snap = JSON.parse(ev.data);
      if (snap.mode === "replay") {
        appState.snapshot = snap;
        appState.sseStatus = "replay";
        stopSseStream();
        notify();
        return;
      }
      ingestLiveSnapshot(snap);
      notify();
      if (isOneshot && _eventSource) {
        _eventSource.close();
      }
    } catch (e) {
      console.error("Failed parsing SSE snapshot:", e);
    }
  };
  _eventSource.onerror = () => {
    appState.sseStatus = "disconnected";
    // Record an explicit null gap on disconnect so charts break cleanly
    const sec = Math.floor(Date.now() / 1000);
    if (appState.series.timestamps.length && appState.series.timestamps[appState.series.timestamps.length - 1] < sec) {
      appendBucketRow(sec, {}, new Map(), new Map());
    }
    notify();
  };
}
