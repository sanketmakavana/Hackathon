# Call Intelligence Platform

Python prototype: **upload audio → transcribe (OpenAI) → structured LLM analysis → SQLite → Streamlit dashboards.**

Full product spec: [`APPLICATION_PROMPT.md`](APPLICATION_PROMPT.md)

## Requirements

- Python 3.10+ recommended (3.9+ with compatible typing)
- [OpenAI API key](https://platform.openai.com/api-keys) with access to **Whisper** transcription and chat models (`gpt-4o-mini` is used for analysis)

## Install

```bash
cd /var/www/html/Hackathon
pip install -r requirements.txt
```

Optional virtualenv (if `python3-venv` is installed):

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

## Configuration

```bash
cp .env.example .env
# Edit .env and set OPENAI_API_KEY
```

Or export in the shell: `export OPENAI_API_KEY=sk-...`

**Security:** Never commit `.env`. If a key was pasted into `Document/Hackathon-2026.docx`, rotate it in the OpenAI dashboard.

## Run the dashboard

```bash
streamlit run streamlit_app.py
```

Open the app URL (shown in the terminal). The **top bar** explains auto-refresh (every **30 seconds**) and has a **Refresh data** button. Under **Actions**, upload audio on the same row as **Calls in database**. For batch import from disk, use the **CLI** section below. Then open **Main dashboard** or **Individual call**.

The UI includes **Plotly** charts on the main dashboard (sentiment donut, keyword bars, scores by call) and on each call detail page (talk-time split, agent radar, discovery coverage).

Data is stored under **`data/`** (SQLite DB + copied uploads). This path is gitignored.

## Dashboard flow (quick guide)

- **Actions row:** drag/drop or browse to upload (`MP3`, `WAV`, `M4A`, `WebM`, `OGG`) with a UI limit of **200 MB**.
- **Processing feedback:** upload status appears inline (save → transcribe → analyze).
- **Navigation:** use **Main dashboard** and **Individual call** buttons to switch views.
- **Call library actions:** each row supports **View** and **Delete**.
- **Auto refresh:** the app reloads every **30 seconds** to stay in sync with SQLite.

## Process sample recordings (CLI)

From the repo root, with `OPENAI_API_KEY` set:

```bash
python -m call_intel.cli ingest --dir Document/
```

Options:

- `--skip-complete` — skip rows that already have `status=complete` (faster re-runs)

Whisper accepts files up to **25 MB** per request; larger files will fail until split or compressed.

> Note: The UI allows selecting larger files, but Whisper/API limits can still fail processing for very large uploads.

## Project layout

| Path | Role |
|------|------|
| `call_intel/questionnaire.py` | Canonical Q1–Q15 |
| `call_intel/transcription.py` | OpenAI speech-to-text |
| `call_intel/analysis.py` | Structured JSON analysis |
| `call_intel/db.py` | SQLite persistence |
| `call_intel/pipeline.py` | Ingest + process |
| `call_intel/cli.py` | Command-line ingest |
| `streamlit_app.py` | Main + individual call UI |

Sample media: **`Document/Call-1.mp3`** … **`Call-7.mp3`** (see `Document/`).
