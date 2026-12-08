"""The planner client: asks the planner, and never leaves the page without a plan."""

import asyncio
import gzip

import httpx
import pytest

from pickplace.planning.client import MAX_REPLY_BYTES, PlannerClient
from pickplace.planning.fake_server import create_fake_planner_app
from pickplace.planning.spec import LOCATIONS_V1, OBJECTS_V1, PlannerRejected, PlanRequest

REQ = PlanRequest(instruction="place the block in the green zone", objects=list(OBJECTS_V1), locations=list(LOCATIONS_V1))
GOOD = {"spec_version": "1", "steps": [{"action": "FIND", "object": "RED_BLOCK"}, {"action": "PICK", "object": "RED_BLOCK"},
                                       {"action": "PLACE", "location": "BLUE_ZONE"}, {"action": "END"}],
        "confidence": 0.99, "model": "planner-500m@v1", "latency_ms": 12}


def run(coro):
    return asyncio.run(coro)


def client_for(handler, **kw) -> PlannerClient:
    return PlannerClient("http://planner.test", transport=httpx.MockTransport(handler), **kw)


def test_the_planner_answer_is_used_and_marked_as_the_planners():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["body"] = request.url.path, request.read()
        return httpx.Response(200, json=GOOD)

    result = run(client_for(handler).plan(REQ))
    assert (result.source, result.response.model) == ("planner", "planner-500m@v1")
    assert result.response.steps[2].location == "BLUE_ZONE"      # the planner's, not the fake's (green)
    assert seen["path"] == "/plan" and b"place the block in the green zone" in seen["body"]


def test_no_planner_url_means_the_fake_planner_and_says_so():
    result = run(PlannerClient(None).plan(REQ))
    assert result.source == "fallback" and result.response.steps[2].location == "GREEN_ZONE"
    assert "no planner" in result.detail


def test_it_talks_to_the_fake_planner_service_like_to_the_real_one():
    transport = httpx.ASGITransport(app=create_fake_planner_app())
    result = run(PlannerClient("http://fake.test", transport=transport).plan(REQ))
    assert result.source == "planner" and result.response.model == "fake-rules@v1"


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(500, text="boom"),
    lambda r: httpx.Response(503, json={"detail": "loading"}),
    lambda r: httpx.Response(200, text="<html>not json</html>"),
    lambda r: httpx.Response(200, json={"spec_version": "1", "steps": [{"action": "JUMP"}], "confidence": 1,
                                        "model": "m", "latency_ms": 1}),
    lambda r: httpx.Response(200, json={**GOOD, "spec_version": "2"}),
    lambda r: httpx.Response(422, text="not an error body"),
], ids=["500", "503", "html", "bad-step", "bad-version", "bad-422"])
def test_an_outage_or_a_malformed_answer_falls_back(handler):
    result = run(client_for(handler).plan(REQ))
    assert result.source == "fallback" and result.response.steps[2].location == "GREEN_ZONE"
    assert result.detail


def test_a_connection_error_falls_back():
    def handler(request):
        raise httpx.ConnectError("refused")

    assert run(client_for(handler).plan(REQ)).source == "fallback"


def test_a_slow_planner_is_given_the_timeout_then_replaced():
    async def go():
        async def slow(request):
            await asyncio.sleep(5)
            return httpx.Response(200, json=GOOD)

        class Slow(httpx.AsyncBaseTransport):
            async def handle_async_request(self, request):
                return await slow(request)

        called = []
        client = PlannerClient("http://planner.test", timeout_s=0.3, slow_after_s=0.1, transport=Slow())
        return await client.plan(REQ, on_slow=lambda: called.append(1)), called

    result, called = run(go())
    assert result.source == "fallback" and "0.3" in result.detail
    assert called == [1]                      # "planner waking up..." was shown once


def test_a_fast_planner_never_shows_the_waking_up_notice():
    called = []
    run(client_for(lambda r: httpx.Response(200, json=GOOD), slow_after_s=0.2).plan(REQ, on_slow=lambda: called.append(1)))
    assert called == []


@pytest.mark.parametrize("code", ["unsupported", "cannot_plan", "bad_request"])
def test_a_refusal_is_the_answer_and_does_not_fall_back(code):
    handler = lambda r: httpx.Response(422, json={"error": code, "message": "no can do"})
    with pytest.raises(PlannerRejected) as exc:
        run(client_for(handler).plan(REQ))
    assert (exc.value.code, exc.value.message) == (code, "no can do")


