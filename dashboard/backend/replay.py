"""Offline Session Recorder & REPLAY Store (demo_recordings/*.jsonl)."""

import asyncio
import json
import os
import re
import time
from typing import Any, Callable, Dict, List, Optional

from dashboard.backend.store import utc_now_iso


def _slugify(text: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_\-]+", "_", (text or "session").strip()).strip("_")
    return cleaned[:48] or "session"


class SessionRecorder:
    """Records live 1 Hz dashboard snapshots to demo_recordings/<session_id>.jsonl."""

    def __init__(self, recordings_dir: str, snapshot_fn: Callable[[], Dict[str, Any]]):
        self.recordings_dir = recordings_dir
        self._snapshot_fn = snapshot_fn
        self._task: Optional[asyncio.Task] = None
        self._stop_ev = asyncio.Event()
        self._active_meta: Optional[Dict[str, Any]] = None
        self._active_path: Optional[str] = None
        self._start_ts: float = 0.0
        self._frame_count: int = 0

    def is_recording(self) -> bool:
        return self._task is not None and not self._task.done()

    def status(self) -> Dict[str, Any]:
        return {
            "recording": self.is_recording(),
            "session_id": self._active_meta["session_id"] if self._active_meta else None,
            "title": self._active_meta["title"] if self._active_meta else None,
            "frame_count": self._frame_count,
            "elapsed_sec": round(time.time() - self._start_ts, 1) if self.is_recording() else 0.0,
        }

    async def start(self, name: str = "live_session", title: Optional[str] = None) -> Dict[str, Any]:
        if self.is_recording():
            raise RuntimeError("A recording session is already in progress")

        os.makedirs(self.recordings_dir, exist_ok=True)
        slug = _slugify(name)
        file_name = f"{slug}.jsonl"
        path = os.path.join(self.recordings_dir, file_name)
        if os.path.exists(path):
            stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime())
            slug = f"{slug}_{stamp}"
            file_name = f"{slug}.jsonl"
            path = os.path.join(self.recordings_dir, file_name)

        self._start_ts = time.time()
        self._frame_count = 0
        self._active_path = path
        self._active_meta = {
            "type": "meta",
            "session_id": slug,
            "title": title or name,
            "created_at": utc_now_iso(),
            "demo_label": "REPLAY",
        }
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps(self._active_meta) + "\n")

        self._stop_ev.clear()
        self._task = asyncio.create_task(self._record_loop())
        return self.status()

    async def _record_loop(self) -> None:
        while not self._stop_ev.is_set():
            snap = self._snapshot_fn()
            t_offset = round(time.time() - self._start_ts, 2)
            frame = {"type": "frame", "t_offset_sec": t_offset, "snapshot": snap}
            if self._active_path:
                with open(self._active_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(frame) + "\n")
                self._frame_count += 1
            try:
                await asyncio.wait_for(self._stop_ev.wait(), timeout=1.0)
                break
            except asyncio.TimeoutError:
                pass

    async def stop(self) -> Dict[str, Any]:
        if not self.is_recording():
            return self.status()
        self._stop_ev.set()
        if self._task:
            try:
                await asyncio.wait_for(self._task, timeout=3.0)
            except asyncio.TimeoutError:
                self._task.cancel()
        return {
            "recording": False,
            "session_id": self._active_meta["session_id"] if self._active_meta else None,
            "path": self._active_path,
            "frame_count": self._frame_count,
        }


class ReplayStore:
    """Reads recorded sessions from demo_recordings/ completely offline."""

    def __init__(self, recordings_dir: str):
        self.recordings_dir = recordings_dir

    def list_sessions(self) -> List[Dict[str, Any]]:
        if not self.recordings_dir or not os.path.isdir(self.recordings_dir):
            return []
        sessions: List[Dict[str, Any]] = []
        for fname in sorted(os.listdir(self.recordings_dir)):
            if not fname.endswith(".jsonl"):
                continue
            path = os.path.join(self.recordings_dir, fname)
            meta: Dict[str, Any] = {"session_id": fname[:-6], "title": fname[:-6], "created_at": None}
            frames = 0
            duration = 0.0
            try:
                with open(path, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        obj = json.loads(line)
                        if obj.get("type") == "meta":
                            meta.update(obj)
                        elif obj.get("type") == "frame":
                            frames += 1
                            duration = max(duration, float(obj.get("t_offset_sec") or 0.0))
                sessions.append({
                    "session_id": meta.get("session_id", fname[:-6]),
                    "title": meta.get("title", fname[:-6]),
                    "created_at": meta.get("created_at"),
                    "frame_count": frames,
                    "duration_sec": round(duration, 1),
                    "file": fname,
                    "size_kb": round(os.path.getsize(path) / 1024.0, 1),
                })
            except Exception:
                continue
        return sessions

    def load_session(self, session_id: str) -> Optional[Dict[str, Any]]:
        safe_id = os.path.basename(session_id).replace(".jsonl", "")
        if not safe_id:
            return None
        path = os.path.join(self.recordings_dir, f"{safe_id}.jsonl")
        if not os.path.isfile(path):
            return None
        meta: Dict[str, Any] = {"session_id": safe_id, "title": safe_id, "demo_label": "REPLAY"}
        frames: List[Dict[str, Any]] = []
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                if obj.get("type") == "meta":
                    meta.update(obj)
                elif obj.get("type") == "frame":
                    frames.append({
                        "t_offset_sec": obj.get("t_offset_sec", 0.0),
                        "snapshot": obj.get("snapshot", {}),
                    })
        return {"meta": meta, "frames": frames}
