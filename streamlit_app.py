"""
Call Intelligence Platform — Streamlit dashboard.
Run: streamlit run streamlit_app.py
"""

from __future__ import annotations

import html
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any

import plotly.graph_objects as go
import streamlit as st
from dotenv import load_dotenv
from streamlit_autorefresh import st_autorefresh
from openai import OpenAI

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from call_intel import db  # noqa: E402
from call_intel.aggregate import aggregate_dashboard  # noqa: E402
from call_intel.db import parse_analysis  # noqa: E402
from call_intel.pipeline import ingest_and_process  # noqa: E402
from call_intel.questionnaire import QUESTION_BY_ID  # noqa: E402

DOCUMENT_DIR = ROOT / "Document"

# Theme
C_BG = "#0f172a"
C_CARD = "#1e293b"
C_MUTED = "#94a3b8"
C_ACCENT = "#38bdf8"
C_POS = "#34d399"
C_NEU = "#94a3b8"
C_NEG = "#f87171"
C_BORDER = "#334155"
# Plotly accepts rgba for colors; never use the string "transparent" for gridcolor.
C_GRID = "rgba(148,163,184,0.2)"

# responsive=False avoids Plotly resize loops that fight Streamlit after first paint (stretch/hide).
PLOTLY_CONFIG: dict[str, Any] = {"displayModeBar": False, "responsive": False}


def sentiment_badge_html(label: str) -> str:
    raw = str(label or "—")
    s = html.escape(raw)
    sl = raw.lower()
    if sl == "positive":
        bg, fg = "#064e3b", "#6ee7b7"
    elif sl == "negative":
        bg, fg = "#7f1d1d", "#fca5a5"
    elif sl == "neutral":
        bg, fg = "#334155", "#e2e8f0"
    elif sl == "error":
        bg, fg = "#78350f", "#fcd34d"
    elif sl in ("complete", "pending", "transcribing", "analyzing"):
        bg, fg = "#1e3a5f", "#93c5fd"
    else:
        bg, fg = "#334155", "#e2e8f0"
    return (
        f'<span style="display:inline-block;padding:0.35rem 0.7rem;border-radius:0.5rem;'
        f'background:{bg};color:{fg};font-size:0.9rem;font-weight:600">{s}</span>'
    )


def score_cell_html(score: Any, row_status: str) -> str:
    if isinstance(score, (int, float)):
        return (
            f'<span style="color:#f8fafc;font-weight:700;font-size:1.05rem">{score}</span>'
            f'<span style="color:#94a3b8"> / 10</span>'
        )
    t = html.escape(str(score))
    if str(row_status).lower() == "error" or str(score).lower() == "error":
        return f'<span style="color:#f87171;font-weight:600">{t}</span>'
    return f'<span style="color:#e2e8f0">{t}</span>'


def call_status_pill_html(status: str) -> str:
    """Highlight pipeline status in Quick facts (complete / error / in-flight)."""
    raw = html.escape(str(status or "—"))
    sl = str(status or "").lower()
    if sl == "complete":
        bg, fg, ring = "#065f46", "#d1fae5", "#34d399"
    elif sl == "error":
        bg, fg, ring = "#7f1d1d", "#fecaca", "#f87171"
    elif sl in ("pending", "transcribing", "analyzing"):
        bg, fg, ring = "#1e3a5f", "#bfdbfe", "#38bdf8"
    else:
        bg, fg, ring = "#334155", "#f1f5f9", "#64748b"
    return (
        f'<span style="display:inline-block;padding:0.4rem 0.75rem;border-radius:10px;'
        f"background:{bg};color:{fg};font-weight:700;font-size:0.92rem;"
        f"border:1px solid {ring};box-shadow:0 0 0 1px rgba(0,0,0,0.15);"
        f'">{raw}</span>'
    )


