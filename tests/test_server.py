"""The HTTP API: auth, starting runs, one run at a time, downloads, the weekly schedule."""

import functools
import threading
import time
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pytest
from conftest import fake_fetch
from fastapi.testclient import TestClient

import abad.server as server
from abad.pipeline import new_run, read_status, run_pipeline, write_status
from abad.server import create_app, next_weekly, parse_weekly

TOKEN = "test-token-0123456789"
AUTH = {"Authorization": f"Bearer {TOKEN}"}


@pytest.fixture
def api(settings, monkeypatch):
    settings.api_token = TOKEN
    monkeypatch.setattr(server, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    with TestClient(create_app(settings)) as client:
        yield client


def wait_done(client, run_id, timeout=60):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        view = client.get(f"/runs/{run_id}", headers=AUTH).json()
        if view["status"] not in ("queued", "running"):
            return view
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish")


def test_health_needs_no_token(api):
    res = api.get("/healthz")
    assert res.status_code == 200 and res.json()["ok"] is True


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": TOKEN}])
def test_endpoints_need_the_token(api, headers):
    assert api.get("/runs", headers=headers).status_code == 401
    assert api.post("/runs", headers=headers, json={}).status_code == 401


def test_run_and_download(api):
    res = api.post("/runs", headers=AUTH, json={"date": "2030-03-03", "ai": False, "render": False})
    assert res.status_code == 202
    run_id = res.json()["run_id"]
    view = wait_done(api, run_id)
    assert view["status"] == "warnings" and view["deck"] == "300303_자막2.pptx"
    assert view["report"]["slide_count"] > 20
    assert "service.json" in view["files"] and "status.json" not in view["files"]

    deck_url = urlsplit(view["deck_url"])
    res = api.get(f"{deck_url.path}?{deck_url.query}")  # the download key works without the token
    assert res.status_code == 200 and res.content[:2] == b"PK"
    assert api.get(deck_url.path).status_code == 401
    assert api.get(f"{deck_url.path}?key=wrong").status_code == 401
    assert api.get(f"/runs/{run_id}/deck", headers=AUTH).status_code == 200

    report = api.get(f"/runs/{run_id}/report.md", headers=AUTH)
    assert report.status_code == 200 and report.text.startswith("# 2030-03-03 자막2")
    assert api.get(f"/runs/{run_id}/files/service.json", headers=AUTH).status_code == 200
    assert api.get(f"/runs/{run_id}/files/status.json", headers=AUTH).status_code == 404
    assert api.get(f"/runs/{run_id}/files/.hidden", headers=AUTH).status_code == 404
    assert api.get(f"/runs/{run_id}/files/..%2Fx", headers=AUTH).status_code == 404

    assert api.get("/runs/latest", headers=AUTH).json()["run_id"] == run_id
    assert [r["run_id"] for r in api.get("/runs", headers=AUTH).json()] == [run_id]
    assert api.get("/runs/../../etc", headers=AUTH).status_code == 404
    assert api.get("/runs/20300303-000000-300303-ffff", headers=AUTH).status_code == 404


def test_wait_returns_the_finished_run(api):
    res = api.post("/runs", headers=AUTH, json={"date": "2030-03-03", "wait": True, "ai": False, "render": False})
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "warnings" and body["report"]["service_date"] == "2030-03-03"


def test_one_run_at_a_time(settings, monkeypatch):
    settings.api_token = TOKEN
    release = threading.Event()

    def slow(*args, **kwargs):
        release.wait(30)
        return run_pipeline(*args, fetch=fake_fetch(), **kwargs)

    monkeypatch.setattr(server, "run_pipeline", slow)
    with TestClient(create_app(settings)) as client:
        first = client.post("/runs", headers=AUTH, json={"date": "2030-03-03", "ai": False, "render": False})
        assert first.status_code == 202
        busy = client.post("/runs", headers=AUTH, json={"date": "2030-03-03"})
        assert busy.status_code == 409
        assert client.get("/healthz").json()["running"] == first.json()["run_id"]
        release.set()
        wait_done(client, first.json()["run_id"])
        again = client.post("/runs", headers=AUTH, json={"date": "2030-03-03", "ai": False, "render": False})
        assert again.status_code == 202
        wait_done(client, again.json()["run_id"])


def test_bad_date_is_rejected(api):
    assert api.post("/runs", headers=AUTH, json={"date": "next week"}).status_code == 422


def test_no_auth_mode(settings, monkeypatch):
    settings.allow_no_auth = True
    monkeypatch.setattr(server, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    with TestClient(create_app(settings)) as client:
        assert client.get("/runs").status_code == 200


def test_interrupted_runs_are_marked_failed_on_start(settings):
    from datetime import date

    run_id, run_dir = new_run(settings, date(2030, 3, 3))
    write_status(run_dir, run_id=run_id, status="running")
    with TestClient(create_app(settings)):
        pass
    status = read_status(run_dir)
    assert status["status"] == "failed" and "interrupted" in status["error"]


def test_weekly_schedule():
    assert parse_weekly("SAT 21:00") == (5, 21, 0)
    assert parse_weekly("saturday 9:05") == (5, 9, 5)
    with pytest.raises(ValueError):
        parse_weekly("every saturday")
    tz = ZoneInfo("Asia/Seoul")
    friday = datetime(2030, 3, 1, 12, 0, tzinfo=tz)
    assert next_weekly("SAT 21:00", friday) == datetime(2030, 3, 2, 21, 0, tzinfo=tz)
    just_after = datetime(2030, 3, 2, 21, 0, 1, tzinfo=tz)
    assert next_weekly("SAT 21:00", just_after) == datetime(2030, 3, 9, 21, 0, tzinfo=tz)
