# Call Intelligence Platform — Master Application Prompt (Vibe Coding / Cursor)

Use this document as the **single source of truth** when building the prototype in Python. Paste sections into your AI assistant or keep this file open as project context.

---

## 0. Security (do this first)

- **Never commit API keys.** Load `OPENAI_API_KEY` from environment variables or a local `.env` (gitignored).
- The provided `Document/Hackathon-2026.docx` contains a plaintext key. **Rotate that key in the OpenAI dashboard** and remove it from any shared documents before submission.

---

## 1. Product vision

Build a **Call Intelligence Platform** prototype that:

1. **Ingests** sales call audio (upload or local folder).
2. **Transcribes** recordings to accurate text (with timestamps when possible).
3. **Analyzes** transcripts with an LLM to produce structured insights: sentiment, agent performance, discovery coverage, keywords, action items, coaching notes.
4. **Presents** results in a **Main Dashboard** (aggregate KPIs) and an **Individual Call Dashboard** (per-call detail, audio + transcript, metrics).

**Pipeline:** `Upload Audio → Transcribe → Analyze → Insights → Dashboard`

**Tech approach (Python, suggested):**

| Layer | Suggested choice | Role |
|--------|------------------|------|
| API / UI | **FastAPI** + simple **HTML/HTMX** or **Streamlit** | Fast prototype; pick one and stay consistent |
| Transcription | **OpenAI** `audio.transcriptions` (e.g. Whisper-class model) or `gpt-4o-transcribe` per current API docs | Speech-to-text |
| Analysis | **OpenAI Chat Completions** / Responses API with **JSON schema** or strict JSON instructions | Structured scores & lists |
| Storage | **SQLite** + optional `uploads/` for audio | Persist calls, transcripts, analysis JSON |

Use **modular packages**, e.g. `transcription/`, `analysis/`, `models/`, `api/` or `app.py` for Streamlit.

---

## 2. Problem & analysis goals (what the AI must answer)

- **Discovery quality:** Did the rep ask the right discovery questions?
- **Talk-time balance:** Customer vs agent speaking time — listening vs dominating.
- **Customer sentiment:** Satisfied, frustrated, disengaged — overall and trends if feasible.
- **Follow-up clarity:** Commitments, next steps, action items.

---

## 3. Hackathon objectives (must demonstrate)

| Objective | Implementation hint |
|-----------|------------------------|
| Transcribe recordings | Batch + per-file job; show progress; handle `.mp3`, `.wav` |
| Conversation quality | LLM: pacing, structure, engagement; optional heuristics from transcript |
| Agent performance | Five 1–10 dimensions (see §5) + overall 0–10 score |
| Sentiment & patterns | Overall label + short rationale; optional segment-level if transcript has timestamps |
| Action items | Bullet list of commitments / next steps with owner if inferable |

---

## 4. Main Dashboard (aggregate)

Display for **all processed calls**:

| Metric | Definition |
|--------|------------|
| **Total calls processed** | Count of completed analyses |
| **Sentiment split** | Count or % of Positive / Neutral / Negative |
| **Average call score** | Mean of per-call **overall scores (0–10)** |
| **Avg. call duration** | Mean audio duration (from file metadata or transcript end time) |
| **Top keywords** | Aggregate frequency or TF-style ranking across all transcripts |
| **Action items total** | Sum of extracted action items across calls |

Allow navigation from a call row/card to the **individual call** view.

---

## 5. Individual Call Dashboard

### 5.1 Call summary & sentiment

- **Call summary:** Purpose, main topics, outcome (short paragraphs).
- **Call sentiment:** **Positive | Neutral | Negative** with one-line justification.

### 5.2 Recording + transcript

- **Audio player** for the original file.
- **Transcript** view; if the API returns **segments with timestamps**, sync highlight or scroll with playback (basic sync is enough for a prototype).

### 5.3 Talk-time analysis

Estimate **agent vs customer** share (percentages). Acceptable methods for prototype:

- LLM estimate from transcript with explicit percentages, **or**
- Diarization if you add a speaker-ID step; otherwise label lines as Agent/Customer in analysis and sum approximate word/time tokens.

Show e.g. **Agent 60% / Customer 40%**.

### 5.4 Overall call score

- Single **0–10** score combining sentiment, agent behavior, and communication quality; store numeric + short rationale.

### 5.5 Agent performance (five dimensions, each 1–10)

| Dimension | Question to score |
|-----------|-------------------|
| **Communication clarity** | Clear, concise, easy to follow? |
| **Politeness** | Respectful, empathetic, professional tone? |
| **Business knowledge** | Strong product/industry answers? |
| **Problem handling** | Objections handled calmly and constructively? |
| **Listening ability** | Space for customer to speak; not dominating? |

### 5.6 Business questionnaire coverage (client library — use exactly)

The product must track which **sales discovery questions** were addressed. Use this **canonical list** (from project documentation; kitchen cabinet sales context):

