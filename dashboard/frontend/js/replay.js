// Offline Session Recording & REPLAY Player (hidden in viewer mode).

import { appState, ingestLiveSnapshot, notify, resetSeriesBuffers, startSseStream, stopSseStream } from "./state.js";

const TOKEN_STORAGE_KEY = "sicip_dashboard_controller_token";

const rpState = {
  initialized: false,
  sessionsLoaded: false,
  frames: [],
  meta: null,
  idx: 0,
  playing: false,
  speed: 1.0,
  timer: null,
};

function getToken() {
  const inp = document.getElementById("lgTokenInput");
  const val = (inp ? inp.value : "").trim();
  if (val) sessionStorage.setItem(TOKEN_STORAGE_KEY, val);
  return val || sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

function clearPlaybackTimer() {
  if (rpState.timer) {
    clearInterval(rpState.timer);
    rpState.timer = null;
  }
}

function updateReplayUiControls() {
  const hasFrames = rpState.frames.length > 0;
  const playBtn = document.getElementById("replayPlayBtn");
  const pauseBtn = document.getElementById("replayPauseBtn");
  const scrub = document.getElementById("replayScrubRange");
  const timeLbl = document.getElementById("replayTimeLabel");
  const exitBtn = document.getElementById("replayExitBtn");

  if (playBtn) playBtn.disabled = !hasFrames || rpState.playing;
  if (pauseBtn) pauseBtn.disabled = !hasFrames || !rpState.playing;
  if (scrub) {
    scrub.disabled = !hasFrames;
    scrub.max = String(Math.max(0, rpState.frames.length - 1));
    scrub.value = String(rpState.idx);
  }
  if (timeLbl) {
    const curT = hasFrames ? (rpState.frames[rpState.idx]?.t_offset_sec ?? 0) : 0;
    const totalT = hasFrames ? (rpState.frames[rpState.frames.length - 1]?.t_offset_sec ?? 0) : 0;
    timeLbl.textContent = `${Number(curT).toFixed(1)}s / ${Number(totalT).toFixed(1)}s`;
  }
  if (exitBtn) {
    const canReturnLive = appState.snapshot?.mode === "controller" && appState.replayActive;
    exitBtn.classList.toggle("hidden", !canReturnLive);
  }
}

function applyReplayAtIndex(targetIdx) {
  if (!rpState.frames.length) return;
  const idx = Math.max(0, Math.min(rpState.frames.length - 1, targetIdx));
  const needsRebuild = idx < rpState.idx || idx === 0 || appState.series.timestamps.length === 0;

  if (needsRebuild) {
    resetSeriesBuffers();
    for (let i = 0; i <= idx; i++) {
      const f = rpState.frames[i];
      const snapCopy = structuredClone(f.snapshot);
      snapCopy.mode = "replay";
      ingestLiveSnapshot(snapCopy);
    }
  } else {
    for (let i = rpState.idx + 1; i <= idx; i++) {
      const f = rpState.frames[i];
      const snapCopy = structuredClone(f.snapshot);
      snapCopy.mode = "replay";
      ingestLiveSnapshot(snapCopy);
    }
  }
  rpState.idx = idx;
  updateReplayUiControls();
  notify();
}

function startPlayback() {
  if (!rpState.frames.length) return;
  if (rpState.idx >= rpState.frames.length - 1) rpState.idx = 0;
  rpState.playing = true;
  clearPlaybackTimer();
  const intervalMs = Math.max(80, Math.round(1000 / Math.max(0.25, rpState.speed)));
  rpState.timer = setInterval(() => {
    if (!rpState.playing) return;
    if (rpState.idx + 1 >= rpState.frames.length) {
      pausePlayback();
      return;
    }
    applyReplayAtIndex(rpState.idx + 1);
  }, intervalMs);
  updateReplayUiControls();
}

function pausePlayback() {
  rpState.playing = false;
  clearPlaybackTimer();
  updateReplayUiControls();
}

function loadSessionPayload(payload) {
  const frames = payload?.frames || [];
  if (!frames.length) return;
  stopSseStream();
  appState.replayActive = true;
  appState.sseStatus = "replay";
  rpState.meta = payload.meta || {};
  rpState.frames = frames;
  rpState.idx = 0;
  pausePlayback();
  applyReplayAtIndex(0);
}

async function fetchReplaySessions() {
  try {
    const resp = await fetch("/api/replay/sessions");
    if (!resp.ok) return;
    const data = await resp.json();
    const sel = document.getElementById("replaySessionSelect");
    if (!sel) return;
    const sessions = data.sessions || [];
    sel.textContent = "";
    const defOpt = document.createElement("option");
    defOpt.value = "";
    defOpt.textContent = sessions.length ? `Recorded sessions (${sessions.length})` : "No recorded sessions yet";
    sel.appendChild(defOpt);
    for (const s of sessions) {
      const opt = document.createElement("option");
      opt.value = s.session_id;
      opt.textContent = `${s.session_id} (${s.duration_sec}s, ${s.frame_count} frames)`;
      sel.appendChild(opt);
    }

    const qSession = new URLSearchParams(window.location.search).get("session");
    if (qSession && sessions.some((s) => s.session_id === qSession)) {
      sel.value = qSession;
      await selectServerSession(qSession);
    } else if (appState.snapshot?.mode === "replay" && sessions.length && !rpState.frames.length) {
      sel.value = sessions[0].session_id;
      await selectServerSession(sessions[0].session_id);
    }
  } catch (e) {
    console.warn("Replay session list warning:", e);
  }
}

async function selectServerSession(sessionId) {
  if (!sessionId) return;
  const resp = await fetch(`/api/replay/sessions/${encodeURIComponent(sessionId)}`);
  if (resp.ok) {
    const data = await resp.json();
    loadSessionPayload(data);
  }
}

function wireOnce() {
  document.getElementById("replaySessionSelect")?.addEventListener("change", (e) => {
    selectServerSession(e.target.value);
  });

  document.getElementById("replayLocalFile")?.addEventListener("change", async (e) => {
    const file = e.target.files?.[0];
    if (!file) return;
    const text = await file.text();
    let meta = { session_id: file.name, demo_label: "REPLAY" };
    const frames = [];
    for (const line of text.split(/\r?\n/)) {
      const trimmed = line.trim();
      if (!trimmed) continue;
      try {
        const obj = JSON.parse(trimmed);
        if (obj.type === "meta") meta = obj;
        else if (obj.type === "frame") frames.push({ t_offset_sec: obj.t_offset_sec || 0, snapshot: obj.snapshot || {} });
      } catch (_) {}
    }
    if (frames.length) loadSessionPayload({ meta, frames });
  });

  document.getElementById("replayPlayBtn")?.addEventListener("click", startPlayback);
  document.getElementById("replayPauseBtn")?.addEventListener("click", pausePlayback);

  document.getElementById("replaySpeedSelect")?.addEventListener("change", (e) => {
    rpState.speed = Number(e.target.value || 1);
    if (rpState.playing) startPlayback();
  });

  document.getElementById("replayScrubRange")?.addEventListener("input", (e) => {
    pausePlayback();
    applyReplayAtIndex(Number(e.target.value || 0));
  });

  document.getElementById("replayExitBtn")?.addEventListener("click", () => {
    pausePlayback();
    rpState.frames = [];
    appState.replayActive = false;
    resetSeriesBuffers();
    startSseStream();
    notify();
  });

  document.getElementById("recStartBtn")?.addEventListener("click", async () => {
    const name = document.getElementById("recNameInput")?.value || "demo_session";
    const tok = getToken();
    const resp = await fetch("/api/recording/start", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Controller-Token": tok },
      body: JSON.stringify({ name, title: name }),
    });
    if (!resp.ok) {
      const err = await resp.json().catch(() => ({}));
      const badge = document.getElementById("recStatusBadge");
      if (badge) badge.textContent = err.detail || `Rec err ${resp.status}`;
    }
  });

  document.getElementById("recStopBtn")?.addEventListener("click", async () => {
    const tok = getToken();
    await fetch("/api/recording/stop", {
      method: "POST",
      headers: { "X-Controller-Token": tok },
    });
    await fetchReplaySessions();
  });
}

