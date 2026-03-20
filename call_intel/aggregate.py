"""Aggregate KPIs for the main dashboard."""

from __future__ import annotations

from collections import Counter
from typing import Any

from call_intel.db import CallRow, parse_analysis


def aggregate_dashboard(calls: list[CallRow]) -> dict[str, Any]:
    completed = [
        c
        for c in calls
        if c.status == "complete" and c.analysis_json and c.transcript
    ]
    n = len(completed)
    sentiment_counts = Counter({"Positive": 0, "Neutral": 0, "Negative": 0})
    scores: list[float] = []
    durations: list[float] = []
    keyword_counter: Counter[str] = Counter()
    action_total = 0

    for c in completed:
        a = parse_analysis(c.analysis_json)
        if not a:
            continue
        s = a.get("call_sentiment")
        if s in sentiment_counts:
            sentiment_counts[s] += 1
        else:
            sentiment_counts["Neutral"] += 1

        try:
            scores.append(float(a.get("overall_call_score", 0)))
        except (TypeError, ValueError):
            pass

        if c.duration_seconds is not None:
            durations.append(float(c.duration_seconds))

        for kw in a.get("top_keywords") or []:
            if isinstance(kw, str) and kw.strip():
                keyword_counter[kw.strip().lower()] += 1

        items = a.get("action_items") or []
        if isinstance(items, list):
            action_total += len([x for x in items if str(x).strip()])

    avg_score = round(sum(scores) / len(scores), 2) if scores else 0.0
    avg_dur = round(sum(durations) / len(durations), 1) if durations else 0.0

    top_kw = [k for k, _ in keyword_counter.most_common(15)]
    keyword_counts = list(keyword_counter.most_common(15))

    call_scores: list[dict[str, Any]] = []
    for c in completed:
        a = parse_analysis(c.analysis_json)
        if not a:
            continue
        try:
            sc = float(a.get("overall_call_score", 0))
        except (TypeError, ValueError):
            sc = 0.0
        name = c.original_name or f"Call #{c.id}"
        short = name if len(name) <= 36 else name[:33] + "…"
        call_scores.append(
            {
                "id": c.id,
                "name": name,
                "short": short,
                "score": sc,
                "sentiment": a.get("call_sentiment") or "Neutral",
            }
        )
    call_scores.sort(key=lambda x: x["score"], reverse=True)

    return {
        "total_calls": n,
        "sentiment": dict(sentiment_counts),
        "average_call_score": avg_score,
        "average_duration_seconds": avg_dur,
        "top_keywords": top_kw,
        "keyword_counts": keyword_counts,
        "call_scores": call_scores,
        "action_items_total": action_total,
    }
