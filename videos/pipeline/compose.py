"""Joins scene clips and narration into one MP4 with ffmpeg, and writes subtitles."""
import subprocess
import tempfile
from pathlib import Path


def _run(args: list[str]) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
        check=True, capture_output=True, text=True,
    )
    return float(out.stdout.strip())


def compose(clips: list[Path], audios: list[Path], out_path: Path) -> float:
    """Each clip gets its own narration; the pairs are joined in order. Returns total seconds."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        parts = []
        for i, (clip, audio) in enumerate(zip(clips, audios, strict=True)):
            part = tmp / f"part{i}.mp4"
            # pad the audio with silence so it lasts as long as the clip
            _run(["-i", str(clip), "-i", str(audio), "-filter_complex", "[1:a]apad[a]", "-map", "0:v", "-map", "[a]",
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "24000", "-shortest", str(part)])
            parts.append(part)
        listing = tmp / "list.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        _run(["-f", "concat", "-safe", "0", "-i", str(listing), "-c", "copy", str(out_path)])
    return duration(out_path)


def _stamp(seconds: float) -> str:
    ms = round(seconds * 1000)
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def to_srt(narrations: list[str], durations: list[float]) -> str:
    lines, t = [], 0.0
    for i, (text, d) in enumerate(zip(narrations, durations, strict=True), start=1):
        lines.append(f"{i}\n{_stamp(t)} --> {_stamp(t + d)}\n{text}\n")
        t += d
    return "\n".join(lines)
