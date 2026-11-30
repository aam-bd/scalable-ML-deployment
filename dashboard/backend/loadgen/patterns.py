"""Traffic pattern validation and deterministic schedule evaluation."""

import math
from dataclasses import dataclass, field
from typing import Dict, List, Literal, Optional, Tuple

LoopMode = Literal["open", "closed"]
PatternName = Literal["constant", "ramp", "step", "spike", "sine", "custom"]
PayloadSignature = Literal["serving_default", "serving_tensor"]


@dataclass
class LoadTestRequestConfig:
    loop_mode: LoopMode = "open"
    pattern: PatternName = "constant"
    duration_sec: int = 30
    base_level: float = 10.0
    peak_level: float = 20.0
    step_count: int = 4
    spike_start_sec: float = 10.0
    spike_duration_sec: float = 5.0
    sine_period_sec: float = 20.0
    custom_points: List[Tuple[float, float]] = field(default_factory=list)
    think_time_ms: int = 0
    signature: PayloadSignature = "serving_default"
    class_filter: str = "balanced"  # "balanced", scene class name, or "custom"
    keep_alive: bool = True
    notes: str = ""

    def to_dict(self) -> Dict:
        return {
            "loop_mode": self.loop_mode,
            "pattern": self.pattern,
            "duration_sec": self.duration_sec,
            "base_level": self.base_level,
            "peak_level": self.peak_level,
            "step_count": self.step_count,
            "spike_start_sec": self.spike_start_sec,
            "spike_duration_sec": self.spike_duration_sec,
            "sine_period_sec": self.sine_period_sec,
            "custom_points": [[float(t), float(v)] for t, v in self.custom_points],
            "think_time_ms": self.think_time_ms,
            "signature": self.signature,
            "class_filter": self.class_filter,
            "keep_alive": self.keep_alive,
            "notes": self.notes,
        }


def validate_loadtest_config(
    cfg: LoadTestRequestConfig,
    max_rps: float,
    max_users: int,
    max_duration_sec: int,
) -> Tuple[LoadTestRequestConfig, float]:
    """Validates config against hard safety caps and returns (normalized_cfg, peak_level)."""
    if cfg.loop_mode not in ("open", "closed"):
        raise ValueError(f"Unsupported loop_mode: {cfg.loop_mode}")
    if cfg.pattern not in ("constant", "ramp", "step", "spike", "sine", "custom"):
        raise ValueError(f"Unsupported pattern: {cfg.pattern}")
    if cfg.signature not in ("serving_default", "serving_tensor"):
        raise ValueError(f"Unsupported signature: {cfg.signature}")
    if cfg.duration_sec < 5 or cfg.duration_sec > max_duration_sec:
        raise ValueError(f"duration_sec={cfg.duration_sec} outside allowed range [5, {max_duration_sec}]")
    if cfg.think_time_ms < 0 or cfg.think_time_ms > 30000:
        raise ValueError(f"think_time_ms={cfg.think_time_ms} outside allowed range [0, 30000]")

    cap = float(max_rps if cfg.loop_mode == "open" else max_users)
    unit = "RPS" if cfg.loop_mode == "open" else "users"

    if cfg.base_level < 1 or cfg.base_level > cap:
        raise ValueError(f"base_level={cfg.base_level} {unit} outside hard safety range [1, {cap}]")
    if cfg.peak_level < 1 or cfg.peak_level > cap:
        raise ValueError(f"peak_level={cfg.peak_level} {unit} outside hard safety range [1, {cap}]")

    if cfg.pattern == "step" and (cfg.step_count < 2 or cfg.step_count > 20):
        raise ValueError("step_count must be between 2 and 20")

    if cfg.pattern == "spike":
        if cfg.spike_start_sec < 0 or cfg.spike_start_sec >= cfg.duration_sec:
            raise ValueError("spike_start_sec must fall within [0, duration_sec)")
        if cfg.spike_duration_sec <= 0 or cfg.spike_duration_sec > cfg.duration_sec:
            raise ValueError("spike_duration_sec must be > 0 and <= duration_sec")

    if cfg.pattern == "sine" and (cfg.sine_period_sec < 4 or cfg.sine_period_sec > 300):
        raise ValueError("sine_period_sec must be between 4 and 300")

    cleaned_points: List[Tuple[float, float]] = []
    if cfg.pattern == "custom":
        if len(cfg.custom_points) < 2:
            raise ValueError("custom pattern requires at least 2 (time_sec, level) points")
        for t_raw, v_raw in cfg.custom_points:
            t_val = float(t_raw)
            v_val = float(v_raw)
            if t_val < 0 or t_val > cfg.duration_sec:
                raise ValueError(f"custom point time {t_val} outside [0, {cfg.duration_sec}]")
            if v_val < 0 or v_val > cap:
                raise ValueError(f"custom point level {v_val} {unit} outside [0, {cap}]")
            cleaned_points.append((t_val, v_val))
        cleaned_points.sort(key=lambda pair: pair[0])

    normalized = LoadTestRequestConfig(
        loop_mode=cfg.loop_mode,
        pattern=cfg.pattern,
        duration_sec=int(cfg.duration_sec),
        base_level=float(cfg.base_level),
        peak_level=float(cfg.peak_level),
        step_count=int(cfg.step_count),
        spike_start_sec=float(cfg.spike_start_sec),
        spike_duration_sec=float(cfg.spike_duration_sec),
        sine_period_sec=float(cfg.sine_period_sec),
        custom_points=cleaned_points,
        think_time_ms=int(cfg.think_time_ms),
        signature=cfg.signature,
        class_filter=cfg.class_filter,
        keep_alive=bool(cfg.keep_alive),
        notes=str(cfg.notes or "")[:240],
    )

    samples = sample_schedule_preview(normalized, num_points=max(30, normalized.duration_sec + 1))
    observed_peak = max((pt["level"] for pt in samples), default=normalized.base_level)
    if observed_peak > cap:
        raise ValueError(f"Schedule peak {observed_peak:.2f} {unit} exceeds hard cap {cap}")
    return normalized, round(observed_peak, 2)


