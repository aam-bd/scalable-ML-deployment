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
from typing import List, Optional

import psutil
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from dashboard.backend.auth import require_controller_token
from dashboard.backend.config import Settings
from dashboard.backend.loadgen import (
    LoadTestManager,
    LoadTestRequestConfig,
    RunAlreadyActiveError,
    sample_schedule_preview,
    validate_loadtest_config,
)
from dashboard.backend.store import SQLiteHistoryStore, StateStore, utc_now_iso
from dashboard.backend.collectors.k8s_watch import run_k8s_watch_collector
from dashboard.backend.collectors.metrics_poller import run_metrics_collector
from dashboard.backend.collectors.tf_serving_poller import run_tf_serving_collector
from dashboard.backend.collectors.synthetic_probe import run_synthetic_probe

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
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


class StartLoadTestBody(BaseModel):
    loop_mode: str = "open"
    pattern: str = "constant"
    duration_sec: int = 30
    base_level: float = 10.0
    peak_level: float = 20.0
    step_count: int = 4
    spike_start_sec: float = 10.0
    spike_duration_sec: float = 5.0
    sine_period_sec: float = 20.0
    custom_points: List[List[float]] = Field(default_factory=list)
    think_time_ms: int = 0
    signature: str = "serving_default"
    class_filter: str = "balanced"
    keep_alive: bool = True
    notes: str = ""

    def to_request_config(self) -> LoadTestRequestConfig:
        pts = [(float(p[0]), float(p[1])) for p in self.custom_points if len(p) >= 2]
        return LoadTestRequestConfig(
            loop_mode=self.loop_mode,  # type: ignore[arg-type]
            pattern=self.pattern,  # type: ignore[arg-type]
            duration_sec=self.duration_sec,
            base_level=self.base_level,
            peak_level=self.peak_level,
            step_count=self.step_count,
            spike_start_sec=self.spike_start_sec,
            spike_duration_sec=self.spike_duration_sec,
            sine_period_sec=self.sine_period_sec,
            custom_points=pts,
            think_time_ms=self.think_time_ms,
            signature=self.signature,  # type: ignore[arg-type]
            class_filter=self.class_filter,
            keep_alive=self.keep_alive,
            notes=self.notes,
        )


def _compose_snapshot(settings: Settings, state_store: StateStore, loadgen: Optional[LoadTestManager]) -> dict:
    snap = state_store.snapshot(mode=settings.mode)
    if settings.mode == "controller" and loadgen is not None:
        snap["loadtest"] = loadgen.live_snapshot()
    return snap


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
    loadgen: Optional[LoadTestManager] = (
        LoadTestManager(settings=settings, state_store=state_store)
        if settings.mode == "controller"
        else None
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
        if loadgen is not None and loadgen.is_running():
            await loadgen.stop_run(reason="Server shutdown")
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        history_store.close()

    app = FastAPI(
        title="K3s ML Serving Dashboard Backend",
        version="0.9.3",
        docs_url=None if settings.mode == "viewer" else "/docs",
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.store = state_store
    app.state.history = history_store
    app.state.loadgen = loadgen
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
        return JSONResponse(content=_compose_snapshot(settings, state_store, loadgen))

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
                payload = json.dumps(_compose_snapshot(settings, state_store, loadgen))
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

    if settings.mode == "controller" and loadgen is not None:

        @app.get("/api/loadtest/config")
        async def get_loadtest_config():
            return loadgen.get_public_config()

        @app.get("/api/loadtest/status")
        async def get_loadtest_status():
            return loadgen.live_snapshot()

        @app.post("/api/loadtest/preview", dependencies=[Depends(require_controller_token)])
        async def preview_loadtest_schedule(body: StartLoadTestBody):
            try:
                cfg, peak = validate_loadtest_config(
                    body.to_request_config(),
                    max_rps=settings.loadgen_max_rps,
                    max_users=settings.loadgen_max_users,
                    max_duration_sec=settings.loadgen_max_duration_sec,
                )
            except ValueError as e:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))
            return {
                "valid": True,
                "peak_target": peak,
                "requires_confirm": bool(cfg.loop_mode == "open" and peak >= settings.loadgen_confirm_rps),
                "points": sample_schedule_preview(cfg, num_points=61),
            }

        @app.post("/api/loadtest/start", dependencies=[Depends(require_controller_token)])
        async def start_loadtest(body: StartLoadTestBody):
            try:
                return await loadgen.start_run(body.to_request_config())
            except RunAlreadyActiveError as e:
                raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(e))
            except ValueError as e:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(e))

        @app.post("/api/loadtest/stop", dependencies=[Depends(require_controller_token)])
        async def stop_loadtest():
            return await loadgen.stop_run(reason="User stopped test")

        @app.post("/api/loadtest/upload-image", dependencies=[Depends(require_controller_token)])
        async def upload_custom_image(file: UploadFile = File(...)):
            raw = await file.read()
            try:
                info = loadgen.payload_pool.set_custom_image(raw, file.filename or "upload.jpg")
                return {"uploaded": True, **info}
            except Exception as e:
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"Invalid image: {e}")

        @app.get("/api/loadtest/runs")
        async def list_loadtest_runs(limit: int = Query(default=20, ge=1, le=100)):
            return {"runs": loadgen.list_saved_runs(limit=limit)}

        @app.get("/api/loadtest/runs/{run_id}")
        async def get_loadtest_run(run_id: str):
            summary = loadgen.get_run_summary(run_id)
            if not summary:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
            return summary

        @app.get("/api/loadtest/runs/{run_id}/export")
        async def export_loadtest_run(run_id: str, format: str = Query(default="json")):
            res = loadgen.get_run_export_path(run_id, format.lower())
            if not res:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Export artifact not found")
            path, media_type = res
            ext = format.lower()
            return FileResponse(
                path=path,
                media_type=media_type,
                filename=f"DEMO_LOAD_{run_id}.{ext}",
            )

    return app


app = create_app()
