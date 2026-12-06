"""The HTTP API: auth, starting runs, one run at a time, downloads, the weekly schedule."""

import functools
import json
import threading
import time
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

import pytest
from conftest import fake_fetch
from fastapi.testclient import TestClient

import abad.notify as notifications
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
    assert view["deck_url"] and view["report_url"]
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


# -- review fixes ---------------------------------------------------------------------------------------
def test_times_out_of_range_are_refused_at_startup(settings):
    for spec in ("SAT 24:00", "SUN 7:60"):
        with pytest.raises(ValueError, match="00:00 to 23:59"):
            parse_weekly(spec)
        settings.weekly_at = spec
        with pytest.raises(ValueError):
            create_app(settings)


def test_a_notify_url_without_https_is_refused_at_startup(settings):
    settings.notify_url = "hooks.slack.com/services/T000/B000/XXXX"
    with pytest.raises(ValueError, match="https://"):
        create_app(settings)


def test_a_notification_that_cannot_be_sent_does_not_fail_the_run(api, settings, monkeypatch):
    sent = []

    def broken(req, timeout):
        sent.append(req)
        raise OSError("connection refused")

    settings.notify_url = "https://hooks.example.org/abad"
    monkeypatch.setattr(notifications.urllib.request, "urlopen", broken)
    res = api.post("/runs", headers=AUTH, json={"date": "2030-03-03", "ai": False, "render": False})
    view = wait_done(api, res.json()["run_id"])
    assert view["status"] == "warnings" and view["deck"]
    deadline = time.monotonic() + 10
    while not sent and time.monotonic() < deadline:
        time.sleep(0.05)
    assert sent and sent[0].get_header("User-agent", "").startswith("abad-deck-builder/")
    # Even a malformed address only logs a warning.
    settings.notify_url = "not a url"
    server.notify(settings, run_pipeline(settings, "2030-03-03", fetch=fake_fetch(), use_ai=False, render=False))


@pytest.mark.parametrize("header", ["Bearer é".encode("latin-1"), "Bearer 아바드".encode("utf-8")])
def test_non_ascii_credentials_get_401_not_500(api, header):
    assert api.get("/runs", headers={"Authorization": header}).status_code == 401
    res = api.post("/runs", headers=AUTH, json={"date": "2030-03-03", "wait": True, "ai": False, "render": False})
    run_id = res.json()["run_id"]
    assert api.get(f"/runs/{run_id}/deck?key=é").status_code == 401


def test_a_non_ascii_token_works(settings, monkeypatch):
    settings.api_token = "아바드자막비밀번호"
    monkeypatch.setattr(server, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    with TestClient(create_app(settings)) as client:
        # curl sends the token's UTF-8 bytes as typed
        assert client.get("/runs", headers={"Authorization": b"Bearer " + settings.api_token.encode()}).status_code == 200
        assert client.get("/runs", headers={"Authorization": "Bearer wrong"}).status_code == 401


@pytest.mark.parametrize("env,port", [(None, 8000), ("", 8000), ("9123", 9123), (" 8765 ", 8765),
                                      ("0", None), ("70000", None), ("http", None)])
def test_serve_listens_on_abad_port(settings, monkeypatch, env, port):
    """The Docker health check probes ABAD_PORT, so `serve` must listen there when --port is not given."""
    import uvicorn

    from abad.__main__ import main

    monkeypatch.setenv("ABAD_API_TOKEN", TOKEN)
    monkeypatch.setenv("ABAD_HUB_URL", "https://www.notion.so/" + "0" * 32)
    monkeypatch.setenv("ABAD_DATA_DIR", str(settings.data_dir))
    if env is None:
        monkeypatch.delenv("ABAD_PORT", raising=False)
    else:
        monkeypatch.setenv("ABAD_PORT", env)
    seen = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, host, port, log_level: seen.update(host=host, port=port))
    code = main(["serve"])
    if port is None:
        assert code == 2 and not seen
    else:
        assert code == 0 and seen == {"host": "0.0.0.0", "port": port}
        assert main(["serve", "--port", "8001"]) == 0 and seen["port"] == 8001  # an explicit --port still wins


# -- operations review ------------------------------------------------------------------------------
def test_api_docs_are_not_served(api):
    """FastAPI's generated docs would be the only pages served without the token."""
    for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
        assert api.get(path).status_code == 404
        assert api.get(path, headers=AUTH).status_code == 404


