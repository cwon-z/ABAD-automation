"""Command line: `python -m abad run|serve|fetch|compare`."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from pathlib import Path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="abad", description="Build the weekly 자막2 deck from Notion.")
    sub = parser.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", help="build one deck now")
    run.add_argument("--date", help="service date YYYY-MM-DD (default: the coming Sunday)")
    run.add_argument("--no-ai", action="store_true", help="don't use AI (sheet music, long 광고 titles)")
    run.add_argument("--no-render", action="store_true", help="skip the LibreOffice preview")
    run.add_argument("--service-json", type=Path, help="rebuild from a saved service.json instead of Notion")
    run.add_argument("--arrangements", type=Path, help="JSON file of hand-written arrangements by song title")
    run.add_argument("--no-notify", action="store_true", help="don't send the summary to ABAD_NOTIFY_URL")

    serve = sub.add_parser("serve", help="run the HTTP API")
    serve.add_argument("--host", default="0.0.0.0")
    serve.add_argument("--port", type=int, help="default: ABAD_PORT, else 8000")

    fetch = sub.add_parser("fetch", help="only read Notion and save service.json")
    fetch.add_argument("--date", help="service date YYYY-MM-DD (default: the coming Sunday)")

    compare = sub.add_parser("compare", help="compare a deck with a reference deck, slide by slide")
    compare.add_argument("reference", type=Path)
    compare.add_argument("deck", type=Path)

    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    if args.command == "compare":
        from .compare import compare_decks

        result = compare_decks(args.reference, args.deck)
        print("\n".join(result.lines()))
        return 0 if result.same else 1

    from .config import check_timezone, load_settings

    settings = load_settings()
    try:
        check_timezone(settings.timezone)  # every command below reads dates in ABAD_TZ
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2

    if args.command == "serve":
        if not settings.api_token and not settings.allow_no_auth:
            print("Set ABAD_API_TOKEN (or ABAD_ALLOW_NO_AUTH=1 on a private network) before serving.", file=sys.stderr)
            return 2
        port = args.port if args.port is not None else env_port()
        if port is None:
            print("ABAD_PORT must be a port number from 1 to 65535.", file=sys.stderr)
            return 2
        import uvicorn

        from .server import create_app

        try:
            app = create_app(settings)
        except ValueError as exc:  # a bad ABAD_NOTIFY_URL or ABAD_WEEKLY_AT
            print(exc, file=sys.stderr)
            return 2
        uvicorn.run(app, host=args.host, port=port, log_level="info")
        return 0

    if args.command == "fetch":
        from .dates import parse_service_date
        from .notion import NotionError, fetch_service
        from .pipeline import new_run

        service_date = parse_service_date(args.date, settings.timezone)
        _, run_dir = new_run(settings, service_date)
        try:
            svc = fetch_service(service_date, settings, run_dir)
        except NotionError as exc:
            print(f"NotionError: {exc}", file=sys.stderr)
            return 1
        svc.save(run_dir / "service.json")
        print(run_dir / "service.json")
        for issue in svc.issues:
            print(" -", issue)
        return 0

    from .notify import notify
    from .pipeline import run_pipeline

    overrides = json.loads(args.arrangements.read_text(encoding="utf-8")) if args.arrangements else None
    result = run_pipeline(
        settings,
        args.date,
        service_json=args.service_json,
        overrides=overrides,
        use_ai=False if args.no_ai else None,
        render=False if args.no_render else None,
    )
    print(result.summary)
    print(f"run folder: {result.run_dir}")
    if result.deck_path:
        print(f"deck:       {result.deck_path}")
    print(f"report:     {result.run_dir / 'report.md'}")
    if not args.no_notify:
        notify(settings, result)  # the same summary a server run sends; does nothing without ABAD_NOTIFY_URL
    return 0 if result.status != "failed" else 1


def env_port() -> int | None:
    """The port from ABAD_PORT (8000 if unset), or None if it is not a port number.

    The Docker image's health check reads ABAD_PORT too, so change the port there, not with --port.
    """
    raw = os.environ.get("ABAD_PORT", "").strip() or "8000"
    try:
        port = int(raw)
    except ValueError:
        return None
    return port if 1 <= port <= 65535 else None


if __name__ == "__main__":
    raise SystemExit(main())
