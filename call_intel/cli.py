"""CLI: ingest and process audio from a directory."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI

from call_intel import db
from call_intel.pipeline import ingest_and_process

AUDIO_EXT = {".mp3", ".wav", ".m4a", ".webm", ".ogg"}


def main() -> int:
    load_dotenv()
    import argparse

    parser = argparse.ArgumentParser(description="Call Intelligence CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    ingest_p = sub.add_parser("ingest", help="Process all audio files in a folder")
    ingest_p.add_argument(
        "--dir",
        type=Path,
        required=True,
        help="Directory containing .mp3 / .wav / etc.",
    )
    ingest_p.add_argument(
        "--project-root",
        type=Path,
        default=None,
        help="Repo root (default: parent of call_intel)",
    )
    ingest_p.add_argument(
        "--skip-complete",
        action="store_true",
        help="Skip files that already have status=complete",
    )

    args = parser.parse_args()
    root = args.project_root or Path(__file__).resolve().parent.parent
    d = args.dir.resolve()
    if not d.is_dir():
        print(f"Not a directory: {d}", file=sys.stderr)
        return 1

    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        print("Set OPENAI_API_KEY in the environment or .env", file=sys.stderr)
        return 1

    client = OpenAI(api_key=key)
    conn = db.get_connection()
    db.init_db(conn)

    files = sorted(
        [x for x in d.iterdir() if x.is_file() and x.suffix.lower() in AUDIO_EXT],
        key=lambda x: x.name.lower(),
    )
    if not files:
        print(f"No audio files in {d}", file=sys.stderr)
        return 1

    print(f"Processing {len(files)} file(s)…")
    for i, f in enumerate(files, 1):
        print(f"[{i}/{len(files)}] {f.name} …", flush=True)
        try:
            cid, msg = ingest_and_process(
                conn,
                f,
                client=client,
                project_root=root,
                skip_if_complete=args.skip_complete,
            )
            print(f"  → call id {cid}: {msg}")
        except Exception as e:
            print(f"  → error: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