export function renderReplay() {
  const sec = document.getElementById("replaySection");
  if (!sec) return;
  const snap = appState.snapshot;
  const mode = snap?.mode;
  const showReplay = appState.replayActive || mode === "controller" || mode === "replay";
  sec.classList.toggle("hidden", !showReplay);
  if (!showReplay) return;

  const recCtrl = document.getElementById("recorderControls");
  if (recCtrl) recCtrl.classList.toggle("hidden", appState.replayActive || mode !== "controller");

  if (!rpState.initialized) {
    rpState.initialized = true;
    wireOnce();
    fetchReplaySessions();
  }

  if (snap?.recording && mode === "controller" && !appState.replayActive) {
    const rec = snap.recording;
    const startBtn = document.getElementById("recStartBtn");
    const stopBtn = document.getElementById("recStopBtn");
    const badge = document.getElementById("recStatusBadge");
    if (startBtn) startBtn.disabled = Boolean(rec.recording);
    if (stopBtn) stopBtn.disabled = !rec.recording;
    if (badge) {
      badge.textContent = rec.recording ? `● REC ${rec.frame_count}f (${rec.elapsed_sec}s)` : "Rec: idle";
      badge.className = "pill " + (rec.recording ? "disconnected" : "");
    }
  }
  updateReplayUiControls();
}
