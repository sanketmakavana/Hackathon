"""End-to-end: hash file, store, transcribe, analyze."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from openai import OpenAI

from call_intel import db
from call_intel.analysis import analysis_to_json, analyze_transcript
from call_intel.audio_meta import duration_seconds
from call_intel.transcription import segments_to_json, transcribe_file

UPLOADS_DIRNAME = "uploads"


def file_hash(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def safe_stem(name: str) -> str:
    base = Path(name).name
    return re.sub(r"[^a-zA-Z0-9._-]+", "_", base)[:120] or "audio"


def ensure_dirs(root: Path) -> Path:
    uploads = root / "data" / UPLOADS_DIRNAME
    uploads.mkdir(parents=True, exist_ok=True)
    return uploads


def ingest_and_process(
    conn,
    source_path: Path,
    *,
    client: OpenAI,
    project_root: Path | None = None,
    skip_if_complete: bool = False,
) -> tuple[int, str]:
    """
    Copy source to data/uploads, upsert DB row, transcribe + analyze.
    Returns (call_id, status_message).
    """
    root = project_root or Path(__file__).resolve().parent.parent
    src = source_path.resolve()
    if not src.is_file():
        raise FileNotFoundError(src)

    ext = src.suffix.lower()
    if ext not in {".mp3", ".wav", ".m4a", ".webm", ".ogg"}:
        raise ValueError(f"Unsupported audio format: {ext}")

    fh = file_hash(src)
    uploads = ensure_dirs(root)
    dest = uploads / f"{fh[:16]}_{safe_stem(src.name)}"
    if not dest.exists() or file_hash(dest) != fh:
        dest.write_bytes(src.read_bytes())

    dur = duration_seconds(dest)

    try:
        rel_stored = str(dest.relative_to(root))
    except ValueError:
        rel_stored = str(dest)

    call_id = db.upsert_call_by_hash(
        conn,
        file_hash=fh,
        original_name=src.name,
        stored_path=rel_stored,
        duration_seconds=dur,
    )

    row = db.get_call(conn, call_id)
    if row is None:
        raise RuntimeError("Call row missing after upsert")

    stored = root / row.stored_path
    if not stored.is_file():
        stored = dest

    if skip_if_complete and row.status == "complete" and row.analysis_json:
        return call_id, "skipped (already complete)"

    db.update_call_fields(conn, call_id, status="transcribing", error_message=None)

    try:
        text, segments = transcribe_file(client, stored)
        if not text:
            raise ValueError("Transcription returned empty text")

        db.update_call_fields(
            conn,
            call_id,
            transcript=text,
            segments_json=segments_to_json(segments),
            status="analyzing",
        )

        analysis = analyze_transcript(client, text)
        db.update_call_fields(
            conn,
            call_id,
            analysis_json=analysis_to_json(analysis),
            status="complete",
            error_message=None,
        )
        return call_id, "complete"
    except Exception as e:
        msg = str(e)[:2000]
        db.update_call_fields(conn, call_id, status="error", error_message=msg)
        raise
