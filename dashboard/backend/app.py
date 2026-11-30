"""FastAPI Dashboard Backend (Phase D9A: Read-Only Monitoring & Stream API).

Supports two run modes via DASHBOARD_MODE:
- controller: full local monitoring
- viewer: strictly read-only, masks cluster IPs
No write, control, or load-generation routes exist in Phase D9A.
"""

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Optional

import psutil
from fastapi import FastAPI, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from dashboard.backend.config import Settings
from dashboard.backend.store import SQLiteHistoryStore, StateStore, utc_now_iso
from dashboard.backend.collectors.k8s_watch import run_k8s_watch_collector
from dashboard.backend.collectors.metrics_poller import run_metrics_collector
from dashboard.backend.collectors.tf_serving_poller import run_tf_serving_collector
from dashboard.backend.collectors.synthetic_probe import run_synthetic_probe

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("dashboard.app")

_WINDOW_SECONDS = {
    "5m": 300,
    "15m": 900,
    "1h": 3600,
    "6h": 21600,
    "24h": 86400,
    "session": 86400,
}

_FRONTEND_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))

_DEBUG_HTML = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8">
  <title>K3s Dashboard Backend — D9A Raw Stream Verification</title>
  <style>
    body { font-family: monospace; background: #0f172a; color: #e2e8f0; margin: 20px; }
    h1 { color: #38bdf8; font-size: 1.25rem; }
    .meta { color: #94a3b8; margin-bottom: 12px; }
    .badge { display: inline-block; padding: 3px 8px; border-radius: 4px; background: #1e293b; border: 1px solid #334155; margin-right: 8px; }
    pre { background: #1e293b; padding: 14px; border-radius: 8px; border: 1px solid #334155; overflow-x: auto; font-size: 12px; line-height: 1.4; }
  </style>
</head>
<body>
  <h1>K3s ML Dashboard Backend (Phase D9A Raw Stream Verification)</h1>
  <div class="meta">
    <span class="badge" id="statusBadge">SSE: connecting...</span>
    <span class="badge" id="modeBadge">Mode: --</span>
    <span class="badge" id="tsBadge">Updated: --</span>
  </div>
  <pre id="rawOutput">Waiting for /api/stream SSE payload...</pre>
  <script>
    const es = new EventSource('/api/stream');
    es.onmessage = (ev) => {
      try {
        const data = JSON.parse(ev.data);
        document.getElementById('statusBadge').innerText = 'SSE: connected';
        document.getElementById('modeBadge').innerText = 'Mode: ' + data.mode;
        document.getElementById('tsBadge').innerText = 'Updated: ' + data.generated_at;
        document.getElementById('rawOutput').textContent = JSON.stringify(data, null, 2);
      } catch (e) {
        document.getElementById('statusBadge').innerText = 'SSE: parse error';
      }
    };
    es.onerror = () => {
      document.getElementById('statusBadge').innerText = 'SSE: disconnected (retrying...)';
    };
  </script>
</body>
</html>
"""


async def _maintenance_loop(history: SQLiteHistoryStore):
    while True:
        try:
            await asyncio.sleep(300.0)
            history.maintain_retention_and_downsample()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            logger.warning(f"SQLite maintenance warning: {e}")


def create_app(custom_settings: Optional[Settings] = None) -> FastAPI:
    settings = custom_settings or Settings.from_env()
    history_store = SQLiteHistoryStore(settings.sqlite_path)
    state_store = StateStore(
        history_store=history_store,
        metrics_interval_sec=settings.metrics_interval_sec,
        tf_serving_interval_sec=settings.tf_serving_interval_sec,
        probe_interval_sec=settings.probe_interval_sec,
        target_app_label=settings.target_app_label,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.stop_event = asyncio.Event()
        tasks = []
        if settings.enable_collectors:
            logger.info(f"Starting collectors in '{settings.mode}' mode targeting {settings.k8s_api_url}")
            tasks.append(asyncio.create_task(run_k8s_watch_collector(settings, state_store)))
            tasks.append(asyncio.create_task(run_metrics_collector(settings, state_store)))
            tasks.append(asyncio.create_task(run_tf_serving_collector(settings, state_store)))
            tasks.append(asyncio.create_task(run_synthetic_probe(settings, state_store)))
            tasks.append(asyncio.create_task(_maintenance_loop(history_store)))
        yield
        app.state.stop_event.set()
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        history_store.close()

    app = FastAPI(
        title="K3s ML Serving Dashboard Backend",
        version="0.9.0",
        docs_url=None if settings.mode == "viewer" else "/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = state_store
    app.state.history = history_store
    app.state.process = psutil.Process(os.getpid())

    @app.get("/", response_class=HTMLResponse)
    async def get_root():
        index_path = os.path.join(_FRONTEND_DIR, "index.html")
        if os.path.exists(index_path):
            return FileResponse(index_path, media_type="text/html")
        return HTMLResponse(content=_DEBUG_HTML)

    for sub in ("css", "js", "vendor"):
        sub_dir = os.path.join(_FRONTEND_DIR, sub)
        if os.path.isdir(sub_dir):
            app.mount(f"/{sub}", StaticFiles(directory=sub_dir), name=f"static-{sub}")

    @app.get("/api/snapshot")
    async def get_snapshot():
        return JSONResponse(content=state_store.snapshot(mode=settings.mode))

    @app.get("/api/history")
    async def get_history(
        metric: Optional[str] = Query(default=None),
        window: str = Query(default="15m"),
    ):
        window_sec = _WINDOW_SECONDS.get(window, 900)
        records = history_store.query_history(metric=metric, window_sec=window_sec)
        return {
            "generated_at": utc_now_iso(),
            "metric": metric or "all",
            "window": window,
            "window_sec": window_sec,
            "count": len(records),
            "records": records,
            "sources": {k: v.to_dict() for k, v in state_store.sources.items()},
        }

    @app.get("/api/events")
    async def get_events(limit: int = Query(default=100, ge=1, le=500)):
        events = history_store.query_events(limit=limit)
        return {
            "generated_at": utc_now_iso(),
            "count": len(events),
            "events": events,
        }

    @app.get("/api/stream")
    async def stream_snapshots(request: Request):
        stop_ev: asyncio.Event = app.state.stop_event
        async def event_generator():
            while not stop_ev.is_set():
                if await request.is_disconnected():
                    break
                payload = json.dumps(state_store.snapshot(mode=settings.mode))
                yield f"data: {payload}\n\n"
                try:
                    await asyncio.wait_for(stop_ev.wait(), timeout=1.0)
                    break
                except asyncio.TimeoutError:
                    pass

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/health")
    async def get_health():
        proc = app.state.process
        mem_mb = round(proc.memory_info().rss / (1024.0 * 1024.0), 2)
        cpu_pct = round(proc.cpu_percent(interval=None), 2)
        sources = {k: v.to_dict() for k, v in state_store.sources.items()}
        any_disconnected = any(s["status"] == "disconnected" for s in sources.values())
        return {
            "status": "degraded" if any_disconnected else "ok",
            "mode": settings.mode,
            "generated_at": utc_now_iso(),
            "backend_footprint": {
                "rss_mb": mem_mb,
                "cpu_pct": cpu_pct,
            },
            "sources": sources,
        }

    return app


app = create_app()
