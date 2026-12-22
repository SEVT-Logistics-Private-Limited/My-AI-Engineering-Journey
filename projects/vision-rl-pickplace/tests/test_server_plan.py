"""B4: instructions through the web server. instruct -> plan -> step events -> done, plus every way it can go wrong."""

import asyncio
import dataclasses
import json
import time

import httpx
import pytest

from pickplace.planning.client import PlannerClient
from pickplace.remote.protocol import InstructMsg, parse_client_message
from pickplace.remote.worker import WorkerHandle
from test_server import (  # noqa: F401  (the fixture is used by name)
    PATIENT, FakeWorker, hello, next_frame, next_json, remote, send, serve, sync, wait_until, workers,
)

GREEN = {"action": "PLACE", "location": "GREEN_ZONE"}
STEPS = [{"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"}, GREEN, {"action": "END"}]
PLANNER_PLAN = {"spec_version": "1", "steps": [*STEPS[:2], {"action": "PLACE", "location": "BLUE_ZONE"}, STEPS[3]],
                "confidence": 0.99, "model": "planner-500m@v1", "latency_ms": 12}


def quick(cfg, **changes):
    """No wait between instructions: tests send several in a row."""
    return cfg.replace(planning=dataclasses.replace(cfg.planning, min_interval_s=0.0, **changes))


def planner_with(handler, **kw):
    return PlannerClient("http://planner.test", transport=httpx.MockTransport(handler), **kw)


def instruct(ws, text):
    send(ws, {"type": "instruct", "text": text})


def plans_sent(worker):
    return [p for k, p in worker.received if k == "plan"]


def open_session(client):
    ws = client.websocket_connect("/ws")
    ws.__enter__()
    client.opened.append(ws)                    # closed by serve() if the test fails first
    hello(ws)
    assert next_json(ws, "role")["role"] == "controller"
    return ws


@pytest.mark.timeout(30)
def test_a_test_that_fails_with_a_page_connected_reports_its_failure_instead_of_hanging(cfg, workers):
    """TestClient waits for every open WebSocket when it closes, so a failed test that never got to close its own
    hung until CI's job limit, with the failure that caused it lost."""
    with pytest.raises(AssertionError, match="the real failure"), serve(quick(cfg), workers) as client:
        open_session(client)
        raise AssertionError("the real failure")


# ----------------------------------------------------------------- the protocol
def test_instruct_is_a_valid_browser_message_and_nothing_else_is_allowed_in_it():
    parse = lambda o: parse_client_message(json.dumps(o), 4096)
    assert parse({"type": "instruct", "text": "place the block in the green zone"}) == InstructMsg(
        type="instruct", text="place the block in the green zone")
    for bad in ({"type": "instruct"}, {"type": "instruct", "text": 5}, {"type": "instruct", "text": "x", "extra": 1},
                {"type": "instruct", "text": "x" * 4001}):
        with pytest.raises(Exception, match="invalid_message|too_large"):
            parse(bad)


# ----------------------------------------------------------- the happy path (fake worker)
def test_instruct_then_plan_then_step_events_then_done(cfg, workers):
    with serve(quick(cfg), workers) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the green zone")
        plan = next_json(ws, "plan")
        assert plan["steps"] == STEPS and plan["source"] == "fallback" and plan["zone"] == "GREEN_ZONE"
        worker = workers.made[-1]
        wait_until(lambda: plans_sent(worker))
        assert plans_sent(worker) == [{"steps": STEPS, "zone": "GREEN_ZONE"}]
        for i in range(3):                                       # what the simulation reports, step by step
            worker.events.put(("plan_event", {"type": "step", "index": i, "status": "running", "detail": ""}))
            worker.events.put(("plan_event", {"type": "step", "index": i, "status": "done", "detail": ""}))
        worker.events.put(("plan_event", {"type": "plan_done", "success": True, "seconds": 6.4}))
        for i in range(3):
            assert next_json(ws, "step", index=i, status="running")["detail"] == ""
            next_json(ws, "step", index=i, status="done")
        assert next_json(ws, "plan_done") == {"type": "plan_done", "success": True, "seconds": 6.4}
        ws.__exit__(None, None, None)


