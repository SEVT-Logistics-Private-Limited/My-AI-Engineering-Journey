"""Run instructions and plans in the simulation without a browser: for tests and the evaluation.

``HeadlessRobot`` is a ``TeleopSession`` (the same code path the live page uses) with nobody at the
controls and the AI's slow motion switched off. ``run_plan`` hands it a plan and ticks until the plan
ends; the result says whether the block ended in the zone, how long it took (simulated seconds) and,
for a failure, which step failed and why.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from ..config import Config
from ..teleop import InputSource, PickPlaceSim, ScriptedInput, TeleopSession
from ..zones import zones_from_config
from .ground import GroundingError, ground_plan
from .validate import PlanProblem, validate_plan

MAX_TICKS = 4000          # a safety net far above any plan's own step limits (about 160 s)


@dataclass
class RunResult:
    success: bool
    seconds: float = 0.0
    failed_step: str | None = None          # FIND | PICK | PLACE, or "PLAN" when it never started
    message: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)
    zone_ok: bool = False                   # the block's centre is inside the zone at the end (the simulator's own check)
    stage: str | None = None                # a failure's stage: plan | perception | grasp | place (pickplace.failures)


class HeadlessRobot:
    def __init__(self, cfg: Config, seed: int = 0, ground_truth: bool = False, inp: InputSource | None = None,
                 autopilot: bool = True):
        cfg = cfg.replace(teleop=dataclasses.replace(cfg.teleop, renderer="tiny"),
                          planning=dataclasses.replace(cfg.planning, grounding="truth" if ground_truth else cfg.planning.grounding))
        auto = dataclasses.replace(cfg.autopilot, time_scale=1.0, on_start=False, resume_after_s=0)
        self.cfg = cfg
        self.sim = PickPlaceSim(cfg)
        period = cfg.sim.time_step * cfg.sim.control_substeps
        self.session = TeleopSession(self.sim, inp or ScriptedInput([]), cfg.teleop, period, seed=seed,
                                     autopilot=auto if autopilot else None, config=cfg)
        self.zones = zones_from_config(cfg)

    def close(self) -> None:
        self.sim.close()

    def __enter__(self) -> HeadlessRobot:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def run_plan(self, steps: list[Any], max_ticks: int = MAX_TICKS) -> RunResult:
        """Validate, ground and execute ``steps``; tick until the plan ends."""
        s = self.session
        try:
            validate_plan(steps, self.cfg.scene.objects, list(self.zones))
            zone = ground_plan(steps, self.zones, self.cfg)
        except (PlanProblem, GroundingError) as exc:
            return RunResult(False, failed_step="PLAN", message=exc.message, stage="plan")
        refusal = s.start_plan(steps, zone.name)
        if refusal:
            return RunResult(False, failed_step="PLAN", message=refusal, stage="plan")
        events: list[dict[str, Any]] = s.take_plan_events()
        for _ in range(max_ticks):
            s.tick()
            events += s.take_plan_events()
            done = [e for e in events if e["type"] in ("plan_done", "plan_error")]
            if done:
                break
        else:
            return RunResult(False, failed_step="PLAN", message="the plan never finished", events=events,
                             stage="plan")
        zone_ok = zone.contains(self.sim.env.scene.object_state().position)
        end = done[0]
        if end["type"] == "plan_done":
            # The plan says done; the block outside the zone anyway is a place failure.
            return RunResult(True, end["seconds"], events=events, zone_ok=zone_ok, stage=None if zone_ok else "place")
        failed = next((e for e in events if e["type"] == "step" and e["status"] == "failed"), None)
        action = steps[failed["index"]].action if failed else "PLAN"
        return RunResult(False, failed_step=action, message=end["message"], events=events, zone_ok=zone_ok,
                         stage=end.get("stage") or "plan")


__all__ = ["HeadlessRobot", "MAX_TICKS", "RunResult"]