@pytest.mark.parametrize("zone", ["KST", "Asia/Nowhere", "", "/etc/localtime"])
def test_a_bad_time_zone_is_refused_at_startup(settings, zone):
    settings.timezone = zone
    with pytest.raises(ValueError, match="ABAD_TZ must be an IANA time zone such as Asia/Seoul"):
        create_app(settings)


def test_the_schedule_survives_a_bad_time_zone(settings, caplog):
    settings.weekly_at = "SAT 21:00"
    settings.timezone = "KST"  # create_app refuses it; the scheduler thread must not die on it either
    stop = threading.Event()
    before = set(threading.enumerate())
    server.start_scheduler(settings, server.Runner(settings), stop)
    thread = next(t for t in set(threading.enumerate()) - before if t.name == "weekly-scheduler")
    deadline = time.monotonic() + 10
    while "scheduled run failed to start" not in caplog.text and time.monotonic() < deadline:
        time.sleep(0.02)
    assert "scheduled run failed to start" in caplog.text
    assert thread.is_alive()  # waiting to try again
    stop.set()
    thread.join(10)
    assert not thread.is_alive()


def _capture_notifications(monkeypatch) -> list[str]:
    texts: list[str] = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"ok"

    def urlopen(req, timeout):
        texts.append(json.loads(req.data.decode("utf-8"))["text"])
        return Answer()

    monkeypatch.setattr(notifications.urllib.request, "urlopen", urlopen)
    return texts


def _wait_for(items, timeout=10):
    deadline = time.monotonic() + timeout
    while not items and time.monotonic() < deadline:
        time.sleep(0.05)
    assert items
    return items


def test_a_finished_run_notifies_with_its_deck_and_report_links(api, settings, monkeypatch):
    settings.public_base_url = "https://abad.example.org"
    settings.notify_url = "https://hooks.example.org/abad"
    texts = _capture_notifications(monkeypatch)
    res = api.post("/runs", headers=AUTH, json={"date": "2030-03-03", "ai": False, "render": False})
    view = wait_done(api, res.json()["run_id"])
    text = _wait_for(texts)[0]
    assert text.splitlines()[0] == view["summary"]
    assert f"Deck: {view['deck_url']}" in text and f"Report: {view['report_url']}" in text
    assert view["deck_url"].startswith("https://abad.example.org/runs/")


def test_a_failed_run_links_its_report_and_says_why(settings, monkeypatch):
    settings.api_token = TOKEN
    settings.public_base_url = "https://abad.example.org"
    settings.notify_url = "https://hooks.example.org/abad"

    def broken(service_date, settings_, run_dir):
        raise RuntimeError("Notion is down")

    monkeypatch.setattr(server, "run_pipeline", functools.partial(run_pipeline, fetch=broken))
    texts = _capture_notifications(monkeypatch)
    with TestClient(create_app(settings)) as client:
        res = client.post("/runs", headers=AUTH, json={"date": "2030-03-03", "ai": False, "render": False})
        view = wait_done(client, res.json()["run_id"])
        assert view["status"] == "failed" and view["deck"] == ""
        assert view["summary"] == "2030-03-03 자막2: failed — RuntimeError: Notion is down"
        assert "deck_url" not in view and view["report_url"].startswith("https://abad.example.org/runs/")
        report = urlsplit(view["report_url"])
        res = client.get(f"{report.path}?{report.query}")  # the download key works without the token
        assert res.status_code == 200 and "Notion is down" in res.text
        listed = client.get("/runs", headers=AUTH).json()[0]
        assert "report_url" in listed and "deck_url" not in listed
    text = _wait_for(texts)[0]
    assert text.splitlines()[0] == view["summary"]
    assert f"Report: {view['report_url']}" in text and "Deck:" not in text


def test_an_interrupted_run_says_why_in_its_summary(settings):
    from datetime import date

    run_id, run_dir = new_run(settings, date(2030, 3, 3))
    write_status(run_dir, run_id=run_id, service_date="2030-03-03", status="queued")
    with TestClient(create_app(settings)):
        pass
    assert read_status(run_dir)["summary"] == "2030-03-03 자막2: failed — interrupted (the server restarted)"