| ID | Question |
|----|----------|
| Q1 | Are you remodeling the entire kitchen or just replacing cabinets? |
| Q2 | Is this kitchen for your primary home or a rental property? |
| Q3 | What is the approximate size or layout of your kitchen? |
| Q4 | Are you planning to keep the same layout or redesign the kitchen? |
| Q5 | Do you have a preferred cabinet style (Shaker, flat panel, traditional)? |
| Q6 | Do you have a preferred cabinet color or finish? |
| Q7 | What budget range are you targeting for your kitchen cabinets? |
| Q8 | Would you like to schedule a design consultation or review designs? |
| Q9 | What are your thoughts about the design proposal we shared? |
| Q10 | Are you comparing quotes from other companies? |
| Q11 | What materials are the other companies offering? |
| Q12 | Would you like help reviewing the competitor quote? |
| Q13 | Are there any concerns about pricing or materials? |
| Q14 | Are you interested in additional features like soft-close drawers or organizers? |
| Q15 | Do you have any concerns about delivery timelines or installation? |

**UI:** Table: Question ID, topic paraphrase, **Asked?** (Yes/No), optional **evidence** (short quote from transcript).

**Analysis prompt:** For each Q1–Q15, decide if the *intent* was explored (direct question or clear equivalent). Prefer recall over precision for demo; mark **No** if not reasonably covered.

Stages represented: **Discovery + Qualification + Sales + Objection Handling** (inform analysis prompts).

### 5.7 Top keywords (per call)

- Extract 5–15 topical keywords/phrases (e.g. Budget, Cabinet Style, Installation, Delivery Timeline, Warranty).
- Deduplicate; sort by relevance or frequency.

### 5.8 Follow-up action items

- Structured list: e.g. “Send updated quote”, “Share catalog”, “Schedule consultation”.
- Prefer imperative, short items.

### 5.9 AI-generated coaching notes

- **Positive observations** (3–6 bullets).
- **Negative observations** (3–6 bullets), constructive tone.

---

## 6. LLM output contract (strict JSON)

Ask the model to return **one JSON object** per call (validate in code; retry once on parse failure). Example shape (adjust field names in one place in code):

```json
{
  "call_summary": "string",
  "call_sentiment": "Positive | Neutral | Negative",
  "call_sentiment_rationale": "string",
  "overall_call_score": 0,
  "overall_call_score_rationale": "string",
  "talk_time": { "agent_percent": 0, "customer_percent": 0, "method": "llm_estimate" },
  "agent_performance": {
    "communication_clarity": 1,
    "politeness": 1,
    "business_knowledge": 1,
    "problem_handling": 1,
    "listening_ability": 1
  },
  "questionnaire": [
    { "id": "Q1", "asked": true, "evidence": "optional short quote" }
  ],
  "top_keywords": ["string"],
  "action_items": ["string"],
  "positive_observations": ["string"],
  "negative_observations": ["string"]
}
```

Include **Q1–Q15** in `questionnaire` even if `asked` is false.

---

## 7. Local assets (this repository)

- **Documentation:** `Document/Hackathon-2026.docx` (brief + question library; **remove API key from file** after rotating).
- **Sample audio (7 conversations referenced in doc):**
  - `Document/Call-1.mp3`, `Document/Call-2.wav`, `Document/Call 3.wav`, `Document/Call 4.wav`, `Document/Call 5.wav`, `Document/Call 6.wav`, `Document/Call-7.mp3`

**Demo path:** On first run, offer “Import samples from `Document/`” or document a CLI: `python -m app ingest --dir Document/`.

---

## 8. Non-functional requirements

- **Modularity:** Transcription, analysis, and UI are separate; easy to swap Whisper vs cloud STT later.
- **Idempotency:** Re-processing the same file updates the same DB row or version.
- **Errors:** User-visible messages for unsupported formats, API failures, empty transcripts.
- **Hackathon constraints:** If the brief requires **Cursor Auto module**, enable/use it per team rules.

---

## 9. Optional “stretch” features

- Export PDF or CSV of a call report.
- Language detection; non-English disclaimer.
- Simple auth (single shared password) if deploying publicly.

---

## 10. Definition / reference links (from org doc)

- **Definition PPT:** [CP Prompt-X — The AI Vibe Coding Hackathon](https://gamma.app/docs/CP-Prompt-X-The-AI-Vibe-Coding-Hackathon-fbvuafc2us3jw5o?mode=doc)
- **Submission:** Complete the official **CP Prompt-X Project Submission Checklist** form when required.

---

## 11. One-shot implementation prompt (paste into Cursor)

```
You are building a Python Call Intelligence Platform per APPLICATION_PROMPT.md in the repo.

Implement end-to-end: ingest audio from Document/ samples, transcribe with OpenAI, analyze with structured JSON per §6, persist in SQLite, and ship a working dashboard (Streamlit OR FastAPI+templates) with Main Dashboard KPIs and Individual Call pages including audio player, transcript, talk-time %, scores, Q1–Q15 table, keywords, actions, positive/negative notes.

Use OPENAI_API_KEY from environment only. Do not hardcode secrets. Match the questionnaire Q1–Q15 exactly.

After implementation, add a short README section: install, .env, run, and how to process the sample files.
```

---

*End of master prompt.*
