"""Narration audio. Kokoro-82M runs locally on CPU; 'silent' is for tests and machines without it."""
import wave
from pathlib import Path

from django.conf import settings

SAMPLE_RATE = 24000
_pipeline = None


def _silent(text: str, out_path: Path) -> float:
    seconds = max(1.5, len(text.split()) / 2.6)
    with wave.open(str(out_path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SAMPLE_RATE)
        w.writeframes(b"\x00\x00" * int(seconds * SAMPLE_RATE))
    return seconds


def _kokoro(text: str, out_path: Path) -> float:
    global _pipeline
    import numpy as np
    import soundfile as sf
    from kokoro import KPipeline

    if _pipeline is None:
        _pipeline = KPipeline(lang_code="a")
    chunks = [audio for _, _, audio in _pipeline(text, voice=settings.KOKORO_VOICE)]
    audio = np.concatenate([np.asarray(c) for c in chunks]) if chunks else np.zeros(SAMPLE_RATE)
    sf.write(str(out_path), audio, SAMPLE_RATE)
    return len(audio) / SAMPLE_RATE


def synthesize(text: str, out_path: Path) -> float:
    """Write a WAV for text and return its length in seconds."""
    out_path = Path(out_path)
    if settings.VOICE_BACKEND == "silent":
        return _silent(text, out_path)
    return _kokoro(text, out_path)