def test_a_failed_step_and_a_refusal_from_the_simulation_reach_the_page(cfg, workers):
    with serve(quick(cfg), workers) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the blue zone")
        next_json(ws, "plan")
        worker = workers.made[-1]
        worker.events.put(("plan_event", {"type": "step", "index": 1, "status": "failed",
                                          "detail": "I couldn't pick up the red block."}))
        worker.events.put(("plan_event", {"type": "plan_error", "message": "I couldn't pick up the red block.", "step": 1}))
        assert next_json(ws, "step", status="failed")["detail"] == "I couldn't pick up the red block."
        assert next_json(ws, "plan_error")["step"] == 1
        ws.__exit__(None, None, None)


def test_everyone_in_the_room_sees_the_plan_and_a_late_joiner_catches_up(cfg, workers):
    with serve(quick(cfg), workers) as client:
        a = open_session(client)
        instruct(a, "put the block in the purple zone")
        next_json(a, "plan")
        worker = workers.made[-1]
        worker.events.put(("plan_event", {"type": "step", "index": 0, "status": "running", "detail": ""}))
        next_json(a, "step")
        with client.websocket_connect("/ws") as b:               # a spectator joins mid-plan
            hello(b)
            assert next_json(b, "role")["role"] == "spectator"
            assert next_json(b, "plan")["zone"] == "PURPLE_ZONE"
            assert next_json(b, "step", index=0)["status"] == "running"
        a.__exit__(None, None, None)


# --------------------------------------------------------------- the planner service
def test_the_planners_plan_is_used_and_marked_as_the_planners(cfg, workers):
    planner = planner_with(lambda r: httpx.Response(200, json=PLANNER_PLAN))
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "the one that is the colour of the sky")
        plan = next_json(ws, "plan")
        assert plan["source"] == "planner" and plan["model"] == "planner-500m@v1" and plan["zone"] == "BLUE_ZONE"
        wait_until(lambda: plans_sent(workers.made[-1]))
        assert plans_sent(workers.made[-1])[0]["zone"] == "BLUE_ZONE"
        ws.__exit__(None, None, None)


def test_a_planner_outage_falls_back_and_says_so(cfg, workers):
    planner = planner_with(lambda r: httpx.Response(503, text="loading"))
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the green zone")
        plan = next_json(ws, "plan")
        assert plan["source"] == "fallback" and "503" in plan["detail"] and plan["zone"] == "GREEN_ZONE"
        ws.__exit__(None, None, None)


def test_a_slow_planner_shows_the_waking_up_notice_then_times_out_into_the_fallback(cfg, workers):
    class Sleepy(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            await asyncio.sleep(5)
            return httpx.Response(200, json=PLANNER_PLAN)

    planner = PlannerClient("http://planner.test", timeout_s=0.6, slow_after_s=0.2, transport=Sleepy())
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the green zone")
        assert next_json(ws, "plan_wait")["waking"] is True
        plan = next_json(ws, "plan")
        assert plan["source"] == "fallback" and "no answer within" in plan["detail"]
        ws.__exit__(None, None, None)


def test_the_planner_refusing_is_shown_and_nothing_runs(cfg, workers):
    planner = planner_with(lambda r: httpx.Response(422, json={"error": "unsupported", "message": "I can't make tea."}))
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "make me tea")
        assert next_json(ws, "plan_error")["message"] == "I can't make tea."
        sync(ws)
        assert plans_sent(workers.made[-1]) == []
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("text, words", [
    ("make me tea", "block into a coloured zone"),
    ("place the blue block in the green zone", "blue block"),
    ("put the block in the red zone", "no red zone"),
])
def test_the_fallback_planners_refusals_are_shown_in_plain_words(cfg, workers, text, words):
    with serve(quick(cfg), workers) as client:
        ws = open_session(client)
        instruct(ws, text)
        assert words in next_json(ws, "plan_error")["message"]
        sync(ws)
        assert plans_sent(workers.made[-1]) == []
        ws.__exit__(None, None, None)


