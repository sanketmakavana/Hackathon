"""Audio duration without external binaries (MP3/WAV)."""

from __future__ import annotations

from pathlib import Path


def duration_seconds(path: Path) -> float | None:
    p = path.resolve()
    try:
        from mutagen import File as MutagenFile

        audio = MutagenFile(p)
        if audio is not None and getattr(audio.info, "length", None):
            return float(audio.info.length)
    except Exception:
        pass
    if p.suffix.lower() == ".wav":
        try:
            import wave

            with wave.open(str(p), "rb") as w:
                frames = w.getnframes()
                rate = w.getframerate()
                if rate:
                    return frames / float(rate)
        except Exception:
            pass
    return None
