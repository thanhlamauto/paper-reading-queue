#!/usr/bin/env python3
"""Upload one experiment run to Weekly Research Discussion, after showing what will be sent.

Standard library only. Your Claude (the experiment-report skill) calls it; you can also run it yourself.

    export WRD_URL=https://weekly-research-discussion.fly.dev   # the site
    export WRD_KEY=...                                          # from the Connect your Claude page

    python3 wrd_push.py teams                          # your teams and their open ideas
    python3 wrd_push.py curves runs/exp7/metrics.csv   # turn a CSV or JSONL log into curves JSON
    python3 wrd_push.py preview report.json [files...] # show exactly what would be uploaded
    python3 wrd_push.py push --team SLUG report.json [files...]
    python3 wrd_push.py update --team SLUG update.json   # save a DRAFT weekly update; you publish it on the site

push asks "Upload? [y/N]" when run in a terminal. When it is not (for example from Claude Code), it
refuses unless --confirmed is given, and the skill passes --confirmed only after you said yes to the
preview. It never reads anything except the report and the files you name, and never starts a run.

report.json fields: run_key, name (required); summary, run_status (running/finished/failed/unknown),
idea (id from `teams`), config {...}, metrics {"val/acc": 0.91}, curves {"train/loss": [[step, value], ...]},
source, started_at, finished_at (ISO 8601).
"""

import argparse
import csv
import json
import math
import mimetypes
import os
import sys
import urllib.error
import urllib.request
import uuid

ALLOWED = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".pdf", ".txt", ".log", ".csv", ".json", ".yaml", ".yml"}
MAX_FILE = 10 * 1024 * 1024
MAX_FILES = 20
MAX_POINTS = 500


def die(msg: str, code: int = 1):
    print(f"wrd_push: {msg}", file=sys.stderr)
    sys.exit(code)


def site() -> tuple[str, str]:
    url = os.environ.get("WRD_URL", "").rstrip("/")
    key = os.environ.get("WRD_KEY", "")
    if not url or not key:
        die("set WRD_URL and WRD_KEY (make a key on the site's Connect your Claude page)")
    return url, key


def call(method: str, path: str, body: bytes | None = None, ctype: str | None = None) -> dict:
    url, key = site()
    req = urllib.request.Request(url + path, data=body, method=method)
    req.add_header("Authorization", f"Bearer {key}")
    req.add_header("Accept", "application/json")
    if ctype:
        req.add_header("Content-Type", ctype)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            reason = json.loads(e.read()).get("error", "")
        except (ValueError, AttributeError):
            reason = ""
        die(f"{method} {path} failed: HTTP {e.code} {reason}".strip())
    except urllib.error.URLError as e:
        die(f"cannot reach {url}: {e.reason}")