def test_a_plan_that_breaks_the_spec_is_never_run_and_is_explained(cfg, workers):
    bad = {**PLANNER_PLAN, "steps": [STEPS[1], STEPS[0], STEPS[2], STEPS[3]]}       # PICK before FIND
    planner = planner_with(lambda r: httpx.Response(200, json=bad))
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "make me tea")        # not a v1 plan, and the fallback refuses the words too
        assert "coloured zone" in next_json(ws, "plan_error")["message"]
        sync(ws)
        assert plans_sent(workers.made[-1]) == []
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("steps", [
    [STEPS[1], STEPS[0], STEPS[2], STEPS[3]],               # wrong order
    [STEPS[0], STEPS[1], STEPS[3]],                         # no PLACE
    [*STEPS[:3], GREEN, STEPS[3]],                          # five steps
])
def test_an_out_of_spec_planner_plan_is_replaced_by_the_fallbacks_when_it_can_plan_the_instruction(cfg, workers,
                                                                                                    steps):
    planner = planner_with(lambda r: httpx.Response(200, json={**PLANNER_PLAN, "steps": steps}))
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the green zone")
        plan = next_json(ws, "plan")
        assert plan["source"] == "fallback" and plan["steps"] == STEPS
        assert "FIND, PICK, PLACE, END" in plan["detail"] or "steps" in plan["detail"]
        ws.__exit__(None, None, None)


def test_a_destination_this_scene_lacks_is_never_run(cfg, workers):
    """Schema-valid (PURPLE_ZONE is a v1 name) but not in this scene's lists: the scene checks catch it."""
    two_zones = cfg.replace(scene=dataclasses.replace(cfg.scene, zones=cfg.scene.zones[:2]))
    assert "PURPLE_ZONE" not in [z.name for z in two_zones.scene.zones]
    purple = {**PLANNER_PLAN, "steps": [*STEPS[:2], {"action": "PLACE", "location": "PURPLE_ZONE"}, STEPS[3]]}
    planner = planner_with(lambda r: httpx.Response(200, json=purple))
    with serve(quick(two_zones), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "put the block in the purple zone")   # the rules refuse too: no purple zone here
        assert "purple" in next_json(ws, "plan_error")["message"].lower()
        sync(ws)
        assert plans_sent(workers.made[-1]) == []
        ws.__exit__(None, None, None)


# ------------------------------------------------------------------ who may ask, how often
def test_a_spectator_cannot_instruct_and_only_they_are_told(cfg, workers):
    with serve(quick(cfg), workers) as client:
        a = open_session(client)
        with client.websocket_connect("/ws") as b:
            hello(b)
            assert next_json(b, "role")["role"] == "spectator"
            instruct(b, "place the block in the green zone")
            assert "Only the person driving" in next_json(b, "plan_error")["message"]
            sync(a)
            assert plans_sent(workers.made[-1]) == []
        a.__exit__(None, None, None)


def test_instructions_are_rate_limited_per_person(cfg, workers):
    with serve(cfg.replace(planning=dataclasses.replace(cfg.planning, min_interval_s=5.0)), workers) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the green zone")
        next_json(ws, "plan")
        instruct(ws, "place the block in the blue zone")
        assert "wait a few seconds" in next_json(ws, "plan_error")["message"]
        sync(ws)
        assert len(plans_sent(workers.made[-1])) == 1
        ws.__exit__(None, None, None)


def test_the_interval_is_measured_from_the_last_accepted_instruction(cfg, workers):
    with serve(cfg.replace(planning=dataclasses.replace(cfg.planning, min_interval_s=0.4)), workers) as client:
        ws = open_session(client)
        instruct(ws, "")                                         # refused, but it must not start the clock
        assert "Type an instruction" in next_json(ws, "plan_error")["message"]
        instruct(ws, "place the block in the green zone")
        next_json(ws, "plan")
        time.sleep(0.5)
        instruct(ws, "place the block in the blue zone")
        assert next_json(ws, "plan")["zone"] == "BLUE_ZONE"
        ws.__exit__(None, None, None)