def evaluate_target_level(cfg: LoadTestRequestConfig, elapsed_sec: float) -> float:
    """Evaluates scheduled target RPS (open) or concurrency (closed) at elapsed_sec."""
    dur = float(max(1, cfg.duration_sec))
    t = max(0.0, min(dur, float(elapsed_sec)))
    p = cfg.pattern

    if p == "constant":
        return float(cfg.base_level)

    if p == "ramp":
        frac = t / dur
        return float(cfg.base_level + (cfg.peak_level - cfg.base_level) * frac)

    if p == "step":
        steps = max(2, int(cfg.step_count))
        idx = min(steps - 1, int((t / dur) * steps))
        frac = idx / float(steps - 1)
        return float(cfg.base_level + (cfg.peak_level - cfg.base_level) * frac)

    if p == "spike":
        s0 = float(cfg.spike_start_sec)
        s1 = s0 + float(cfg.spike_duration_sec)
        if s0 <= t <= s1:
            return float(cfg.peak_level)
        return float(cfg.base_level)

    if p == "sine":
        period = max(4.0, float(cfg.sine_period_sec))
        # Normalized sine in [0, 1] starting at base_level when t=0
        wave = 0.5 * (1.0 - math.cos(2.0 * math.pi * t / period))
        low = min(cfg.base_level, cfg.peak_level)
        high = max(cfg.base_level, cfg.peak_level)
        return float(low + (high - low) * wave)

    if p == "custom":
        pts = cfg.custom_points
        if not pts:
            return float(cfg.base_level)
        if t <= pts[0][0]:
            return float(pts[0][1])
        if t >= pts[-1][0]:
            return float(pts[-1][1])
        for i in range(len(pts) - 1):
            t0, v0 = pts[i]
            t1, v1 = pts[i + 1]
            if t0 <= t <= t1:
                if t1 == t0:
                    return float(v1)
                frac = (t - t0) / (t1 - t0)
                return float(v0 + (v1 - v0) * frac)
        return float(pts[-1][1])

    return float(cfg.base_level)


def sample_schedule_preview(cfg: LoadTestRequestConfig, num_points: int = 61) -> List[Dict[str, float]]:
    """Generates evenly spaced (t, level) preview points across duration."""
    n = max(2, num_points)
    dur = float(max(1, cfg.duration_sec))
    out: List[Dict[str, float]] = []
    for i in range(n):
        t = (dur * i) / float(n - 1)
        lvl = evaluate_target_level(cfg, t)
        if cfg.loop_mode == "closed":
            lvl = float(max(1, round(lvl)))
        else:
            lvl = round(lvl, 2)
        out.append({"t": round(t, 2), "level": lvl})
    return out
