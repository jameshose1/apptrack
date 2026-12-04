"""CLI for the assessment planner.

  python3 -m oa_planner --in request.json            # plan JSON to stdout
  cat request.json | python3 -m oa_planner           # same, from stdin
  python3 -m oa_planner --in request.json --ics plan.ics
  python3 -m oa_planner run --in request.json --out DIR   # plan.json, plan.txt, plan.ics

A Starwish job file ({"params": {...}}) is unwrapped automatically. If the
request has no "now", the CLI fills it from the clock (or --now) and the plan
echoes it back. Exit 0 = plan written, 2 = invalid input (errors on stderr, and
in DIR/errors.json with --out).
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .core import ValidationError, plan
from .export import to_ics, to_text


def _load(path: str | None) -> dict:
    raw = sys.stdin.read() if path in (None, "-") else open(path, encoding="utf-8").read()
    req = json.loads(raw)
    if isinstance(req, dict) and isinstance(req.get("params"), dict) and "assessments" not in req:
        req = req["params"]
    return req


def _write(path: str, text: str, newline: str | None = None) -> None:
    with open(path, "w", encoding="utf-8", newline=newline or "") as f:
        f.write(text)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["run"]:
        argv = argv[1:]
    ap = argparse.ArgumentParser(prog="python3 -m oa_planner",
                                 description="Plan study blocks around sleep, classes and exams.")
    ap.add_argument("--in", dest="inp", help="request JSON file ('-' or omitted = stdin)")
    ap.add_argument("--out", help="directory to write plan.json, plan.txt and plan.ics into")
    ap.add_argument("--ics", help="also write the calendar file to this path")
    ap.add_argument("--text", action="store_true", help="print the plain-text plan instead of JSON")
    ap.add_argument("--now", help="override/fill the request's 'now' (ISO datetime)")
    a = ap.parse_args(argv)

    try:
        req = _load(a.inp)
    except (OSError, json.JSONDecodeError) as e:
        errors = [f"could not read request: {e}"]
        req = None
    else:
        errors = []
        if isinstance(req, dict) and (a.now or "now" not in req):
            if a.now:
                req["now"] = a.now
            else:
                try:
                    tz = ZoneInfo(str(req.get("timezone")))
                except (ZoneInfoNotFoundError, ValueError):
                    tz = None
                if tz:
                    req["now"] = datetime.now(tz).replace(microsecond=0).isoformat()

    result = None
    if not errors:
        try:
            result = plan(req)
        except ValidationError as e:
            errors = e.errors

    if errors:
        for e in errors:
            print(f"error: {e}", file=sys.stderr)
        if a.out:
            os.makedirs(a.out, exist_ok=True)
            _write(os.path.join(a.out, "errors.json"), json.dumps({"errors": errors}, indent=2) + "\n")
        return 2

    js = json.dumps(result, indent=2, sort_keys=False) + "\n"
    ics = to_ics(result)
    if a.out:
        os.makedirs(a.out, exist_ok=True)
        _write(os.path.join(a.out, "plan.json"), js)
        _write(os.path.join(a.out, "plan.txt"), to_text(result))
        _write(os.path.join(a.out, "plan.ics"), ics)
    if a.ics:
        _write(a.ics, ics)
    sys.stdout.write(to_text(result) if a.text else js)
    n_flag = len(result["flags"])
    print(f"{len(result['assessments'])} items, {n_flag} flagged", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