@pytest.mark.parametrize("text, message", [
    ("", "Type an instruction"),
    ("   ", "Type an instruction"),
    ("place the block in the green zone " + "please " * 30, "at most 200 characters"),
])
def test_empty_and_overlong_instructions_are_refused_with_a_reason(cfg, workers, text, message):
    with serve(quick(cfg), workers) as client:
        ws = open_session(client)
        instruct(ws, text)
        assert message in next_json(ws, "plan_error")["message"]
        ws.__exit__(None, None, None)


def test_exactly_200_characters_is_fine(cfg, workers):
    text = ("place the block in the green zone " + "please " * 30)[:200]
    assert len(text) == 200
    with serve(quick(cfg), workers) as client:
        ws = open_session(client)
        instruct(ws, text)
        assert next_json(ws, "plan")["zone"] == "GREEN_ZONE"
        ws.__exit__(None, None, None)


def test_a_second_instruction_while_the_planner_is_thinking_is_refused(cfg, workers):
    class Sleepy(httpx.AsyncBaseTransport):
        async def handle_async_request(self, request):
            await asyncio.sleep(0.5)
            return httpx.Response(200, json=PLANNER_PLAN)

    planner = PlannerClient("http://planner.test", transport=Sleepy())
    with serve(quick(cfg), workers, planner=planner) as client:
        ws = open_session(client)
        instruct(ws, "place the block in the blue zone")
        instruct(ws, "place the block in the green zone")
        assert "still working" in next_json(ws, "plan_error")["message"]
        assert next_json(ws, "plan")["zone"] == "BLUE_ZONE"
        ws.__exit__(None, None, None)


def test_the_lift_task_takes_no_instructions(cfg, workers):
    with serve(quick(cfg), workers, task="lift") as client:
        ws = open_session(client)
        instruct(ws, "place the block in the green zone")
        assert "does not take instructions" in next_json(ws, "plan_error")["message"]
        ws.__exit__(None, None, None)


# ---------------------------------------------------------------- with the real simulation
def test_end_to_end_an_instruction_moves_the_real_arm_and_the_block_lands_in_the_zone(cfg):
    """instruct -> planner (fallback rules) -> validated plan -> the real worker process runs the learned skills."""
    c = quick(cfg)
    c = dataclasses.replace(c, remote=dataclasses.replace(c.remote, frame_size=[96, 72]))
    with serve(c, WorkerHandle, **PATIENT) as client:
        ws = open_session(client)
        next_frame(ws, timeout=60)                               # the simulation is up
        instruct(ws, "put the red cube on the purple pad")
        plan = next_json(ws, "plan", timeout=30)
        assert [s["action"] for s in plan["steps"]] == ["FIND", "PICK", "PLACE", "END"] and plan["zone"] == "PURPLE_ZONE"
        seen, retries = [], []                                   # step events arrive in order, then the end
        while not seen or seen[-1] != (3, "done"):
            msg = next_json(ws, "step", timeout=60)
            if msg["status"] == "running" and seen and seen[-1] == (msg["index"], "running"):
                retries.append(msg["detail"])                    # the scene is random: some need a second look
            else:
                seen.append((msg["index"], msg["status"]))
            assert msg["status"] != "failed", msg
        assert seen == [(0, "running"), (0, "done"), (1, "running"), (1, "done"), (2, "running"), (2, "done"),
                        (3, "running"), (3, "done")]
        assert set(retries) <= {"missed: looking again", "trying again"}   # never a silent one
        done = next_json(ws, "plan_done", timeout=60)
        assert done["success"] is True and 0 < done["seconds"] < 60
        end = next_json(ws, "episode_end", timeout=30)
        assert end["outcome"] == "SUCCESS" and end["driver"] == "plan"
        ws.__exit__(None, None, None)


