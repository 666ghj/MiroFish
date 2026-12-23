"""CLI for tools without MCP support:  mirofish run|start|status|report|ask|list"""
from __future__ import annotations

import argparse
import json
import sys
import time

from . import core


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="mirofish", description="MiroFish swarm prediction")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("start", "run"):
        p = sub.add_parser(name, help="start a prediction" + (" and wait for the report" if name == "run" else ""))
        p.add_argument("requirement")
        p.add_argument("--text", help="seed text (or '-' to read stdin)")
        p.add_argument("--file", action="append", default=[], help="seed PDF/MD/TXT (repeatable)")
        p.add_argument("--rounds", type=int, default=10)
    for name in ("status", "report"):
        sub.add_parser(name).add_argument("job_id")
    a = sub.add_parser("ask")
    a.add_argument("job_id")
    a.add_argument("message")
    sub.add_parser("list")
    d = sub.add_parser("_drive")
    d.add_argument("job_id")
    ns = ap.parse_args(argv)

    try:
        if ns.cmd == "_drive":
            core.drive(ns.job_id)
        elif ns.cmd in ("start", "run"):
            text = sys.stdin.read() if ns.text == "-" else ns.text
            job = core.start_job(ns.requirement, text, ns.file, ns.rounds)
            if ns.cmd == "start":
                print(json.dumps(job, indent=2))
            else:
                print(f"job {job['id']} started", file=sys.stderr)
                while True:
                    s = core.status(job["id"])
                    print(f"[{s['stage']}] {s['message']}", file=sys.stderr)
                    if s["status"] != "running":
                        break
                    time.sleep(10)
                if s["status"] != "completed":
                    print(f"failed: {s['error']}", file=sys.stderr)
                    return 1
                print(core.report(job["id"]))
        elif ns.cmd == "status":
            print(json.dumps(core.status(ns.job_id), indent=2))
        elif ns.cmd == "report":
            print(core.report(ns.job_id))
        elif ns.cmd == "ask":
            print(json.dumps(core.chat(ns.job_id, ns.message), indent=2, ensure_ascii=False))
        elif ns.cmd == "list":
            print(json.dumps(core.list_jobs(), indent=2))
    except core.MiroFishError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
