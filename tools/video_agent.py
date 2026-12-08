#!/usr/bin/env python3
"""Weekly Research Discussion video agent: makes the website's overview videos with Claude Code and the explainer-video skill.

Runs on the host (not in Docker), because it needs your Claude Code login, Node, uv and ffmpeg.
Standard library only. Start it next to the running site:

    export LAYERWISE_URL=http://localhost:8000 VIDEO_AGENT_TOKEN=...   # same token as in .env
    python3 tools/video_agent.py

It asks the site for the oldest queued video job, downloads the paper and its card, runs
`claude -p` with the skill in a fresh folder, and uploads the MP4, subtitles and chapters back.
"""
import json
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

URL = os.environ.get("LAYERWISE_URL", "http://localhost:8000").rstrip("/")
TOKEN = os.environ.get("VIDEO_AGENT_TOKEN", "")
WORK = Path(os.environ.get("VIDEO_AGENT_WORKDIR", Path.home() / "layerwise-video-jobs"))
SKILL = os.environ.get("VIDEO_AGENT_SKILL", "explainer-video")
CLAUDE = os.environ.get("CLAUDE_BIN", "claude")
TIMEOUT_MIN = int(os.environ.get("VIDEO_AGENT_TIMEOUT_MIN", "90"))
POLL_S = 30
TOOLS = "Bash,Read,Write,Edit,Glob,Grep,WebFetch,Skill,TodoWrite"

PROMPT = """Use the {skill} skill to make a narrated overview explainer video of the research paper in this folder.

- Paper: "{title}" (arXiv {arxiv_id}). The PDF is paper.pdf. card.json holds a checked summary: the problem,
  the method's components with their tensor shapes, the results tables and what each metric means.
- Audience: ML students deciding whether the paper is worth reading. Length: about 2 minutes. Narration in English.
- Cover, in order: the problem, the key idea, how the architecture works (show it as an animated diagram;
  reuse the paper's own figures where they help), and the main result as a chart, with the paper's method highlighted.
- Keep on-screen text to labels and a few words; the narration explains. Use only facts from paper.pdf and card.json.
- This runs unattended: do not ask questions. Wherever the skill would ask, take its recommended default.

When the video is done, put these files in the folder out/ here:
- out/video.mp4 (1280x720 or 1920x1080, H.264 with AAC audio)
- out/video.srt (English subtitles)
- out/chapters.json: a JSON list like [{{"title": "The problem", "start_s": 0}}, ...] with one entry per section.
"""


def _request(path: str, data: bytes | None = None, headers: dict | None = None, timeout: int = 60):
    req = urllib.request.Request(URL + path, data=data, method="POST", headers={"Authorization": f"Bearer {TOKEN}", **(headers or {})})
    return urllib.request.urlopen(req, timeout=timeout)


def _post_form(path: str, fields: dict) -> None:
    body = urllib.parse.urlencode(fields).encode()
    _request(path, body, {"Content-Type": "application/x-www-form-urlencoded"}).read()