def format_ts_seconds(seconds: Any) -> str:
    """Human-readable time from seconds (Whisper segment start)."""
    try:
        s = float(seconds)
    except (TypeError, ValueError):
        return "—"
    s = max(0.0, s)
    h = int(s // 3600)
    s -= h * 3600
    m = int(s // 60)
    s -= m * 60
    if h > 0:
        return f"{h}:{m:02d}:{s:05.2f}"
    return f"{m}:{s:05.2f}"


def transcript_segments_html(segments: list[dict[str, Any]]) -> str:
    """Chat-style bubbles with readable timestamps; sides alternate (no diarization in pipeline)."""
    rows: list[str] = []
    for i, seg in enumerate(segments):
        if not isinstance(seg, dict):
            continue
        raw = (seg.get("text") or "").strip()
        if not raw:
            continue
        text = html.escape(raw)
        t = format_ts_seconds(seg.get("start"))
        is_rep = i % 2 == 0
        label = "Sales rep" if is_rep else "Customer"
        bg = "#172554" if is_rep else "#1e293b"
        border = C_ACCENT if is_rep else C_BORDER
        justify = "flex-start" if is_rep else "flex-end"
        rows.append(
            f'<div style="display:flex;justify-content:{justify};margin-bottom:0.75rem;">'
            f'<div style="max-width:min(92%,560px);border:1px solid {border};border-radius:12px;'
            f"padding:0.65rem 0.9rem;background:{bg};box-shadow:0 1px 2px rgba(0,0,0,0.2);"
            f'">'
            f'<div style="display:flex;justify-content:space-between;gap:0.75rem;align-items:baseline;'
            f'margin-bottom:0.35rem;flex-wrap:wrap;">'
            f'<span style="font-weight:700;color:#fff;font-size:0.8rem;">{label}</span>'
            f'<span style="font-variant-numeric:tabular-nums;color:#fff;font-size:0.78rem;">{t}</span>'
            f"</div>"
            f'<div style="color:#fff;font-size:1rem;line-height:1.55;">{text}</div>'
            f"</div></div>"
        )
    return "\n".join(rows)


def inject_styles() -> None:
    st.markdown(
        f"""
        <style>
        /* Sidebar is hidden; pipeline controls are in the main “Actions” block. */
        .stApp {{
            background: linear-gradient(160deg, {C_BG} 0%, #1e1b4b 45%, {C_BG} 100%);
        }}
        /* Top layout only — sidebar hidden; controls live in main “Actions” row */
        [data-testid="stSidebar"] {{
            display: none !important;
        }}
        [data-testid="collapsedControl"] {{
            display: none !important;
        }}
        [data-testid="stHeader"] {{
            padding-left: 1rem !important;
            background: rgba(15,23,42,0.85);
            backdrop-filter: blur(8px);
        }}
        /* Remove “Deploy” (Community Cloud CTA); keep ⋯ menu */
        [data-testid="stAppDeployButton"],
        .stAppDeployButton {{
            display: none !important;
        }}
        /* ⋯ main menu: white icon on dark header */
        [data-testid="stMainMenu"] button,
        [data-testid="stMainMenu"] [data-testid^="stBaseButton"],
        [data-testid="stMainMenu"] svg,
        [data-testid="stMainMenu"] span {{
            color: #ffffff !important;
        }}
        [data-testid="stMainMenu"] svg {{
            fill: currentColor !important;
        }}
        /* Main text: readable on dark (Streamlit defaults can look tiny/faint) */
        .main .block-container {{
            padding-top: 1rem;
            padding-bottom: 2rem;
            padding-left: 1rem;
            padding-right: 1rem;
        }}
        .main [data-testid="stMarkdownContainer"] p,
        .main [data-testid="stMarkdownContainer"] li {{
            font-size: 1.05rem !important;
            line-height: 1.65 !important;
            color: #ffffff !important;
        }}
        .main [data-testid="stMarkdownContainer"] h1 {{
            font-size: 1.6rem !important;
        }}
        .main [data-testid="stMarkdownContainer"] h2,
        .main [data-testid="stMarkdownContainer"] h3,
        .main [data-testid="stMarkdownContainer"] h4,
        .main [data-testid="stMarkdownContainer"] h5 {{
            font-size: 1.15rem !important;
            color: #ffffff !important;
        }}
        div[data-testid="stCaption"],
        div[data-testid="stCaption"] p {{
            font-size: 1rem !important;
            color: #f8fafc !important;
        }}
        /* Inline code in markdown stays readable on dark */
        .main [data-testid="stMarkdownContainer"] code {{
            background: rgba(51,65,85,0.9) !important;
            color: #f8fafc !important;
            padding: 0.15rem 0.45rem;
            border-radius: 6px;
            font-size: 0.95em !important;
        }}
        .main [data-baseweb="select"] > div,
        .main [data-testid="stSelectbox"] label {{
            font-size: 1rem !important;
        }}
        .main [data-testid="stMetricValue"] {{
            font-size: 1.5rem !important;
        }}
        /* File uploader: white on dark. Streamlit main area is not always under .main — use #root .stApp. */
        #root .stApp [data-testid="stFileUploader"] p,
        #root .stApp [data-testid="stFileUploader"] span,
        #root .stApp [data-testid="stFileUploader"] small,
        #root .stApp [data-testid="stFileUploader"] label,
        #root .stApp [data-testid="stFileUploader"] li,
        .main [data-testid="stFileUploader"] p,
        .main [data-testid="stFileUploader"] span,
        .main [data-testid="stFileUploader"] small,
        .main [data-testid="stFileUploader"] label,
        .main [data-testid="stFileUploader"] li {{
            color: #ffffff !important;
        }}
        /* Uploaded row: filename div + size <small> + icons (currentColor) */
        #root .stApp [data-testid="stFileUploaderFile"],
        #root .stApp [data-testid="stFileUploaderFile"] *,
        #root .stApp [data-testid="stFileUploaderFileName"],
        #root .stApp .stFileUploaderFileName,
        #root .stApp .stFileUploaderFileData,
        #root .stApp .stFileUploaderFileData *,
        #root .stApp ul:has([data-testid="stFileUploaderFile"]) li,
        #root .stApp ul:has([data-testid="stFileUploaderFile"]) small,
        .main [data-testid="stFileUploaderFile"],
        .main [data-testid="stFileUploaderFile"] *,
        .main [data-testid="stFileUploaderFileName"],
        .main .stFileUploaderFileData,
        .main .stFileUploaderFileData * {{
            color: #ffffff !important;
        }}
        #root .stApp [data-testid="stFileUploaderFile"] svg,
        #root .stApp [data-testid="stFileUploaderDeleteBtn"] svg,
        .main [data-testid="stFileUploaderFile"] svg,
        .main [data-testid="stFileUploaderDeleteBtn"] svg {{
            color: #ffffff !important;
            fill: #ffffff !important;
        }}
        #root .stApp [data-testid="stFileUploaderPagination"],
        #root .stApp [data-testid="stFileUploaderPagination"] *,
        .main [data-testid="stFileUploaderPagination"],
        .main [data-testid="stFileUploaderPagination"] * {{
            color: #f8fafc !important;
        }}
        #root .stApp [data-testid="stFileUploader"] [data-testid="stMarkdownContainer"] *,
        .main [data-testid="stFileUploader"] [data-testid="stMarkdownContainer"] * {{
            color: #ffffff !important;
        }}
        /* Light dropzone: dark copy. Universal * loses to `#root … stFileUploader span` — use real tags + extra attr for specificity. */
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] p,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] span,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] small,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] label,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] div,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] p,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] span,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] small,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] label,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] div,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] p,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] span,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] small,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] label,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] div,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] p,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] span,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] small,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] label,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzoneInstructions"] div {{
            color: #000000 !important;
        }}
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] button,
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] [data-testid^="stBaseButton"],
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] button,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] [data-testid^="stBaseButton"] {{
            color: #000000 !important;
        }}
        /* Cloud icon: set color on `svg` only. Do NOT set fill on all `path` — Material icons use a full-viewBox path with fill="none"; forcing fill paints a solid square. */
        #root .stApp [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] svg,
        .main [data-testid="stFileUploader"] [data-testid="stFileUploaderDropzone"] svg {{
            color: #000000 !important;
        }}
        /* Upload progress bar track + fill (visible on dark) */
        .main [data-testid="stProgress"] > div {{
            background-color: rgba(148, 163, 184, 0.25) !important;
        }}
        .main [data-testid="stProgress"] [role="progressbar"] {{
            background: linear-gradient(90deg, #38bdf8, #818cf8) !important;
        }}
        .main [data-testid="stProgressLabel"] {{
            color: #f8fafc !important;
        }}
        /* st.status (processing card) */
        .main [data-testid="stStatus"] summary,
        .main [data-testid="stStatus"] summary span,
        .main [data-testid="stStatus"] [data-testid="stMarkdownContainer"] p,
        .main [data-testid="stStatus"] [data-testid="stMarkdownContainer"] li {{
            color: #f8fafc !important;
        }}
        /* Plotly: frame + padding so titles / outside labels are not clipped by the card */
        [data-testid="stPlotlyChart"] {{
            border: 1px solid {C_BORDER};
            border-radius: 12px;
            padding: 0.65rem 0.85rem 0.85rem 0.85rem;
            overflow: visible;
            min-height: 12rem;
        }}
        [data-testid="stPlotlyChart"] .js-plotly-plot,
        [data-testid="stPlotlyChart"] .plotly {{
            overflow: visible !important;
        }}
        [data-testid="stDataFrame"] {{
            border: 1px solid {C_BORDER};
            border-radius: 12px;
            overflow: hidden;
        }}
        div[data-testid="stExpander"] {{
            background: {C_CARD};
            border: 1px solid {C_BORDER};
            border-radius: 12px;
            margin-top: 2rem !important;
            margin-bottom: 1.75rem !important;
        }}
        div[data-testid="stExpander"] details > summary {{
            padding: 0.85rem 1rem !important;
        }}
        div[data-testid="stExpander"] summary,
        div[data-testid="stExpander"] summary p,
        div[data-testid="stExpander"] summary span {{
            color: #ffffff !important;
        }}
        div[data-testid="stExpander"] svg {{
            fill: #ffffff !important;
        }}
        div[data-testid="stMetric"] {{
            background: {C_CARD};
            border: 1px solid {C_BORDER};
            border-radius: 14px;
            padding: 0.85rem 1rem;
        }}
        div[data-testid="stMetric"] label {{
            color: {C_MUTED} !important;
        }}
        div[data-testid="stMetric"] [data-testid="stMetricValue"] {{
            color: #f1f5f9 !important;
        }}
        /* Actions card: upload + metric same row height; uploaded files row = full card width */
        .st-key-call_intel_actions {{
            container-type: inline-size;
            container-name: callintel-actions;
            overflow: visible !important;
        }}
        .st-key-call_intel_actions [data-testid="stVerticalBlockBorderWrapper"] {{
            overflow: visible !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock {{
            display: flex !important;
            align-items: stretch !important;
            overflow: visible !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"] {{
            display: flex !important;
            flex-direction: column !important;
            align-self: stretch !important;
            min-height: 0 !important;
            overflow: visible !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"] > div {{
            flex: 1 1 auto !important;
            display: flex !important;
            flex-direction: column !important;
            min-height: 100% !important;
            overflow: visible !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"]:first-child [data-testid="stFileUploader"] {{
            flex: 1 1 auto !important;
            display: flex !important;
            flex-direction: column !important;
            min-height: 100% !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"]:last-child div[data-testid="stMetric"] {{
            flex: 1 1 auto !important;
            min-height: 100% !important;
            height: 100% !important;
            display: flex !important;
            flex-direction: column !important;
            justify-content: center !important;
            box-sizing: border-box !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"]:first-child ul:has([data-testid="stFileUploaderFile"]) {{
            width: 100% !important;
            max-width: 100% !important;
            box-sizing: border-box !important;
            margin: 2.5rem 0 0 0 !important;
            padding: 0 !important;
            list-style: none !important;
        }}
        @supports (width: 100cqi) {{
            .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"]:first-child ul:has([data-testid="stFileUploaderFile"]) {{
                width: 100cqi !important;
                max-width: 100cqi !important;
            }}
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"]:first-child li:has([data-testid="stFileUploaderFile"]) {{
            list-style: none !important;
            margin: 0 !important;
            padding: 0 !important;
        }}
        .st-key-call_intel_actions div.stHorizontalBlock > div[data-testid="stColumn"]:first-child ul:has([data-testid="stFileUploaderFile"]) > li {{
            margin: 0 !important;
            padding: 0 !important;
        }}
        .st-emotion-cache-fis6aj.e16xj5sw5 {{
            padding: 0 !important;
        }}
        .st-key-call_intel_actions [data-testid="stFileUploaderFile"] {{
            min-height: 2.1rem !important;
            border: 1px solid {C_BORDER} !important;
            border-radius: 10px !important;
            padding: 0.15rem 0.6rem !important;
            box-sizing: border-box !important;
            display: flex !important;
            align-items: center !important;
            justify-content: space-between !important;
            background: rgba(15, 23, 42, 0.15) !important;
        }}
        .st-key-call_intel_actions [data-testid="stFileUploaderFileName"] {{
            line-height: 1.2 !important;
        }}
        .st-key-call_intel_actions [data-testid="stFileUploaderDeleteBtn"] {{
            margin-left: 0.5rem !important;
            display: flex !important;
            align-items: center !important;
        }}
        .hero {{
            max-width: 100%;
            box-sizing: border-box;
            background: linear-gradient(135deg, rgba(56,189,248,0.12) 0%, rgba(99,102,241,0.08) 100%);
            border: 1px solid {C_BORDER};
            border-radius: 16px;
            padding: 1.5rem 1.75rem;
            margin-bottom: 1.25rem;
        }}
        .hero h1 {{
            color: #f8fafc;
            font-size: 1.75rem;
            font-weight: 700;
            margin: 0 0 0.35rem 0;
            letter-spacing: -0.02em;
        }}
        .hero p {{
            color: {C_MUTED};
            margin: 0;
            font-size: 1.05rem;
        }}
        h2, h3 {{
            color: #f8fafc !important;
        }}
        /* Tab bar: full-width pill row; inactive tabs must stay light (not default dark text) */
        .stTabs [data-baseweb="tab-list"] {{
            width: 100%;
            display: flex;
            gap: 10px;
            background: {C_CARD};
            border-radius: 14px;
            padding: 8px;
            border: 1px solid {C_BORDER};
            box-sizing: border-box;
        }}
        .stTabs [data-baseweb="tab-list"] button,
        .stTabs [data-baseweb="tab-list"] [role="tab"],
        .stTabs button[data-baseweb="tab"] {{
            flex: 1 1 0;
            min-height: 2.75rem;
            justify-content: center;
            font-size: 1.02rem !important;
            font-weight: 600 !important;
            border-radius: 10px !important;
            border: none !important;
            color: #f1f5f9 !important;
            background: rgba(15,23,42,0.35) !important;
        }}
        .stTabs [data-baseweb="tab-list"] button:hover,
        .stTabs button[data-baseweb="tab"]:hover {{
            color: #ffffff !important;
            background: rgba(51,65,85,0.65) !important;
        }}
        .stTabs [data-baseweb="tab-list"] button[aria-selected="true"],
        .stTabs button[data-baseweb="tab"][aria-selected="true"] {{
            background: linear-gradient(135deg, #0ea5e9, #6366f1) !important;
            color: #ffffff !important;
            box-shadow: 0 2px 12px rgba(14,165,233,0.35);
        }}
        .stTabs [data-baseweb="tab-list"] button[aria-selected="false"],
        .stTabs button[data-baseweb="tab"][aria-selected="false"] {{
            color: #e2e8f0 !important;
            opacity: 1 !important;
        }}
        /* Inner label text (Base Web sometimes nests spans) */
        .stTabs [data-baseweb="tab-list"] button p,
        .stTabs [data-baseweb="tab-list"] button span,
        .stTabs [data-baseweb="tab-list"] [role="tab"] p,
        .stTabs [data-baseweb="tab-list"] [role="tab"] span {{
            color: inherit !important;
        }}
        div[data-testid="stTabs"] button {{
            color: #f1f5f9 !important;
        }}
        div[data-testid="stTabs"] button[aria-selected="true"] {{
            color: #ffffff !important;
        }}
        /* Secondary buttons on dark (segmented_control looked white / wrong; applies app-wide in main) */
        .main button[kind="secondary"],
        .main [data-testid="stBaseButton-secondary"] {{
            background: rgba(30, 41, 59, 0.95) !important;
            color: #f8fafc !important;
            border: 1px solid {C_BORDER} !important;
        }}
        .main button[kind="secondary"]:hover,
        .main [data-testid="stBaseButton-secondary"]:hover {{
            background: rgba(51, 65, 85, 0.98) !important;
            color: #ffffff !important;
            border-color: #64748b !important;
        }}
        .main button[kind="primary"],
        .main [data-testid="stBaseButton-primary"] {{
            background: linear-gradient(135deg, #0ea5e9, #6366f1) !important;
            color: #ffffff !important;
            border: none !important;
        }}
        .main button[kind="primary"]:hover,
        .main [data-testid="stBaseButton-primary"]:hover {{
            color: #ffffff !important;
            box-shadow: 0 2px 12px rgba(14, 165, 233, 0.35);
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def plotly_default_layout(
    fig: go.Figure,
    height: int = 360,
    margin: dict[str, Any] | None = None,
) -> go.Figure:
    m: dict[str, Any] = dict(l=12, r=12, t=44, b=12)
    if margin:
        m.update(margin)
    fig.update_layout(
        autosize=False,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        font=dict(color="#ffffff", family="system-ui, sans-serif", size=14),
        margin=m,
        height=height,
        title_font=dict(size=17, color="#ffffff"),
        legend=dict(
            font=dict(color="#ffffff", size=13, family="system-ui, sans-serif"),
            title=dict(font=dict(color="#ffffff")),
            bgcolor="rgba(15,23,42,0.75)",
            bordercolor=C_BORDER,
            borderwidth=1,
        ),
    )
    return fig


def chart_sentiment_donut(sentiment: dict[str, int]) -> go.Figure:
    labels = ["Positive", "Neutral", "Negative"]
    values = [sentiment.get("Positive", 0), sentiment.get("Neutral", 0), sentiment.get("Negative", 0)]
    colors = [C_POS, C_NEU, C_NEG]
    sent_margin = dict(l=20, r=20, t=56, b=96)
    if sum(values) == 0:
        fig = go.Figure()
        fig.add_annotation(
            text="No completed calls yet",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=14, color=C_MUTED),
        )
        fig.update_layout(
            title=dict(
                text="Sentiment distribution",
                x=0.5,
                xanchor="center",
                font=dict(size=17, color="#ffffff"),
                pad=dict(b=8),
            ),
        )
        return plotly_default_layout(fig, height=360, margin=sent_margin)
    fig = go.Figure(
        data=[
            go.Pie(
                labels=labels,
                values=values,
                hole=0.62,
                domain=dict(x=[0.08, 0.92], y=[0.08, 0.82]),
                marker=dict(colors=colors, line=dict(color=C_BG, width=2)),
                textinfo="label+value",
                textposition="inside",
                insidetextorientation="horizontal",
                textfont=dict(size=13, color="#ffffff"),
                hovertemplate="<b>%{label}</b><br>Calls: %{value}<extra></extra>",
            )
        ]
    )
    fig.update_layout(
        title=dict(
            text="Sentiment distribution",
            x=0.5,
            xanchor="center",
            font=dict(size=17, color="#ffffff"),
            pad=dict(b=12),
        ),
        showlegend=True,
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.02,
            x=0.5,
            xanchor="center",
            font=dict(size=13, color="#f8fafc"),
            bgcolor="rgba(15,23,42,0.5)",
        ),
    )
    return plotly_default_layout(fig, height=420, margin=sent_margin)


def chart_keywords_bar(keyword_counts: list[tuple[str, int]]) -> go.Figure:
    if not keyword_counts:
        fig = go.Figure()
        fig.add_annotation(
            text="No keyword data yet",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=14, color=C_MUTED),
        )
        return plotly_default_layout(fig, height=320)

    words = [w.replace("_", " ").title() for w, _ in keyword_counts][::-1]
    counts = [c for _, c in keyword_counts][::-1]
    fig = go.Figure(
        go.Bar(
            x=counts,
            y=words,
            orientation="h",
            marker=dict(
                color=counts,
                colorscale=[[0, "#1e3a5f"], [1, C_ACCENT]],
                showscale=False,
            ),
            hovertemplate="%{y}: <b>%{x}</b> mentions<extra></extra>",
        )
    )
    fig.update_xaxes(
        gridcolor=C_GRID,
        zeroline=False,
        title=dict(text="Mentions across library", font=dict(size=12)),
    )
    fig.update_yaxes(showgrid=False)
    fig.update_layout(title=dict(text="Top topics (keywords)", x=0, xanchor="left"))
    return plotly_default_layout(fig, height=max(280, 28 * len(keyword_counts)))


def chart_call_scores(call_scores: list[dict[str, Any]]) -> go.Figure:
    if not call_scores:
        fig = go.Figure()
        fig.add_annotation(
            text="No scored calls yet",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(size=14, color=C_MUTED),
        )
        return plotly_default_layout(fig, height=280)

    names = [c["short"] for c in call_scores][::-1]
    scores = [c["score"] for c in call_scores][::-1]
    colors_bar = []
    for c in call_scores[::-1]:
        s = c.get("sentiment", "Neutral")
        if s == "Positive":
            colors_bar.append(C_POS)
        elif s == "Negative":
            colors_bar.append(C_NEG)
        else:
            colors_bar.append("#64748b")

    fig = go.Figure(
        go.Bar(
            x=scores,
            y=names,
            orientation="h",
            marker=dict(color=colors_bar),
            hovertemplate="%{y}<br>Score: %{x}/10<extra></extra>",
        )
    )
    fig.update_xaxes(
        range=[0, 10.5],
        gridcolor=C_GRID,
        zeroline=False,
        title=dict(text="Overall score (0–10)", font=dict(size=12)),
    )
    fig.update_yaxes(showgrid=False)
    fig.update_layout(title=dict(text="Calls by score", x=0, xanchor="left"))
    return plotly_default_layout(fig, height=max(300, 32 * len(call_scores)))


def chart_talk_time(ag: float, cu: float, *, height: int = 340, compact: bool = False) -> go.Figure:
    tsize = 12 if compact else 15
    pie_domain = dict(x=[0.02, 0.98], y=[0.02, 0.80]) if compact else None
    pie = dict(
        labels=["Agent", "Customer"],
        values=[max(ag, 0.01), max(cu, 0.01)],
        hole=0.55,
        marker=dict(colors=["#6366f1", "#22d3ee"], line=dict(color=C_BG, width=2)),
        textinfo="label+percent",
        textfont=dict(size=tsize, color="#ffffff"),
        hovertemplate="<b>%{label}</b><br>%{percent}<extra></extra>",
    )
    if pie_domain is not None:
        pie["domain"] = pie_domain
    fig = go.Figure(data=[go.Pie(**pie)])
    fig.update_layout(
        title=dict(
            text="Talk time split",
            x=0.5,
            xanchor="center",
            font=dict(size=14 if compact else 17, color="#ffffff"),
            pad=dict(b=6),
        ),
        # Labels are on slices; default legend text stays dark in some themes without this.
        showlegend=False,
    )
    mt = 50 if compact else 44
    mb = 16 if compact else 12
    return plotly_default_layout(fig, height=height, margin=dict(l=10, r=10, t=mt, b=mb))


def chart_agent_radar(perf: dict[str, Any], *, height: int = 380, compact: bool = False) -> go.Figure:
    keys = [
        "communication_clarity",
        "politeness",
        "business_knowledge",
        "problem_handling",
        "listening_ability",
    ]
    labels = ["Clarity", "Politeness", "Business IQ", "Objections", "Listening"]
    r = [float(perf.get(k, 5) or 5) for k in keys]
    r.append(r[0])
    theta = labels + [labels[0]]
    fig = go.Figure(
        go.Scatterpolar(
            r=r,
            theta=theta,
            fill="toself",
            fillcolor="rgba(56,189,248,0.35)",
            line=dict(color=C_ACCENT, width=2),
            hovertemplate="%{theta}: %{r}/10<extra></extra>",
        )
    )
    # Polar charts need inset domain + margins; compact mode fits 3-column rows.
    inset = 0.06 if compact else 0.12
    ax_fs = 9 if compact else 12
    fig.update_layout(
        polar=dict(
            domain=dict(x=[inset, 1 - inset], y=[inset, 1 - inset]),
            bgcolor="rgba(30,41,59,0.5)",
            radialaxis=dict(
                range=[0, 10],
                tickfont=dict(size=ax_fs, color=C_MUTED),
                gridcolor=C_GRID,
            ),
            angularaxis=dict(
                tickfont=dict(size=ax_fs, color="#e2e8f0"),
                gridcolor=C_GRID,
            ),
        ),
        title=dict(
            text="Agent performance profile",
            x=0.5,
            xanchor="center",
            font=dict(size=13 if compact else 17, color="#ffffff"),
            pad=dict(b=4),
        ),
        showlegend=False,
    )
    m = dict(l=4, r=4, t=44, b=4) if compact else dict(l=32, r=32, t=52, b=28)
    return plotly_default_layout(fig, height=height, margin=m)


def chart_questionnaire_coverage(
    questionnaire: list[dict[str, Any]],
    *,
    height: int = 320,
    compact: bool = False,
) -> go.Figure:
    asked = sum(1 for q in questionnaire if isinstance(q, dict) and q.get("asked"))
    total = max(len(questionnaire), 15)
    not_asked = total - asked
    tsize = 11 if compact else 14
    mid_sz = 18 if compact else 22
    sub_sz = 11 if compact else 13
    pie_domain = dict(x=[0.02, 0.98], y=[0.02, 0.78]) if compact else dict(x=[0, 1], y=[0, 1])
    fig = go.Figure(
        data=[
            go.Pie(
                labels=["Covered", "Not asked"],
                values=[asked, max(not_asked, 0)],
                hole=0.7,
                domain=pie_domain,
                marker=dict(colors=["#34d399", "#475569"], line=dict(color=C_BG, width=2)),
                textinfo="label+value",
                textfont=dict(size=tsize, color="#ffffff"),
                hovertemplate="<b>%{label}</b><br>%{value} questions<extra></extra>",
            )
        ]
    )
    y_center = 0.42 if compact else 0.5
    fig.add_annotation(
        text=f"<b>{asked}</b><br><span style='font-size:{sub_sz}px;color:#e2e8f0'>of {total}</span>",
        x=0.5,
        y=y_center,
        font=dict(size=mid_sz, color="#ffffff"),
        showarrow=False,
    )
    fig.update_layout(
        title=dict(
            text="Discovery coverage (Q1–Q15)",
            x=0.5,
            xanchor="center",
            font=dict(size=14 if compact else 17, color="#ffffff"),
            pad=dict(b=8),
        ),
        showlegend=False,
    )
    mt = 54 if compact else 44
    mb = 18 if compact else 12
    return plotly_default_layout(fig, height=height, margin=dict(l=10, r=10, t=mt, b=mb))


def get_conn():
    c = db.get_connection()
    db.init_db(c)
    return c


def ensure_client() -> OpenAI | None:
    load_dotenv()
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        return None
    return OpenAI(api_key=key)


@st.dialog("Delete this call?")
def delete_call_dialog(cid: int, cname: str) -> None:
    """Opened only on the same script run as Delete (no session pending flag).
    Closing via X does not rerun the app, so we must not rely on st.session_state to reopen."""
    st.markdown(
        "<p style='color:#cbd5e1;font-size:1rem;line-height:1.55;margin:0;'>"
        "This removes the row from the database and deletes the stored audio file.</p>"
        f"<p style='color:#fff;font-weight:600;margin:0.85rem 0 0 0;'>{html.escape(cname)}</p>",
        unsafe_allow_html=True,
    )
    d1, d2 = st.columns(2)
    with d1:
        if st.button("Cancel", use_container_width=True, key="delete_dialog_cancel"):
            st.rerun()
    with d2:
        if st.button("Delete permanently", type="primary", use_container_width=True, key="delete_dialog_ok"):
            conn = get_conn()
            db.delete_call(conn, cid, project_root=ROOT)
            if st.session_state.view_id == cid:
                ids = [r.id for r in db.list_calls(conn)]
                st.session_state.view_id = ids[0] if ids else None
            st.toast("Call deleted.", icon="🗑️")
            st.rerun()


def main() -> None:
    st.set_page_config(
        page_title="Call Intelligence",
        page_icon="📞",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    load_dotenv()
    inject_styles()

    if "view_id" not in st.session_state:
        st.session_state.view_id = None
    if "last_upload_sig" not in st.session_state:
        st.session_state.last_upload_sig = None
    if "app_nav" not in st.session_state:
        st.session_state.app_nav = "main"
    # Legacy: used to persist delete intent (caused dialog to reopen every rerun / autorefresh).
    st.session_state.pop("pending_delete_id", None)
    st.session_state.pop("pending_delete_name", None)

    # Full-page refresh every 30s so dashboards stay in sync with the database
    st_autorefresh(interval=30 * 1000, key="call_intel_refresh_30s")

    top_left, top_right = st.columns([5, 1])
    with top_left:
        st.markdown(
            "<p style='color:#cbd5e1;font-size:1rem;margin:0;padding:0.35rem 0 0 0;'>"
            "Data auto-refreshes every <strong>30 seconds</strong>. "
            "Use <strong>Refresh data</strong> for an immediate reload.</p>",
            unsafe_allow_html=True,
        )
    with top_right:
        if st.button("Refresh data", use_container_width=True, type="secondary"):
            st.rerun()

    st.markdown(
        """
        <div class="hero">
            <h1>Call Intelligence</h1>
            <p>Sales call transcription · sentiment · discovery · coaching insights</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    client = ensure_client()
    if client is None:
        st.error("Set **OPENAI_API_KEY** in your environment or a `.env` file in the project root.")
        st.stop()

    conn = get_conn()
    calls = db.list_calls(conn)

    with st.container(border=True, key="call_intel_actions"):
        st.markdown("### Actions")
        st.markdown(
            "<p style='color:#ffffff;margin:0 0 0.75rem 0;font-size:1.02rem;line-height:1.55;'>"
            "Upload <strong style=\"color:#ffffff\">MP3, WAV, M4A, WebM, or OGG</strong> — "
            "up to <strong style=\"color:#ffffff\">200 MB</strong> per file.</p>",
            unsafe_allow_html=True,
        )
        up_col, metric_col = st.columns([4, 1], vertical_alignment="top")
        with up_col:
            up = st.file_uploader(
                "Upload audio",
                type=["mp3", "wav", "m4a", "webm", "ogg"],
                label_visibility="collapsed",
            )
        with metric_col:
            st.metric("Calls in database", len(calls))

        if up is not None:
            sig = f"{up.name}:{getattr(up, 'size', 0)}"
            if st.session_state.last_upload_sig != sig:
                dest = ROOT / "data" / "uploads" / f"upload_{uuid.uuid4().hex[:10]}_{up.name}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                try:
                    with st.status(
                        "Processing upload — saving & analyzing…",
                        expanded=True,
                        state="running",
                    ) as status:
                        status.markdown(
                            f'<p style="color:#e2e8f0;margin:0 0 0.5rem 0;">File: '
                            f"<strong style=\"color:#fff\">{html.escape(up.name or '')}</strong></p>",
                            unsafe_allow_html=True,
                        )
                        status.markdown(
                            '<p style="color:#cbd5e1;font-size:0.95rem;margin:0;">'
                            "Whisper transcription + coaching analysis (often 1–3 min).</p>",
                            unsafe_allow_html=True,
                        )
                        bar = status.progress(0, text="Saving to disk…")
                        dest.write_bytes(up.getvalue())
                        bar.progress(0.2, text="Saved — transcribing & analyzing…")
                        status.update(label="Running AI pipeline (Whisper + analysis)…")
                        ingest_and_process(
                            conn,
                            dest,
                            client=client,
                            project_root=ROOT,
                            skip_if_complete=False,
                        )
                        bar.progress(1.0, text="Complete")
                        status.update(label="Done — added to the library", state="complete")
                        status.markdown(
                            f'<p style="color:#fff;margin:0.5rem 0 0 0;"><strong>{html.escape(up.name or "")}</strong> '
                            "is ready. Open it from <strong>Individual call</strong> after refresh.</p>",
                            unsafe_allow_html=True,
                        )
                    st.session_state.last_upload_sig = sig
                    st.success("Processed uploaded file.")
                    st.rerun()
                except Exception as e:
                    st.error(str(e))

    st.divider()

    if st.session_state.pop("pending_open_individual", False):
        st.session_state.app_nav = "call"

    with st.container(border=True):
        n1, n2 = st.columns(2, gap="medium")
        with n1:
            if st.button(
                "Main dashboard",
                key="nav_btn_main",
                use_container_width=True,
                type="primary" if st.session_state.app_nav == "main" else "secondary",
            ):
                st.session_state.app_nav = "main"
                st.rerun()
        with n2:
            if st.button(
                "Individual call",
                key="nav_btn_call",
                use_container_width=True,
                type="primary" if st.session_state.app_nav == "call" else "secondary",
            ):
                st.session_state.app_nav = "call"
                st.rerun()

    st.markdown('<div style="height:0.65rem" aria-hidden="true"></div>', unsafe_allow_html=True)

    if st.session_state.app_nav == "main":
        agg = aggregate_dashboard(calls)
        r1c1, r1c2, r1c3, r1c4 = st.columns(4)
        r1c1.metric("Total analyzed", agg["total_calls"])
        r1c2.metric("Avg. call score", f"{agg['average_call_score']:.2f}")
        r1c3.metric("Avg. duration", f"{agg['average_duration_seconds']:.1f}s")
        r1c4.metric("Action items (total)", agg["action_items_total"])

        st.markdown("### Analytics")
        st.markdown(
            '<p style="color:#fff;font-size:0.95rem;line-height:1.5;margin:0 0 0.75rem 0;">'
            "Sentiment mix, topics, and score ranking across processed calls.</p>",
            unsafe_allow_html=True,
        )
        row2_l, row2_r = st.columns(2)
        with row2_l:
            st.plotly_chart(
                chart_sentiment_donut(agg["sentiment"]),
                use_container_width=True,
                config=PLOTLY_CONFIG,
            )
        with row2_r:
            st.plotly_chart(
                chart_keywords_bar(agg.get("keyword_counts") or []),
                use_container_width=True,
                config=PLOTLY_CONFIG,
            )

        st.plotly_chart(
            chart_call_scores(agg.get("call_scores") or []),
            use_container_width=True,
            config=PLOTLY_CONFIG,
        )

        st.markdown("### Call library")
        st.markdown(
            "<p style='color:#e2e8f0;margin:0 0 0.75rem 0;font-size:1rem;line-height:1.5'>"
            "Choose a row and click <strong style=\"color:#ffffff\">View</strong> to open "
            "<strong style=\"color:#ffffff\">Individual call</strong> with that recording. "
            "Use <strong style=\"color:#ffffff\">Delete</strong> to remove a call and its file.</p>",
            unsafe_allow_html=True,
        )
        if not calls:
            st.info(
                "No calls yet. Upload audio in **Actions**, or run "
                "`python -m call_intel.cli ingest --dir Document/` to import samples."
            )
        else:
            with st.container(border=True):
                h1, h2, h3, h4 = st.columns([4, 2, 2, 1])
                h1.markdown(
                    "<span style='color:#94a3b8;font-size:0.8rem;font-weight:700;margin:0;text-transform:uppercase;letter-spacing:0.06em'>File</span>",
                    unsafe_allow_html=True,
                )
                h2.markdown(
                    "<span style='color:#94a3b8;font-size:0.8rem;font-weight:700;margin:0;text-transform:uppercase;letter-spacing:0.06em'>Sentiment</span>",
                    unsafe_allow_html=True,
                )
                h3.markdown(
                    "<span style='color:#94a3b8;font-size:0.8rem;font-weight:700;margin:0;text-transform:uppercase;letter-spacing:0.06em'>Score</span>",
                    unsafe_allow_html=True,
                )
                h4.markdown(
                    "<span style='color:#94a3b8;font-size:0.8rem;font-weight:700;margin:0;text-transform:uppercase;letter-spacing:0.06em'>Action</span>",
                    unsafe_allow_html=True,
                )
                st.markdown(
                    "<hr style='border:none;border-top:1px solid #334155;margin:0.5rem 0 0.75rem 0' />",
                    unsafe_allow_html=True,
                )
                delete_trigger_id: int | None = None
                delete_trigger_name = ""
                for idx, row in enumerate(calls):
                    a = parse_analysis(row.analysis_json) if row.analysis_json else None
                    sent = a.get("call_sentiment", "—") if a else row.status
                    score = a.get("overall_call_score", "—") if a else f"{row.status}"
                    c1, c2, c3, c4 = st.columns([4, 2, 2, 1])
                    c1.markdown(
                        f"<div style='color:#f8fafc;font-weight:500;font-size:0.98rem;word-break:break-word'>"
                        f"{html.escape(row.original_name)}</div>",
                        unsafe_allow_html=True,
                    )
                    c2.markdown(sentiment_badge_html(str(sent)), unsafe_allow_html=True)
                    c3.markdown(score_cell_html(score, row.status), unsafe_allow_html=True)
                    with c4:
                        ac1, ac2 = st.columns(2, gap="small")
                        with ac1:
                            if st.button("View", key=f"open_{row.id}", type="primary", use_container_width=True):
                                st.session_state.view_id = row.id
                                st.session_state.pending_open_individual = True
                                st.rerun()
                        with ac2:
                            if st.button("Delete", key=f"del_{row.id}", type="secondary", use_container_width=True):
                                delete_trigger_id = row.id
                                delete_trigger_name = row.original_name
                    if idx < len(calls) - 1:
                        st.markdown(
                            "<hr style='border:none;border-top:1px solid #334155;margin:0.65rem 0' />",
                            unsafe_allow_html=True,
                        )
                if delete_trigger_id is not None:
                    delete_call_dialog(delete_trigger_id, delete_trigger_name)

    else:
        ids = [c.id for c in calls]
        if not ids:
            st.info("No calls to display.")
        else:
            default_idx = ids.index(st.session_state.view_id) if st.session_state.view_id in ids else 0
            choice = st.selectbox(
                "Select call",
                ids,
                index=default_idx,
                format_func=lambda i: next(
                    (c.original_name for c in calls if c.id == i),
                    str(i),
                ),
            )
            st.session_state.view_id = choice

            row = db.get_call(conn, choice)
            if not row:
                st.stop()

            top_row = st.columns([1, 1])
            with top_row[0]:
                root_audio = ROOT / row.stored_path
                if not root_audio.is_file():
                    st.error(f"Audio not found: {root_audio}")
                else:
                    st.markdown(
                        '<p style="color:#fff;font-size:1.05rem;font-weight:700;margin:0 0 0.65rem 0;">'
                        "Recording</p>",
                        unsafe_allow_html=True,
                    )
                    st.audio(str(root_audio))

            with top_row[1]:
                _dur = (
                    f'<p style="color:#fff;font-size:0.95rem;line-height:1.75;margin:0.35rem 0;">'
                    f"Duration · <strong>{row.duration_seconds:.0f}s</strong></p>"
                    if row.duration_seconds is not None
                    else ""
                )
                _status_pill = call_status_pill_html(row.status)
                st.markdown(
                    f'<div style="border:1px solid {C_BORDER};border-radius:12px;padding:1.35rem 1.5rem;'
                    f"background:{C_CARD};"
                    f'">'
                    f'<p style="color:#fff;font-size:1.05rem;font-weight:700;margin:0 0 0.65rem 0;">Quick facts</p>'
                    f"{_dur}"
                    f'<p style="color:#fff;font-size:0.95rem;line-height:1.75;margin:0.5rem 0;display:flex;'
                    f'align-items:center;flex-wrap:wrap;gap:0.5rem;">'
                    f"Status · {_status_pill}</p>"
                    f'<p style="color:#fff;font-size:0.95rem;line-height:1.75;margin:0.35rem 0 0 0;">'
                    f"Expand <strong>Transcript</strong> below for full text or timestamps.</p>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

            if row.error_message and row.status == "error":
                st.error(row.error_message)

            if row.transcript:
                with st.expander("Transcript", expanded=False):
                    segs: list | None = None
                    if row.segments_json:
                        try:
                            segs = json.loads(row.segments_json)
                        except json.JSONDecodeError:
                            segs = None
                    if segs and isinstance(segs, list) and any(
                        isinstance(s, dict) and (s.get("text") or "").strip() for s in segs
                    ):
                        st.markdown(
                            "<p style=\"color:#fff;font-size:0.9rem;line-height:1.5;margin:0 0 0.75rem 0;\">"
                            "Timestamps are rounded for readability. Sales rep / Customer labels "
                            "alternate by segment (Whisper does not separate speakers).</p>",
                            unsafe_allow_html=True,
                        )
                        st.markdown(transcript_segments_html(segs), unsafe_allow_html=True)
                    else:
                        st.markdown(
                            f'<div style="border:1px solid {C_BORDER};border-radius:12px;padding:1rem 1.1rem;'
                            f"background:{C_CARD};color:#fff;font-size:1.02rem;line-height:1.65;"
                            f'white-space:pre-wrap;word-break:break-word;">{html.escape(row.transcript)}</div>',
                            unsafe_allow_html=True,
                        )

            a = parse_analysis(row.analysis_json)
            if not a:
                st.warning("No analysis yet (processing or failed).")
            else:
                render_call_analysis(a)


def render_call_analysis(a: dict) -> None:
    summary = str(a.get("call_summary") or "")
    summary_body = html.escape(summary).replace("\n", "<br/>")
    st.markdown(
        f'<div style="margin-top:0.5rem;padding-top:1.25rem;margin-bottom:1.75rem;">'
        f'<p style="color:#fff;font-size:1.12rem;font-weight:700;margin:0 0 0.85rem 0;letter-spacing:-0.01em;">Summary</p>'
        f'<div style="color:#fff;font-size:1.05rem;line-height:1.75;">{summary_body}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    s1, s2 = st.columns([1, 2])
    with s1:
        sent = a.get("call_sentiment", "Neutral")
        color = C_POS if sent == "Positive" else (C_NEG if sent == "Negative" else C_NEU)
        rat = html.escape(str(a.get("call_sentiment_rationale") or ""))
        st.markdown(
            f'<p style="color:#cbd5e1;font-size:0.95rem;margin-bottom:0.35rem;">Sentiment</p>'
            f'<p style="color:{color};font-size:1.75rem;font-weight:700;margin:0;">{html.escape(str(sent))}</p>'
            f'<p style="color:#fff;font-size:1.02rem;line-height:1.55;margin-top:0.5rem;">{rat}</p>',
            unsafe_allow_html=True,
        )
    with s2:
        st.metric("Overall score (0–10)", a.get("overall_call_score", "—"))
        rationale = str(a.get("overall_call_score_rationale") or "")
        if rationale:
            st.markdown(
                f'<p style="color:#fff;font-size:0.95rem;line-height:1.55;margin:0.35rem 0 0 0;">'
                f"{html.escape(rationale)}</p>",
                unsafe_allow_html=True,
            )

    st.markdown('<div style="margin:1.25rem 0 0.75rem 0;"></div>', unsafe_allow_html=True)
    st.divider()
    st.markdown(
        '<p style="color:#fff;font-size:1.12rem;font-weight:700;margin:1rem 0 0.65rem 0;">Insights</p>',
        unsafe_allow_html=True,
    )
    st.markdown(
        '<p style="color:#cbd5e1;font-size:0.95rem;line-height:1.5;margin:0 0 1.1rem 0;">'
        "Talk time split, agent performance, and discovery coverage are shown in one row below.</p>",
        unsafe_allow_html=True,
    )
    tt = a.get("talk_time") or {}
    ag = float(tt.get("agent_percent", 50))
    cu = float(tt.get("customer_percent", 50))
    perf = a.get("agent_performance") or {}
    qlist = a.get("questionnaire") or []

    insight_h = 300
    qc1, qc2, qc3 = st.columns(3, gap="large")
    with qc1:
        st.plotly_chart(
            chart_talk_time(ag, cu, height=insight_h, compact=True),
            use_container_width=True,
            config=PLOTLY_CONFIG,
        )
        st.markdown(
            f'<p style="color:#cbd5e1;font-size:0.85rem;margin:0.25rem 0 0 0;line-height:1.45;">'
            f"Talk time estimate · {html.escape(str(tt.get('method', 'llm')))}</p>",
            unsafe_allow_html=True,
        )
    with qc2:
        st.plotly_chart(
            chart_agent_radar(perf, height=insight_h, compact=True),
            use_container_width=True,
            config=PLOTLY_CONFIG,
        )
    with qc3:
        st.plotly_chart(
            chart_questionnaire_coverage(
                qlist if isinstance(qlist, list) else [],
                height=insight_h,
                compact=True,
            ),
            use_container_width=True,
            config=PLOTLY_CONFIG,
        )

    st.markdown(
        '<p style="color:#fff;font-size:1.12rem;font-weight:700;margin:1.35rem 0 0.75rem 0;">'
        "Agent metrics (1–10)</p>",
        unsafe_allow_html=True,
    )
    labels = [
        ("Clarity", "communication_clarity"),
        ("Politeness", "politeness"),
        ("Business IQ", "business_knowledge"),
        ("Objections", "problem_handling"),
        ("Listening", "listening_ability"),
    ]
    m1, m2, m3 = st.columns(3)
    m4, m5 = st.columns(2)
    for col, (label, key) in zip((m1, m2, m3), labels[:3]):
        col.metric(label, perf.get(key, "—"))
    for col, (label, key) in zip((m4, m5), labels[3:]):
        col.metric(label, perf.get(key, "—"))

    st.markdown(
        '<p style="color:#fff;font-size:1.12rem;font-weight:700;margin:1.35rem 0 0.75rem 0;">'
        "Discovery questionnaire (Q1–Q15)</p>",
        unsafe_allow_html=True,
    )
    qrows = []
    for item in a.get("questionnaire") or []:
        if not isinstance(item, dict):
            continue
        qid = item.get("id", "")
        qrows.append(
            {
                "ID": qid,
                "Question": QUESTION_BY_ID.get(qid, ""),
                "Asked?": "Yes" if item.get("asked") else "No",
                "Evidence": item.get("evidence") or "",
            }
        )
    st.dataframe(qrows, use_container_width=True, hide_index=True)

    kw1, kw2 = st.columns(2)
    with kw1:
        st.markdown(
            '<p style="color:#fff;font-size:1.05rem;font-weight:700;margin:0 0 0.65rem 0;">'
            "Keywords (this call)</p>",
            unsafe_allow_html=True,
        )
        kws = a.get("top_keywords") or []
        if kws:
            st.markdown(
                " ".join(
                    f'<span style="display:inline-block;background:#334155;color:#fff;padding:0.25rem 0.6rem;border-radius:8px;margin:0.2rem;font-size:0.85rem;">{html.escape(str(k))}</span>'
                    for k in kws
                ),
                unsafe_allow_html=True,
            )
        else:
            st.markdown('<p style="color:#94a3b8;margin:0;">—</p>', unsafe_allow_html=True)

    with kw2:
        st.markdown(
            '<p style="color:#fff;font-size:1.05rem;font-weight:700;margin:0 0 0.65rem 0;">'
            "Follow-up actions</p>",
            unsafe_allow_html=True,
        )
        for it in a.get("action_items") or []:
            st.markdown(
                f'<p style="color:#fff;font-size:1.02rem;line-height:1.55;margin:0.35rem 0;">• {html.escape(str(it))}</p>',
                unsafe_allow_html=True,
            )

    st.markdown(
        '<p style="color:#fff;font-size:1.12rem;font-weight:700;margin:1.35rem 0 0.75rem 0;">'
        "Coaching notes</p>",
        unsafe_allow_html=True,
    )
    pos = a.get("positive_observations") or []
    neg = a.get("negative_observations") or []
    cpos, cneg = st.columns(2)
    with cpos:
        st.markdown(
            f'<div style="border-left:3px solid {C_POS};padding-left:0.75rem;"><b style="color:{C_POS};">Strengths</b></div>',
            unsafe_allow_html=True,
        )
        for x in pos:
            st.markdown(
                f'<p style="color:#fff;margin:0.35rem 0;">✓ {html.escape(str(x))}</p>',
                unsafe_allow_html=True,
            )
    with cneg:
        st.markdown(
            f'<div style="border-left:3px solid {C_NEG};padding-left:0.75rem;"><b style="color:{C_NEG};">Growth areas</b></div>',
            unsafe_allow_html=True,
        )
        for x in neg:
            st.markdown(
                f'<p style="color:#fff;margin:0.35rem 0;">→ {html.escape(str(x))}</p>',
                unsafe_allow_html=True,
            )


if __name__ == "__main__":
    main()