def test_health_check():
    assert run(client_for(lambda r: httpx.Response(200, json={"ok": True, "model": "m", "loaded": True})).healthy())
    assert not run(client_for(lambda r: httpx.Response(200, json={"ok": True, "model": "m", "loaded": False})).healthy())
    assert not run(client_for(lambda r: httpx.Response(500)).healthy())
    assert not run(PlannerClient(None).healthy())


def test_wake_waits_as_long_as_a_cold_start_and_never_raises():
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"], seen["timeout"] = request.url.path, request.extensions["timeout"]["read"]
        return httpx.Response(200, json={"ok": True, "model": "m", "loaded": True})

    assert run(client_for(handler, timeout_s=5.0).wake())
    assert seen == {"path": "/healthz", "timeout": 180.0}       # not the 5 s a plan gets: a cold start takes minutes
    assert not run(client_for(lambda r: httpx.Response(503)).wake())

    def down(request):
        raise httpx.ConnectError("refused")

    assert not run(client_for(down).wake())
    assert not run(PlannerClient(None).wake())


def _streamed(body: bytes, chunk: int = 4096, **headers) -> httpx.Response:
    """A response with no Content-Length, delivered in chunks (what a misbehaving server can send)."""
    class Chunks(httpx.AsyncByteStream):
        async def __aiter__(self):
            for i in range(0, len(body), chunk):
                yield body[i:i + chunk]

    return httpx.Response(200, headers=headers, stream=Chunks())


@pytest.mark.parametrize("handler", [
    lambda r: httpx.Response(200, json={**GOOD, "pad": "x" * MAX_REPLY_BYTES}),      # declares its size
    lambda r: _streamed(b'{"pad": "' + b"x" * (4 * MAX_REPLY_BYTES) + b'"}'),       # no size: cut off while reading
    lambda r: _streamed(gzip.compress(b'{"pad": "' + b"x" * (64 * MAX_REPLY_BYTES) + b'"}'),
                        **{"content-encoding": "gzip"}),                               # 4 MB that arrives as ~4 KB
], ids=["content-length", "streamed", "compressed"])
def test_an_oversized_reply_is_not_read_and_falls_back(handler):
    result = run(client_for(handler).plan(REQ))
    assert result.source == "fallback" and "more than" in result.detail
    assert not run(client_for(handler).healthy())


def test_a_health_answer_that_is_not_an_object_means_not_loaded():
    assert not run(client_for(lambda r: httpx.Response(200, json=["ok"])).healthy())


def test_timeout_must_be_positive():
    with pytest.raises(ValueError):
        PlannerClient("http://x", timeout_s=0)


# ------------------------------------------------------- the fixture runner (B7), against the fake service
def test_the_fixture_runner_passes_the_fake_planner_service_and_reports_mismatches(tmp_path):
    """scripts/run_plan_fixtures.py: the same shared fixtures, over real HTTP, as run against the real planner."""
    import subprocess
    import sys
    import threading
    import time
    from pathlib import Path

    import uvicorn

    from pickplace.planning.fake_server import create_fake_planner_app

    script = Path(__file__).resolve().parents[1] / "scripts" / "run_plan_fixtures.py"
    server = uvicorn.Server(uvicorn.Config(create_fake_planner_app(), host="127.0.0.1", port=0, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    url = f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    try:
        ok = subprocess.run([sys.executable, str(script), "--url", url, "--fake-only"], capture_output=True, text=True, timeout=60)
        assert ok.returncode == 0, ok.stdout + ok.stderr
        assert "33/33 passed" in ok.stdout
        # All 35 cases include the two "hard" wordings only a real model understands: the fake planner fails them,
        # and the runner says which and writes an issue ready to paste.
        report = tmp_path / "mismatches.md"
        bad = subprocess.run([sys.executable, str(script), "--url", url, "--markdown", str(report)],
                             capture_output=True, text=True, timeout=60)
        assert bad.returncode == 1 and "33/35 passed" in bad.stdout
        text = report.read_text()
        assert "hard-1" in text and "hard-2" in text and "lilac corner" in text and "2 of 35 cases failed" in text
    finally:
        server.should_exit = True
        thread.join(5)
