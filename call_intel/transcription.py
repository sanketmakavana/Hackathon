"""OpenAI speech-to-text with optional segment timestamps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from openai import OpenAI


def transcribe_file(
    client: OpenAI,
    audio_path: Path,
    *,
    model: str = "whisper-1",
) -> tuple[str, list[dict[str, Any]] | None]:
    """
    Returns (full_text, segments or None).
    Uses verbose_json + segment timestamps when supported.
    """
    path = audio_path.resolve()

    def _create(verbose: bool, segments: bool):
        with open(path, "rb") as f:
            kwargs: dict[str, Any] = {"file": f, "model": model}
            if verbose:
                kwargs["response_format"] = "verbose_json"
            if segments:
                kwargs["timestamp_granularities"] = ["segment"]
            return client.audio.transcriptions.create(**kwargs)

    tr = None
    try:
        tr = _create(True, True)
    except Exception:
        try:
            tr = _create(True, False)
        except Exception:
            with open(path, "rb") as f:
                tr = client.audio.transcriptions.create(file=f, model=model)

    text = (getattr(tr, "text", None) or "").strip()
    segments: list[dict[str, Any]] | None = None
    raw = getattr(tr, "model_dump", None)
    if callable(raw):
        d = tr.model_dump()
    else:
        d = tr if isinstance(tr, dict) else {}

    segs = d.get("segments")
    if isinstance(segs, list):
        segments = []
        for s in segs:
            if isinstance(s, dict):
                segments.append(
                    {
                        "start": s.get("start"),
                        "end": s.get("end"),
                        "text": (s.get("text") or "").strip(),
                    }
                )
    if not text and segments:
        text = " ".join(s["text"] for s in segments if s.get("text"))

    return text, segments


def segments_to_json(segments: list[dict[str, Any]] | None) -> str | None:
    if not segments:
        return None
    return json.dumps(segments, ensure_ascii=False)