def test_end_to_end_a_key_press_cancels_the_plan_on_the_real_simulation(cfg):
    c = quick(cfg)
    c = dataclasses.replace(c, remote=dataclasses.replace(c.remote, frame_size=[96, 72]))
    with serve(c, WorkerHandle, **PATIENT) as client:
        ws = open_session(client)
        next_frame(ws, timeout=60)
        instruct(ws, "place the block in the green zone")
        next_json(ws, "plan", timeout=30)
        next_json(ws, "step", index=1, status="running", timeout=60)
        send(ws, {"type": "controls", "seq": 1, "held": ["up"]})
        assert "took the controls" in next_json(ws, "plan_error", timeout=30)["message"]
        assert next_json(ws, "state", driver="human", timeout=10)["plan_step"] is None
        ws.__exit__(None, None, None)


def test_a_plan_that_has_ended_is_not_replayed_to_the_next_person_who_joins(cfg, workers):
    """The catch-up is for a plan still running: nobody is shown a stale 'Done' from before they came."""
    with serve(quick(cfg), workers) as client:
        a = open_session(client)
        instruct(a, "place the block in the green zone")
        next_json(a, "plan")
        worker = workers.made[-1]
        worker.events.put(("plan_event", {"type": "plan_done", "success": True, "seconds": 1.5}))
        next_json(a, "plan_done")
        with client.websocket_connect("/ws") as b:
            hello(b)
            assert next_json(b, "role")["role"] == "spectator"
            sync(b)
            send(b, {"type": "ping", "t": 1.0})
            seen = []
            for _ in range(5):                                   # whatever else arrives, no plan messages
                try:
                    seen.append(next_json(b, "plan", timeout=0.3))
                except Exception:
                    break
            assert seen == []
        a.__exit__(None, None, None)


def test_a_refused_instruction_leaves_nothing_to_replay(cfg, workers):
    with serve(quick(cfg), workers) as client:
        a = open_session(client)
        instruct(a, "make me tea")
        next_json(a, "plan_error")
        assert client.app.state.server.rooms["main"].plan_log == []
        a.__exit__(None, None, None)


# ------------------------------------------------------ waking a planner that scales to zero
def counting_planner():
    hits = []

    def handler(request):
        hits.append(request.url.path)
        return httpx.Response(200, json={"ok": True, "model": "m", "loaded": True})

    return planner_with(handler), hits


def test_opening_the_page_wakes_the_planner_once_per_keep_warm_period(cfg, workers):
    planner, hits = counting_planner()
    with serve(quick(cfg, keep_warm_s=60.0), workers, planner=planner) as client:
        ws = open_session(client)
        wait_until(lambda: hits == ["/healthz"])
        second = client.websocket_connect("/ws")          # a second page within the period: no second wake-up
        second.__enter__()
        client.opened.append(second)
        hello(second)
        time.sleep(0.2)                                    # several housekeeping sweeps
        assert hits == ["/healthz"]
        second.__exit__(None, None, None)
        ws.__exit__(None, None, None)


def test_the_planner_is_woken_again_while_someone_stays_on_the_page(cfg, workers):
    planner, hits = counting_planner()
    with serve(quick(cfg, keep_warm_s=0.1), workers, planner=planner) as client:
        ws = open_session(client)
        wait_until(lambda: len(hits) >= 3)
        ws.__exit__(None, None, None)
        time.sleep(0.3)
        settled = len(hits)
        time.sleep(0.4)
        assert len(hits) == settled                        # nobody on the page: the planner may scale to zero


def test_keep_warm_zero_never_wakes_the_planner(cfg, workers):
    planner, hits = counting_planner()
    with serve(quick(cfg, keep_warm_s=0.0), workers, planner=planner) as client:
        ws = open_session(client)
        time.sleep(0.3)
        assert hits == []
        ws.__exit__(None, None, None)