def multipart(files: list[str]) -> tuple[bytes, str]:
    boundary = uuid.uuid4().hex
    parts = []
    for p in files:
        name = os.path.basename(p)
        ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
        with open(p, "rb") as fh:
            data = fh.read()
        parts.append(
            f'--{boundary}\r\nContent-Disposition: form-data; name="files"; filename="{name}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n".encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


# ---------- reading logs into curves ----------

def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _thin(pts: list) -> list:
    if len(pts) <= MAX_POINTS:
        return pts
    step = (len(pts) - 1) / (MAX_POINTS - 1)
    return [pts[round(i * step)] for i in range(MAX_POINTS)]


def curves_from(path: str, step_key: str | None) -> dict:
    """CSV with a header, or JSONL with one object per line. Every numeric column becomes a curve."""
    rows = []
    if path.endswith((".jsonl", ".ndjson")):
        with open(path) as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if isinstance(obj, dict):
                        rows.append(obj)
    else:
        with open(path, newline="") as fh:
            rows = list(csv.DictReader(fh))
    if not rows:
        die(f"{path}: no rows")
    keys = list(rows[0].keys())
    step_key = step_key or next((k for k in ("step", "global_step", "_step", "iteration", "iter", "epoch") if k in keys), None)
    out: dict[str, list] = {}
    for i, row in enumerate(rows):
        step = _num(row.get(step_key)) if step_key else float(i)
        if step is None:
            continue
        for k, v in row.items():
            if k == step_key or k.startswith("_"):
                continue
            val = _num(v)
            if val is not None:
                out.setdefault(k, []).append([step, val])
    return {k: _thin(sorted(v)) for k, v in out.items() if len(v) >= 2}


# ---------- preview ----------

def load_report(path: str) -> dict:
    try:
        with open(path) as fh:
            rep = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        die(f"cannot read {path}: {e}")
    if not isinstance(rep, dict) or not rep.get("run_key") or not rep.get("name"):
        die("the report needs at least run_key and name")
    for k, pts in (rep.get("curves") or {}).items():
        rep["curves"][k] = _thin(pts)
    return rep


def check_files(files: list[str]) -> list[str]:
    if len(files) > MAX_FILES:
        die(f"at most {MAX_FILES} files")
    for p in files:
        ext = os.path.splitext(p)[1].lower()
        if not os.path.isfile(p):
            die(f"{p}: not a file")
        if ext not in ALLOWED:
            die(f"{p}: only {', '.join(sorted(ALLOWED))} files can be uploaded")
        if os.path.getsize(p) > MAX_FILE:
            die(f"{p}: over 10 MB")
    return files


def show(rep: dict, files: list[str], team: str | None):
    url = os.environ.get("WRD_URL", "(WRD_URL not set)")
    print("This will be uploaded" + (f" to team {team}" if team else "") + f" on {url}:\n")
    print(f"  Run       {rep['name']}  (id {rep['run_key']})")
    print(f"  Status    {rep.get('run_status', 'unknown')}")
    if rep.get("idea"):
        print(f"  Idea      #{rep['idea']}")
    if rep.get("source"):
        print(f"  Read from {rep['source']}")
    if rep.get("summary"):
        print("\n  Summary\n    " + rep["summary"].strip().replace("\n", "\n    "))
    if rep.get("metrics"):
        print("\n  Results")
        for k, v in rep["metrics"].items():
            print(f"    {k:<32} {v}")
    if rep.get("curves"):
        print("\n  Curves")
        for k, pts in rep["curves"].items():
            print(f"    {k:<32} {len(pts)} points, last {pts[-1][1] if pts else ''}")
    if rep.get("config"):
        print(f"\n  Config    {len(json.dumps(rep['config']))} characters, keys: {', '.join(list(rep['config'])[:12])}")
    if files:
        print("\n  Files")
        for p in files:
            print(f"    {os.path.basename(p):<32} {os.path.getsize(p) / 1024:.0f} KB")
    print()


UPDATE_SECTIONS = [("done", "What I did"), ("results", "Results"), ("next", "Next"), ("blockers", "Need help with")]


def cmd_update(a):
    try:
        with open(a.update) as fh:
            upd = json.load(fh)
    except (OSError, json.JSONDecodeError) as e:
        die(f"cannot read {a.update}: {e}")
    if not isinstance(upd, dict) or not any(str(upd.get(k, "")).strip() for k, _ in UPDATE_SECTIONS):
        die("the update needs at least one of done, results, next, blockers")
    url = os.environ.get("WRD_URL", "(WRD_URL not set)")
    print(f"This will be saved as your DRAFT weekly update for team {a.team} on {url}"
          + (f", week {upd['week']}" if upd.get("week") else ", this week") + ":\n")
    for k, label in UPDATE_SECTIONS:
        if str(upd.get(k, "")).strip():
            print(f"  {label}\n    " + str(upd[k]).strip().replace("\n", "\n    ") + "\n")
    if sys.stdin.isatty() and not a.confirmed:
        if input("Save draft? [y/N] ").strip().lower() not in ("y", "yes"):
            die("nothing sent", 0)
    elif not a.confirmed:
        die("not a terminal: show this preview to the member and pass --confirmed only after they agree")
    res = call("POST", f"/api/v1/teams/{a.team}/updates", json.dumps(upd).encode(), "application/json")
    print(f"Draft saved. Check and publish it here: {res['url']}")


# ---------- commands ----------

def cmd_teams(_):
    me = call("GET", "/api/v1/me")
    print(f"Signed in as {me['user']}")
    for t in me["teams"]:
        print(f"\nteam {t['slug']}  ({t['name']})")
        for i in t["ideas"]:
            print(f"  idea {i['id']:>5}  [{i['status']}] {i['title']}")


def cmd_curves(a):
    print(json.dumps(curves_from(a.log, a.step), indent=1))


def cmd_preview(a):
    show(load_report(a.report), check_files(a.files), a.team)


def cmd_push(a):
    rep = load_report(a.report)
    files = check_files(a.files)
    show(rep, files, a.team)
    if sys.stdin.isatty() and not a.confirmed:
        if input("Upload? [y/N] ").strip().lower() not in ("y", "yes"):
            die("nothing uploaded", 0)
    elif not a.confirmed:
        die("not a terminal: show this preview to the member and pass --confirmed only after they agree")
    res = call("POST", f"/api/v1/teams/{a.team}/experiments", json.dumps(rep).encode(), "application/json")
    if files:
        body, ctype = multipart(files)
        call("POST", f"/api/v1/experiments/{res['id']}/files", body, ctype)
    print(("Created" if res.get("created") else "Updated") + f": {res['url']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("teams").set_defaults(fn=cmd_teams)
    c = sub.add_parser("curves")
    c.add_argument("log")
    c.add_argument("--step", help="column that holds the step (default: step, global_step, epoch, ...)")
    c.set_defaults(fn=cmd_curves)
    for name, fn in (("preview", cmd_preview), ("push", cmd_push)):
        p = sub.add_parser(name)
        p.add_argument("--team", required=name == "push")
        p.add_argument("report")
        p.add_argument("files", nargs="*")
        if name == "push":
            p.add_argument("--confirmed", action="store_true", help="the member already approved the preview")
        p.set_defaults(fn=fn)
    u = sub.add_parser("update")
    u.add_argument("--team", required=True)
    u.add_argument("update")
    u.add_argument("--confirmed", action="store_true", help="the member already approved the preview")
    u.set_defaults(fn=cmd_update)
    a = ap.parse_args()
    a.fn(a)


if __name__ == "__main__":
    main()
