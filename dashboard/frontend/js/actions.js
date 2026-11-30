// Opt-in Safe Cluster Actions panel (rendered strictly in controller mode when actions_enabled=true).

import { appState } from "./state.js";

const TOKEN_STORAGE_KEY = "sicip_dashboard_controller_token";

const actState = {
  initialized: false,
  lastAuditTs: 0,
};

function getToken() {
  const inp = document.getElementById("lgTokenInput");
  const val = (inp ? inp.value : "").trim();
  if (val) sessionStorage.setItem(TOKEN_STORAGE_KEY, val);
  return val || sessionStorage.getItem(TOKEN_STORAGE_KEY) || "";
}

function setActStatus(msg, isError = false) {
  const el = document.getElementById("actStatusMsg");
  if (!el) return;
  el.textContent = msg || "";
  el.style.color = isError ? "#fca5a5" : "#6ee7b7";
}

function askConfirmation(message, onConfirm) {
  const dlg = document.getElementById("actionsConfirmDialog");
  const msg = document.getElementById("actConfirmMessage");
  if (msg) msg.textContent = message;
  if (dlg && typeof dlg.showModal === "function") {
    dlg._onConfirm = onConfirm;
    dlg.showModal();
  }
}

async function callAction(endpoint, payload = {}) {
  const tok = getToken();
  if (!tok) {
    setActStatus("Enter Controller Token in Load Tester section first.", true);
    document.getElementById("lgTokenInput")?.focus();
    return;
  }
  setActStatus(`Executing ${endpoint}...`);
  try {
    const resp = await fetch(endpoint, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Controller-Token": tok,
      },
      body: JSON.stringify(payload),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      setActStatus(data.detail || `Action failed (HTTP ${resp.status})`, true);
      return;
    }
    const extra = data.hpa_warning ? ` | ${data.hpa_warning}` : "";
    setActStatus(`Action succeeded: ${data.audit?.detail || endpoint}${extra}`);
    await refreshAudit();
  } catch (e) {
    setActStatus(`Network error: ${e.message}`, true);
  }
}

async function refreshAudit() {
  try {
    const resp = await fetch("/api/actions/audit?limit=15");
    if (!resp.ok) return;
    const data = await resp.json();
    const list = document.getElementById("actAuditList");
    if (!list) return;
    list.textContent = "";
    for (const row of data.audit || []) {
      const div = document.createElement("div");
      div.className = "kv-box";
      div.textContent = `[${(row.ts || "").slice(11, 19)}] dashboard action (${row.outcome}) — ${row.detail}`;
      list.appendChild(div);
    }
  } catch (_) {}
}

function wireOnce() {
  document.getElementById("actConfirmCancelBtn")?.addEventListener("click", () => {
    document.getElementById("actionsConfirmDialog")?.close();
  });
  document.getElementById("actConfirmProceedBtn")?.addEventListener("click", async () => {
    const dlg = document.getElementById("actionsConfirmDialog");
    const fn = dlg?._onConfirm;
    dlg?.close();
    if (typeof fn === "function") await fn();
  });

  document.getElementById("actDeletePodBtn")?.addEventListener("click", () => {
    const podName = document.getElementById("actPodSelect")?.value;
    if (!podName) {
      setActStatus("Select a target pod first.", true);
      return;
    }
    askConfirmation(
      `Delete pod '${podName}' in namespace 'default'? Kubernetes ReplicaSet will recreate it immediately (self-healing demo).`,
      () => callAction("/api/actions/delete-pod", { pod_name: podName })
    );
  });

  document.getElementById("actScaleBtn")?.addEventListener("click", () => {
    const reps = Number(document.getElementById("actScaleInput")?.value || 1);
    if (!Number.isInteger(reps) || reps < 1 || reps > 5) {
      setActStatus("Scale count must be between 1 and 5.", true);
      return;
    }
    const hpas = appState.snapshot?.workloads?.hpas || [];
    const hpaNote = hpas.length ? " WARNING: Active HPA will override manual scaling on its next reconciliation cycle." : "";
    askConfirmation(
      `Manually scale classifier-deployment to ${reps} replicas?${hpaNote}`,
      () => callAction("/api/actions/scale", { replicas: reps })
    );
  });

  document.getElementById("actRestartBtn")?.addEventListener("click", () => {
    askConfirmation(
      "Trigger rolling restart of classifier-deployment (zero-downtime Surge/preStop)?",
      () => callAction("/api/actions/rollout-restart")
    );
  });

  document.getElementById("actUndoBtn")?.addEventListener("click", () => {
    askConfirmation(
      "Roll back classifier-deployment to the previous ReplicaSet revision?",
      () => callAction("/api/actions/rollout-undo")
    );
  });
}

export function renderActions() {
  const sec = document.getElementById("actionsSection");
  if (!sec) return;
  const snap = appState.snapshot;
  const visible = !appState.replayActive && snap?.mode === "controller" && snap?.actions_enabled === true;
  sec.classList.toggle("hidden", !visible);
  if (!visible) return;

  if (!actState.initialized) {
    actState.initialized = true;
    wireOnce();
    refreshAudit();
  }

  const sel = document.getElementById("actPodSelect");
  if (sel) {
    const prev = sel.value;
    const pods = (snap.pods || []).filter((p) => p.state_badge !== "Terminating");
    const sig = pods.map((p) => p.name).join("|");
    if (sel.dataset.sig !== sig) {
      sel.dataset.sig = sig;
      sel.textContent = "";
      for (const p of pods) {
        const opt = document.createElement("option");
        opt.value = p.name;
        opt.textContent = `${p.name} (${p.node_name || "--"}, ${p.state_badge})`;
        sel.appendChild(opt);
      }
      if (prev && pods.some((p) => p.name === prev)) sel.value = prev;
    }
  }

  const hpaWarn = document.getElementById("actHpaWarning");
  const hpas = (snap.workloads && snap.workloads.hpas) || [];
  if (hpaWarn) hpaWarn.classList.toggle("hidden", hpas.length === 0);
}
