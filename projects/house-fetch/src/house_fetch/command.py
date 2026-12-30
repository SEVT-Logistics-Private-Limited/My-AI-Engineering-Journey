"""From a sentence to a finished job: ask the planner, check the answer, run it, say what happened."""

from __future__ import annotations

from collections.abc import Callable

from .executor import Event, Executor, Outcome
from .kit import Kit
from .planning.client import Answer, PlannerClient
from .planning.spec import Rejected, check_plan, reference, request
from .robot import Skill, run

# What the page says instead of the planner's words, where the robot knows more.
FULL = "All 3 blocks are fetched. Press Reset for new blocks"
AWAY = "The robot is not at home. Press Reset"


class Commander:
    """One robot, one planner. ``say`` runs a sentence to its end; the page asks and steps by itself."""

    def __init__(self, kit: Kit, planner: PlannerClient | None = None, report: Callable[[Event], None] | None = None):
        self.kit, self.planner = kit, planner or PlannerClient()
        self.executor = Executor(kit, report)

    def ready(self) -> Outcome | None:
        """Why no command can start now, or None. These need no planner."""
        ex = self.executor
        if ex.kit.robot.carrying:
            return Outcome("refused", "The robot is holding a block. Press Reset", code="PLAN_NOT_POSSIBLE")
        if not ex.at_home():
            return Outcome("refused", AWAY, code="PLAN_NOT_POSSIBLE")
        if not ex.free_slots():
            return Outcome("refused", FULL, code="PLAN_NOT_POSSIBLE")
        return None

    def ask(self, sentence: str) -> tuple[dict, Answer]:
        """Ask the planner. No motion, and safe to run beside the simulation once the request is built."""
        asked = request(sentence, self.executor.scene())
        return asked, self.planner.ask(asked)

    def judge(self, asked: dict, answer: Answer) -> Outcome | dict:
        """A refusal as an ``Outcome``, or the plan, checked once more against what is true now."""
        if answer.plan is None:
            # A block that is on the drop table already: the planner refuses it, the robot also knows which ones are left.
            left = self.executor.whats_left() if answer.code == "PLAN_NOT_POSSIBLE" and self.executor.slots else ""
            return Outcome("refused", f"{answer.message} {left}".strip(), code=answer.code, planner=answer.source)
        try:
            check_plan(answer.plan, {**asked, "scene": self.executor.scene()})
        except Rejected as e:
            return Outcome("stopped", f"The plan was not accepted: {e}", label="plan", planner=answer.source)
        return answer.plan

    def skill(self, sentence: str) -> Skill:
        """The whole command. The planner is asked while the robot stands still."""
        if out := self.ready():
            return out
        asked, answer = self.ask(sentence)
        plan = self.judge(asked, answer)
        if isinstance(plan, Outcome):
            return plan
        out = yield from self.executor.skill(plan)
        out.planner = answer.source
        return out

    def say(self, sentence: str) -> Outcome:
        return run(self.kit.robot, self.skill(sentence))

    def fetch(self, block: str, room: str) -> Outcome:
        """Without a sentence: ``run_task.py --object --room``, tests and gates."""
        if out := self.ready():
            return out
        scene = self.executor.scene()
        try:
            reference.check_scene(block, room, scene)
        except reference.Refused as e:
            return Outcome("refused", e.message, code=e.code)
        return self.executor.execute({"steps": reference.steps(block, room)})
