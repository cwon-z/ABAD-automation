"""scripts/trigger.sh against a small fake server: what it saves, and its exit status (0, 1 or 2)."""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "trigger.sh"
TOKEN = "test-token"
DECK = "261206_자막2.pptx"

pytestmark = pytest.mark.skipif(not (shutil.which("bash") and shutil.which("curl")), reason="needs bash and curl")


def _json(status: int, body: dict, separators=(",", ":")) -> tuple[int, bytes]:
    """An answer as the real server writes it: compact JSON, Korean as is."""
    return status, json.dumps(body, ensure_ascii=False, separators=separators).encode()


class FakeServer:
    """Answers each route with its queued answers in turn; the last one repeats."""

    def __init__(self, routes: dict[str, list[tuple[int, bytes]]]):
        self.routes = routes
        self.seen: list[tuple[str, str, str]] = []  # method, path, body
        server = self

        class Handler(BaseHTTPRequestHandler):
            def _answer(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode() if length else ""
                server.seen.append((method, self.path, body))
                if self.headers.get("Authorization") != f"Bearer {TOKEN}":
                    status, payload = _json(401, {"detail": "wrong token"})
                else:
                    queue = server.routes.get(f"{method} {self.path}")
                    if not queue:
                        status, payload = _json(404, {"detail": "not found"})
                    else:
                        status, payload = queue.pop(0) if len(queue) > 1 else queue[0]
                self.send_response(status)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def do_GET(self) -> None:  # noqa: N802 - the name http.server calls
                self._answer("GET")

            def do_POST(self) -> None:  # noqa: N802
                self._answer("POST")

            def log_message(self, *args) -> None:  # quiet
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def server():
    servers: list[FakeServer] = []

    def make(routes):
        servers.append(FakeServer(routes))
        return servers[-1]

    yield make
    for s in servers:
        s.close()


def _run(url: str, out: Path, *args: str, token: str = TOKEN, **env: str) -> subprocess.CompletedProcess:
    full_env = {**os.environ, "ABAD_URL": url, "ABAD_API_TOKEN": token, "ABAD_OUT": str(out), "ABAD_POLL": "0",
                "NO_PROXY": "127.0.0.1", "no_proxy": "127.0.0.1", **env}
    return subprocess.run(["bash", str(SCRIPT), *args], env=full_env, capture_output=True, text=True, timeout=120)


def _done(status: str = "ok", **extra) -> tuple[int, bytes]:
    return _json(200, {"run_id": "r1", "status": status, "summary": f"2026-12-06 · {status}", "deck": DECK, **extra})


def _routes(*polls: tuple[int, bytes]) -> dict:
    return {
        "POST /runs": [_json(202, {"run_id": "r1", "status": "queued"})],
        "GET /runs/r1": list(polls),
        "GET /runs/r1/deck": [(200, b"PK-deck")],
        "GET /runs/r1/report.md": [(200, "# report\n".encode())],
    }


def test_a_finished_run_is_saved(server, tmp_path):
    fake = server(_routes(_json(200, {"run_id": "r1", "status": "running"}), _done("warnings")))
    res = _run(fake.url, tmp_path, "2026-12-06")
    assert res.returncode == 0, res.stderr
    assert (tmp_path / DECK).read_bytes() == b"PK-deck"
    assert (tmp_path / "261206_자막2_report.md").read_text() == "# report\n"
    assert "status: warnings" in res.stdout
    assert fake.seen[0] == ("POST", "/runs", '{"date":"2026-12-06"}')


def test_no_ai_and_no_date_are_sent_as_asked(server, tmp_path):
    fake = server(_routes(_done()))
    assert _run(fake.url, tmp_path, ABAD_NO_AI="1").returncode == 0
    assert fake.seen[0] == ("POST", "/runs", '{"ai":false}')


def test_a_failed_run_exits_1_with_its_error(server, tmp_path):
    fake = server(_routes(_done("failed", error="Notion did not answer")))
    res = _run(fake.url, tmp_path)
    assert res.returncode == 1
    assert "Notion did not answer" in res.stderr
    assert not (tmp_path / DECK).exists()


def test_a_wrong_token_exits_1(server, tmp_path):
    fake = server(_routes(_done()))
    res = _run(fake.url, tmp_path, token="wrong")
    assert res.returncode == 1 and "HTTP 401" in res.stderr


def test_a_run_already_in_progress_exits_1(server, tmp_path):
    fake = server({"POST /runs": [_json(409, {"detail": "a run is in progress"})]})
    res = _run(fake.url, tmp_path)
    assert res.returncode == 1 and "already in progress" in res.stderr


def test_a_server_that_is_not_there_exits_1(tmp_path):
    with socket.socket() as s:  # a port nothing listens on
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    res = _run(f"http://127.0.0.1:{port}", tmp_path)
    assert res.returncode == 1 and "could not start a run" in res.stderr


def test_a_malformed_date_exits_2(tmp_path):
    res = _run("http://127.0.0.1:9", tmp_path, "6/12/2026")
    assert res.returncode == 2


def test_a_server_error_while_waiting_is_ridden_out(server, tmp_path):
    fake = server(_routes((503, b"restarting"), _json(200, {"run_id": "r1", "status": "running"}), _done()))
    res = _run(fake.url, tmp_path)
    assert res.returncode == 0, res.stderr
    assert "HTTP 503" in res.stderr and (tmp_path / DECK).exists()


def test_a_run_the_server_does_not_know_ends_the_wait(server, tmp_path):
    fake = server({"POST /runs": [_json(202, {"run_id": "r1", "status": "queued"})]})
    res = _run(fake.url, tmp_path)
    assert res.returncode == 1 and "HTTP 404" in res.stderr


def test_a_failed_download_exits_1(server, tmp_path):
    routes = _routes(_done())
    del routes["GET /runs/r1/deck"]
    res = _run(server(routes).url, tmp_path)
    assert res.returncode == 1 and "could not download" in res.stderr


def test_a_deck_name_is_kept_inside_the_output_folder(server, tmp_path):
    out = tmp_path / "out"
    fake = server(_routes(_done(deck="../../escaped.pptx")))
    fake.routes["GET /runs/r1/deck"] = [(200, b"PK")]
    assert _run(fake.url, out).returncode == 0
    assert (out / "escaped.pptx").exists() and not (tmp_path / "escaped.pptx").exists()


def test_a_run_that_does_not_finish_in_time_exits_1(server, tmp_path):
    fake = server(_routes(_json(200, {"run_id": "r1", "status": "running"})))
    res = _run(fake.url, tmp_path, ABAD_TIMEOUT="0", ABAD_POLL="1")
    assert res.returncode == 1 and "still running" in res.stderr


def test_spaced_json_and_escaped_quotes_are_read(server, tmp_path):
    spaced = (", ", ": ")
    fake = server({
        "POST /runs": [_json(202, {"run_id": "r1", "status": "queued"}, spaced)],
        "GET /runs/r1": [_json(200, {"run_id": "r1", "status": "failed", "error": 'no "찬양" page'}, spaced)],
    })
    res = _run(fake.url, tmp_path)
    assert res.returncode == 1 and 'no "찬양" page' in res.stderr
