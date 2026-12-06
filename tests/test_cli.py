"""The command line: settings checked before any work, and the run notification."""

import functools
import json

import pytest
import uvicorn
from conftest import HUB_URL, fake_fetch

import abad.notify as notifications
import abad.notion
import abad.pipeline
from abad.__main__ import main
from abad.pipeline import run_pipeline

TOKEN = "test-token-0123456789"


@pytest.fixture
def env(tmp_path, monkeypatch):
    """Settings for `python -m abad …`, all from the environment as in production."""
    monkeypatch.setenv("ABAD_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ABAD_HUB_URL", HUB_URL)
    monkeypatch.setenv("ABAD_KEEP_RUNS", "0")
    monkeypatch.setenv("ABAD_RENDER", "0")
    monkeypatch.setenv("ABAD_AI", "0")
    monkeypatch.setenv("ABAD_API_TOKEN", TOKEN)
    return tmp_path / "data"


@pytest.fixture
def sent(monkeypatch):
    """The notification bodies POSTed (nothing leaves the machine)."""
    bodies: list[dict] = []

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def read(self):
            return b"ok"

    def urlopen(req, timeout):
        bodies.append(json.loads(req.data.decode("utf-8")))
        return Answer()

    monkeypatch.setattr(notifications.urllib.request, "urlopen", urlopen)
    return bodies


def _never(*args, **kwargs):
    raise AssertionError("must not be reached with a bad ABAD_TZ")


@pytest.mark.parametrize("argv", [["run"], ["run", "--date", "2030-03-03"], ["fetch"], ["serve"]])
def test_a_bad_time_zone_is_a_clear_error_not_a_traceback(env, monkeypatch, capsys, argv):
    monkeypatch.setenv("ABAD_TZ", "KST")
    monkeypatch.setattr(abad.pipeline, "run_pipeline", _never)
    monkeypatch.setattr(abad.notion, "fetch_service", _never)
    monkeypatch.setattr(uvicorn, "run", _never)
    assert main(argv) == 2
    err = capsys.readouterr().err
    assert "ABAD_TZ must be an IANA time zone such as Asia/Seoul (got 'KST')" in err
    assert "Traceback" not in err


def test_serve_refuses_a_bad_setting_with_a_message(env, monkeypatch, capsys):
    monkeypatch.setenv("ABAD_WEEKLY_AT", "every saturday")
    monkeypatch.setattr(uvicorn, "run", _never)
    assert main(["serve"]) == 2
    assert "ABAD_WEEKLY_AT must look like 'SAT 21:00'" in capsys.readouterr().err


def test_run_sends_the_same_notification_as_the_server(env, monkeypatch, sent, capsys):
    monkeypatch.setenv("ABAD_NOTIFY_URL", "https://hooks.example.org/abad")
    monkeypatch.setenv("ABAD_PUBLIC_BASE_URL", "https://abad.example.org/")
    monkeypatch.setattr(abad.pipeline, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    assert main(["run", "--date", "2030-03-03"]) == 0
    assert len(sent) == 1
    text = sent[0]["text"]
    assert text.splitlines()[0] == capsys.readouterr().out.splitlines()[0]  # the summary the command printed
    assert "\nDeck: https://abad.example.org/runs/" in text and "/deck?key=" in text
    assert "\nReport: https://abad.example.org/runs/" in text
    assert "• [자막2] 영상: 영상 송출" in text and sent[0]["content"] == text[:1990]


def test_run_without_a_public_address_notifies_without_links(env, monkeypatch, sent):
    monkeypatch.setenv("ABAD_NOTIFY_URL", "https://hooks.example.org/abad")
    monkeypatch.setattr(abad.pipeline, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    assert main(["run", "--date", "2030-03-03"]) == 0
    assert len(sent) == 1 and "Deck:" not in sent[0]["text"] and "Report:" not in sent[0]["text"]


def test_no_notify_skips_the_notification(env, monkeypatch, sent):
    monkeypatch.setenv("ABAD_NOTIFY_URL", "https://hooks.example.org/abad")
    monkeypatch.setattr(abad.pipeline, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    assert main(["run", "--date", "2030-03-03", "--no-notify"]) == 0
    assert sent == []


def test_a_failed_run_notifies_why_with_a_report_link_only(env, monkeypatch, sent):
    def broken(service_date, settings_, run_dir):
        raise RuntimeError("Notion is down")

    monkeypatch.setenv("ABAD_NOTIFY_URL", "https://hooks.example.org/abad")
    monkeypatch.setenv("ABAD_PUBLIC_BASE_URL", "https://abad.example.org")
    monkeypatch.setattr(abad.pipeline, "run_pipeline", functools.partial(run_pipeline, fetch=broken))
    assert main(["run", "--date", "2030-03-03"]) == 1
    text = sent[0]["text"]
    assert text.splitlines()[0] == "2030-03-03 자막2: failed — RuntimeError: Notion is down"
    assert "\nReport: https://abad.example.org/runs/" in text and "Deck:" not in text


def test_a_notification_that_cannot_be_sent_does_not_fail_the_command(env, monkeypatch, caplog):
    def refused(req, timeout):
        raise OSError("connection refused")

    monkeypatch.setenv("ABAD_NOTIFY_URL", "https://hooks.example.org/abad")
    monkeypatch.setattr(notifications.urllib.request, "urlopen", refused)
    monkeypatch.setattr(abad.pipeline, "run_pipeline", functools.partial(run_pipeline, fetch=fake_fetch()))
    assert main(["run", "--date", "2030-03-03"]) == 0
    assert "notification failed: connection refused" in caplog.text


def test_fetch_reports_a_notion_error_without_a_traceback(env, monkeypatch, capsys):
    def cleared(*args, **kwargs):
        raise abad.notion.NotionError("큐시트에 '경배와 찬양' 줄이 없습니다 (지금 큐시트는 1줄)")

    monkeypatch.setattr(abad.notion, "fetch_service", cleared)
    assert main(["fetch", "--date", "2030-03-03"]) == 1
    assert capsys.readouterr().err == "NotionError: 큐시트에 '경배와 찬양' 줄이 없습니다 (지금 큐시트는 1줄)\n"
