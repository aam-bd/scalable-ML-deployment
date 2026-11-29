"""Custom Locust LoadTestShapes for Phase D2, D4, and D5.

Includes:
1. HpaRampShape: Full production HPA elasticity profile (spec D5: ~3 min low, spike hold ~6 min, drop to low ~6 min).
2. HpaSmokeShape: Compact HPA elasticity profile for quick prototype validation on kind.
"""

import os
from locust import LoadTestShape


class HpaRampShape(LoadTestShape):
    """Dynamic HPA load shape for Phase D5 elasticity experiments.

    Stages:
    1. Low load (warm-up / baseline): 180s (2 users)
    2. Spike ramp & hold: 360s (16 users, spawn rate 14/s)
    3. Drop back to low load & observe scale-in: 360s (2 users)
    Total duration: 900s (15 minutes).
    """
    low_users = int(os.environ.get("SHAPE_LOW_USERS", 2))
    spike_users = int(os.environ.get("SHAPE_SPIKE_USERS", 16))
    warmup_sec = int(os.environ.get("SHAPE_WARMUP_SEC", 180))
    spike_sec = int(os.environ.get("SHAPE_SPIKE_SEC", 360))
    cooldown_sec = int(os.environ.get("SHAPE_COOLDOWN_SEC", 360))
    spawn_rate = int(os.environ.get("SHAPE_SPAWN_RATE", 14))

    def tick(self):
        run_time = self.get_run_time()

        stage1_end = self.warmup_sec
        stage2_end = stage1_end + self.spike_sec
        total_time = stage2_end + self.cooldown_sec

        if run_time < stage1_end:
            # Low load stage
            return (self.low_users, self.spawn_rate)
        elif run_time < stage2_end:
            # Spike load stage
            return (self.spike_users, self.spawn_rate)
        elif run_time < total_time:
            # Cooldown back to low load stage
            return (self.low_users, self.spawn_rate)
        else:
            return None


class HpaSmokeShape(LoadTestShape):
    """Fast HPA elasticity test shape for local kind prototype validation.

    Total duration ~90s:
    1. Low load (2 users): 20s
    2. High spike (30 users): 40s
    3. Drop to 2 users (observe scale down): 40s
    """
    def tick(self):
        run_time = self.get_run_time()
        if run_time < 20:
            return (2, 2)
        elif run_time < 60:
            return (30, 15)
        elif run_time < 110:
            return (2, 10)
        else:
            return None
