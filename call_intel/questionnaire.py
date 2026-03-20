"""Canonical Q1–Q15 discovery library (kitchen cabinet sales)."""

from __future__ import annotations

CANONICAL_QUESTIONS: list[dict[str, str]] = [
    {"id": "Q1", "text": "Are you remodeling the entire kitchen or just replacing cabinets?"},
    {"id": "Q2", "text": "Is this kitchen for your primary home or a rental property?"},
    {"id": "Q3", "text": "What is the approximate size or layout of your kitchen?"},
    {"id": "Q4", "text": "Are you planning to keep the same layout or redesign the kitchen?"},
    {"id": "Q5", "text": "Do you have a preferred cabinet style (Shaker, flat panel, traditional)?"},
    {"id": "Q6", "text": "Do you have a preferred cabinet color or finish?"},
    {"id": "Q7", "text": "What budget range are you targeting for your kitchen cabinets?"},
    {"id": "Q8", "text": "Would you like to schedule a design consultation or review designs?"},
    {"id": "Q9", "text": "What are your thoughts about the design proposal we shared?"},
    {"id": "Q10", "text": "Are you comparing quotes from other companies?"},
    {"id": "Q11", "text": "What materials are the other companies offering?"},
    {"id": "Q12", "text": "Would you like help reviewing the competitor quote?"},
    {"id": "Q13", "text": "Are there any concerns about pricing or materials?"},
    {"id": "Q14", "text": "Are you interested in additional features like soft-close drawers or organizers?"},
    {"id": "Q15", "text": "Do you have any concerns about delivery timelines or installation?"},
]

QUESTION_BY_ID: dict[str, str] = {q["id"]: q["text"] for q in CANONICAL_QUESTIONS}
