"""LLM structured analysis per APPLICATION_PROMPT §6."""

from __future__ import annotations

import json
import re
from typing import Any

from openai import OpenAI

from call_intel.questionnaire import CANONICAL_QUESTIONS

ANALYSIS_MODEL = "gpt-4o-mini"


def _strip_json_fence(s: str) -> str:
    s = s.strip()
    m = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", s)
    if m:
        return m.group(1).strip()
    return s


def _default_questionnaire() -> list[dict[str, Any]]:
    return [
        {"id": q["id"], "asked": False, "evidence": ""}
        for q in CANONICAL_QUESTIONS
    ]


def _merge_questionnaire(model_q: Any) -> list[dict[str, Any]]:
    by_id = {q["id"]: dict(q) for q in _default_questionnaire()}
    if isinstance(model_q, list):
        for item in model_q:
            if not isinstance(item, dict):
                continue
            qid = item.get("id")
            if qid in by_id:
                by_id[qid]["asked"] = bool(item.get("asked", False))
                ev = item.get("evidence") or item.get("evidence_quote")
                by_id[qid]["evidence"] = (ev or "") if isinstance(ev, str) else ""
    return list(by_id.values())


def _clamp_int(n: Any, lo: int, hi: int, default: int) -> int:
    try:
        v = int(round(float(n)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def normalize_analysis(raw: dict[str, Any]) -> dict[str, Any]:
    ap = raw.get("agent_performance") or {}
    perf = {
        "communication_clarity": _clamp_int(ap.get("communication_clarity"), 1, 10, 5),
        "politeness": _clamp_int(ap.get("politeness"), 1, 10, 5),
        "business_knowledge": _clamp_int(ap.get("business_knowledge"), 1, 10, 5),
        "problem_handling": _clamp_int(ap.get("problem_handling"), 1, 10, 5),
        "listening_ability": _clamp_int(ap.get("listening_ability"), 1, 10, 5),
    }
    tt = raw.get("talk_time") or {}
    agent_p = float(tt.get("agent_percent", 50))
    cust_p = float(tt.get("customer_percent", 50))
    s = agent_p + cust_p
    if s <= 0:
        agent_p, cust_p = 50.0, 50.0
    else:
        agent_p = round(100.0 * agent_p / s, 1)
        cust_p = round(100.0 - agent_p, 1)

    sent = raw.get("call_sentiment") or "Neutral"
    if sent not in ("Positive", "Neutral", "Negative"):
        sent = "Neutral"

    out = {
        "call_summary": str(raw.get("call_summary") or ""),
        "call_sentiment": sent,
        "call_sentiment_rationale": str(raw.get("call_sentiment_rationale") or ""),
        "overall_call_score": _clamp_int(raw.get("overall_call_score"), 0, 10, 5),
        "overall_call_score_rationale": str(raw.get("overall_call_score_rationale") or ""),
        "talk_time": {
            "agent_percent": agent_p,
            "customer_percent": cust_p,
            "method": str(tt.get("method") or "llm_estimate"),
        },
        "agent_performance": perf,
        "questionnaire": _merge_questionnaire(raw.get("questionnaire")),
        "top_keywords": _str_list(raw.get("top_keywords"), 15),
        "action_items": _str_list(raw.get("action_items"), 30),
        "positive_observations": _str_list(raw.get("positive_observations"), 10),
        "negative_observations": _str_list(raw.get("negative_observations"), 10),
    }
    return out


def _str_list(val: Any, max_items: int) -> list[str]:
    if not isinstance(val, list):
        return []
    out = [str(x).strip() for x in val if str(x).strip()]
    return out[:max_items]


def build_analysis_prompt(transcript: str) -> tuple[str, str]:
    q_lines = "\n".join(f'{q["id"]}: {q["text"]}' for q in CANONICAL_QUESTIONS)
    system = (
        "You are an expert sales call analyst for kitchen cabinet sales. "
        "Given the transcript, output a single JSON object only (no markdown). "
        "Score agent_performance dimensions 1-10. overall_call_score is 0-10. "
        "call_sentiment must be exactly one of: Positive, Neutral, Negative. "
        "For questionnaire, include every id Q1 through Q15 with asked true/false and optional short evidence quote. "
        "Infer talk_time agent_percent and customer_percent (sum ~100) from speaking balance in the transcript. "
        "action_items: imperative next steps. positive_observations and negative_observations: 3-6 bullets each."
    )
    user = f"TRANSCRIPT:\n{transcript}\n\nCANONICAL QUESTIONS:\n{q_lines}\n\n"
    user += (
        "Return JSON keys: call_summary, call_sentiment, call_sentiment_rationale, "
        "overall_call_score, overall_call_score_rationale, talk_time {agent_percent, customer_percent, method}, "
        "agent_performance {communication_clarity, politeness, business_knowledge, problem_handling, listening_ability}, "
        "questionnaire [{id, asked, evidence}], top_keywords [], action_items [], positive_observations [], negative_observations []."
    )
    return system, user


def analyze_transcript(client: OpenAI, transcript: str, *, model: str = ANALYSIS_MODEL) -> dict[str, Any]:
    if not transcript.strip():
        raise ValueError("Empty transcript")

    system, user = build_analysis_prompt(transcript)

    def _call() -> str:
        r = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.3,
        )
        return (r.choices[0].message.content or "").strip()

    text = _call()
    try:
        data = json.loads(_strip_json_fence(text))
    except json.JSONDecodeError:
        r = client.chat.completions.create(
            model=model,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": "Fix the following into a single valid JSON object only."},
                {"role": "user", "content": text[:12000]},
            ],
            temperature=0,
        )
        text = (r.choices[0].message.content or "").strip()
        data = json.loads(_strip_json_fence(text))

    return normalize_analysis(data)


def analysis_to_json(analysis: dict[str, Any]) -> str:
    return json.dumps(analysis, ensure_ascii=False, indent=2)