def _post_files(path: str, fields: dict, files: dict) -> dict:
    boundary = uuid.uuid4().hex
    parts = []
    for name, value in fields.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
    for name, path_ in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{Path(path_).name}"\r\n'
                     f"Content-Type: application/octet-stream\r\n\r\n".encode() + Path(path_).read_bytes() + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    with _request(path, b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={boundary}"}, timeout=600) as r:
        return json.loads(r.read() or b"{}")


def _heartbeat(job: int, stop: threading.Event) -> None:
    while not stop.wait(180):
        try:
            _post_form(f"/videos/agent/jobs/{job}/progress/", {})
        except Exception as exc:  # noqa: BLE001 - the site may be restarting; keep working
            print(f"  heartbeat failed: {exc}", flush=True)


def _find(folder: Path, pattern: str) -> Path | None:
    hits = sorted(folder.rglob(pattern), key=lambda p: p.stat().st_mtime, reverse=True)
    hits = [h for h in hits if "node_modules" not in h.parts]
    return hits[0] if hits else None


def run(job: dict) -> None:
    jid = job["job"]
    folder = WORK / f"{job['arxiv_id']}-{jid}"
    shutil.rmtree(folder, ignore_errors=True)
    (folder / "out").mkdir(parents=True)
    print(f"job {jid}: {job['title']} -> {folder}", flush=True)
    with urllib.request.urlopen(job["pdf_url"], timeout=120) as r:
        (folder / "paper.pdf").write_bytes(r.read())
    (folder / "card.json").write_text(json.dumps({"title": job["title"], "authors": job["authors"],
                                                  "abstract": job["abstract"], **job["card"]}, indent=2, ensure_ascii=False))
    prompt = PROMPT.format(skill=SKILL, title=job["title"], arxiv_id=job["arxiv_id"])
    stop = threading.Event()
    threading.Thread(target=_heartbeat, args=(jid, stop), daemon=True).start()
    try:
        with open(folder / "claude.log", "w") as log:
            proc = subprocess.run([CLAUDE, "-p", prompt, "--allowedTools", TOOLS], cwd=folder, stdout=log, check=False,
                                  stderr=subprocess.STDOUT, timeout=TIMEOUT_MIN * 60)
        _post_form(f"/videos/agent/jobs/{jid}/progress/", {"state": "voicing"})
        mp4 = folder / "out" / "video.mp4"
        mp4 = mp4 if mp4.exists() else _find(folder, "*.mp4")
        if not mp4:
            tail = (folder / "claude.log").read_text(errors="replace")[-400:]
            raise RuntimeError(f"Claude Code finished (exit {proc.returncode}) without an MP4. Last output: {tail}")
        _post_form(f"/videos/agent/jobs/{jid}/progress/", {"state": "rendering"})
        srt = folder / "out" / "video.srt"
        srt = srt if srt.exists() else _find(folder, "*.srt")
        chapters = folder / "out" / "chapters.json"
        files = {"mp4": mp4, **({"srt": srt} if srt else {})}
        answer = _post_files(f"/videos/agent/jobs/{jid}/result/",
                             {"chapters": chapters.read_text() if chapters.exists() else "[]"}, files)
        print(f"job {jid}: ready, {answer.get('duration_s', 0):.0f} s", flush=True)
    except Exception as exc:  # noqa: BLE001 - any failure is reported to the site, then the next job runs
        print(f"job {jid}: failed: {exc}", flush=True)
        try:
            _post_form(f"/videos/agent/jobs/{jid}/fail/", {"error": str(exc)[:1500]})
        except Exception as exc2:  # noqa: BLE001
            print(f"  could not report the failure: {exc2}", flush=True)
    finally:
        stop.set()


def main() -> None:
    if not TOKEN:
        sys.exit("Set VIDEO_AGENT_TOKEN to the same value as in the site's .env")
    if not shutil.which(CLAUDE):
        sys.exit("Claude Code (`claude`) is not on PATH")
    skill_dir = Path.home() / ".claude" / "skills" / SKILL
    if not skill_dir.exists():
        print(f"warning: {skill_dir} not found; install the skill first (see README, 'Overview videos')", flush=True)
    WORK.mkdir(parents=True, exist_ok=True)
    print(f"video agent: asking {URL} for work every {POLL_S} s", flush=True)
    while True:
        try:
            with _request("/videos/agent/claim/", b"") as r:
                if r.status == 204:
                    time.sleep(POLL_S)
                    continue
                job = json.loads(r.read())
        except urllib.error.HTTPError as exc:
            sys.exit(f"The site refused the agent ({exc.code}). Check VIDEO_BACKEND=skill and VIDEO_AGENT_TOKEN in .env.")
        except urllib.error.URLError as exc:
            print(f"site not reachable ({exc.reason}); retrying", flush=True)
            time.sleep(POLL_S)
            continue
        run(job)


if __name__ == "__main__":
    main()
