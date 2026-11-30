// Main dashboard entrypoint: wires controls, SSE stream, keyboard shortcuts, and rendering.

import { appState, ingestLiveSnapshot, loadHistoryWindow, notify, startSseStream, subscribe } from "./state.js";
import {
  renderAvailability,
  renderEvents,
  renderHeaderAndBanner,
  renderNodes,
  renderPodMap,
  renderWorkloadPanel,
} from "./components.js";
import { resizeAllCharts, updateAllCharts } from "./charts.js";
import { renderLoadgen, resizeLoadgenCharts } from "./loadgen.js";
import { renderActions } from "./actions.js";
import { renderReplay } from "./replay.js";

function renderAll() {
  renderHeaderAndBanner();
  renderReplay();
  renderAvailability();
  renderNodes();
  renderPodMap();
  renderWorkloadPanel();
  updateAllCharts();
  renderEvents();
  renderActions();
  renderLoadgen();
}

function togglePresentationMode() {
  const html = document.documentElement;
  const active = html.getAttribute("data-presentation") === "true";
  const next = !active;
  html.setAttribute("data-presentation", String(next));
  const btn = document.getElementById("presentationBtn");
  if (btn) btn.setAttribute("aria-pressed", String(next));
  setTimeout(() => {
    resizeAllCharts();
    resizeLoadgenCharts();
  }, 50);
}

function togglePause() {
  appState.paused = !appState.paused;
  const btn = document.getElementById("pauseBtn");
  if (btn) {
    btn.setAttribute("aria-pressed", String(appState.paused));
    btn.textContent = appState.paused ? "▶ Resume" : "⏸ Pause";
  }
  notify();
}

function setupControls() {
  // Time window buttons
  document.querySelectorAll("[data-window]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      document.querySelectorAll("[data-window]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      await loadHistoryWindow(btn.getAttribute("data-window"));
    });
  });

  // Event filter buttons
  document.querySelectorAll("#eventFilters [data-filter]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#eventFilters [data-filter]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      appState.eventFilter = btn.getAttribute("data-filter");
      renderEvents();
    });
  });

  document.getElementById("pauseBtn")?.addEventListener("click", togglePause);
  document.getElementById("presentationBtn")?.addEventListener("click", togglePresentationMode);

  // Hotkeys: P for Presentation Mode, Space for Pause, Escape to hide tooltip
  document.addEventListener("keydown", (e) => {
    if (e.target && ["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
    if (e.key === "p" || e.key === "P") {
      e.preventDefault();
      togglePresentationMode();
    } else if (
      e.key === " " &&
      !document.getElementById("detailDialog")?.open &&
      !document.getElementById("loadgenConfirmDialog")?.open &&
      !document.getElementById("actionsConfirmDialog")?.open
    ) {
      e.preventDefault();
      togglePause();
    } else if (e.key === "Escape") {
      document.getElementById("podTooltip")?.classList.add("hidden");
    }
  });

  // Light-dismiss fallback for <dialog closedby="any"> where closedBy is unsupported
  if (!("closedBy" in HTMLDialogElement.prototype)) {
    const outside = (e, dialog) => {
      const r = dialog.getBoundingClientRect();
      return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
    };
    for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
      let pressedOutside = false;
      dialog.addEventListener("pointerdown", (e) => { pressedOutside = outside(e, dialog); });
      dialog.addEventListener("pointerup", (e) => { if (pressedOutside && outside(e, dialog)) dialog.close(); });
    }
  }

  // Responsive chart resizing
  const chartsGrid = document.querySelector(".charts-grid");
  if (chartsGrid && typeof ResizeObserver !== "undefined") {
    const ro = new ResizeObserver(() => {
      resizeAllCharts();
      resizeLoadgenCharts();
    });
    ro.observe(chartsGrid);
  }
}

async function init() {
  setupControls();
  if (new URLSearchParams(window.location.search).get("presentation") === "1") {
    document.documentElement.setAttribute("data-presentation", "true");
    document.getElementById("presentationBtn")?.setAttribute("aria-pressed", "true");
  }
  subscribe(renderAll);

  // Fetch immediate snapshot before SSE connects
  try {
    const resp = await fetch("/api/snapshot");
    if (resp.ok) {
      const snap = await resp.json();
      if (snap.mode === "replay") {
        appState.snapshot = snap;
        appState.replayActive = true;
        appState.sseStatus = "replay";
        notify();
        return;
      }
      ingestLiveSnapshot(snap);
    }
  } catch (e) {
    console.warn("Initial snapshot fetch failed:", e);
  }

  await loadHistoryWindow(appState.windowKey);
  startSseStream();
}

init();
