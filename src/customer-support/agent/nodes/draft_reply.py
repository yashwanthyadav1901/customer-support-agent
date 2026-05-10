"""
Node: draft_reply
──────────────────
Uses Claude with **extended thinking** to compose a high-quality, personalised
support reply.

Context injected into the prompt varies by intent:
  • doc_search   → top-k documentation snippets
  • bug_report   → bug ticket ID + status
  • human_review → minimal context (the human will finish the reply)

After the draft is produced, the node evaluates its own confidence and sets
``requires_human_review`` accordingly, which the router uses to decide whether
to send immediately or pause for human approval.
"""

from __future__ import annotations

import json
import time

import structlog

from agent.llm_client import call_with_thinking
from agent.state import AgentState
from config.settings import settings
from models.schemas import (
    DraftReply,
    IntentCategory,
    ThinkingBlock,
)

logger = structlog.get_logger(__name__)

# ── System prompt ──────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are a world-class customer-support specialist.
Your goal is to write a clear, concise, empathetic, and technically accurate
reply to the customer's email.

Guidelines:
  - Address the customer by name if available, otherwise "Hi there,"
  - Be professional yet warm — avoid corporate jargon.
  - If referencing documentation, include the exact URL.
  - If a bug ticket was filed, mention the ticket ID so the customer can track it.
  - Keep replies under 300 words unless the question is complex.
  - End with a clear next-step or offer of further help.

Respond ONLY with a valid JSON object — no prose, no markdown fences:
{
  "subject": "<reply subject line>",
  "body": "<full reply body, use \\n for line breaks>",
  "confidence": <float 0-1, your confidence this reply fully addresses the issue>,
  "requires_human_review": <true|false>
}
"""


# ── Node ───────────────────────────────────────────────────────────────────────

async def draft_reply_node(state: AgentState) -> dict:
    """
    Draft a support reply using Claude extended thinking.
    Returns a partial state update containing the draft.
    """
    node_name = "draft_reply"
    t0 = time.perf_counter()

    email = state["email"]
    classification = state["classification"]
    log = logger.bind(run_id=str(state.get("run_id")), node=node_name)
    log.info("node_start", intent=classification.intent)

    user_prompt = _build_user_prompt(state)

    thinking_block, raw_json = await call_with_thinking(
        node_name=node_name,
        system=SYSTEM_PROMPT,
        user_content=user_prompt,
    )

    draft = _parse_draft(raw_json, thinking_block)

    # ── Escalate if confidence is too low ──────────────────────────────────────
    if draft.confidence < settings.confidence_threshold:
        log.warning(
            "draft_low_confidence",
            confidence=draft.confidence,
        )
        draft = draft.model_copy(update={"requires_human_review": True})

    elapsed = time.perf_counter() - t0
    log.info(
        "node_complete",
        confidence=draft.confidence,
        requires_human_review=draft.requires_human_review,
        elapsed_s=round(elapsed, 4),
    )

    traces = state.get("thinking_traces", [])
    traces.append(thinking_block)

    return {
        "draft_reply": draft,
        "thinking_traces": traces,
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
    }


# ── Router: decides next step after draft is ready ────────────────────────────

def route_after_draft(state: AgentState) -> str:
    """
    LangGraph conditional edge: returns the next node name.
      - Low-confidence draft → human_review_post_draft
      - High-confidence draft → send_reply
    """
    draft: DraftReply | None = state.get("draft_reply")
    if draft and draft.requires_human_review:
        return "human_review"
    return "send_reply"


# ── Prompt builder ─────────────────────────────────────────────────────────────

def _build_user_prompt(state: AgentState) -> str:
    email = state["email"]
    classification = state["classification"]
    intent = classification.intent

    # Base context
    parts = [
        f"## Customer Email",
        f"From: {email.from_address}",
        f"Subject: {email.subject}",
        f"",
        email.body,
        f"",
        f"## Classification",
        f"Intent: {intent.value}",
        f"Confidence: {classification.confidence:.0%}",
        f"Summary: {classification.reasoning_summary}",
    ]

    # Intent-specific context
    if intent == IntentCategory.DOC_SEARCH:
        doc_results = state.get("doc_results", [])
        if doc_results:
            parts.append("\n## Relevant Documentation")
            for doc in doc_results:
                parts.append(f"### {doc.title} (score={doc.relevance_score:.2f})")
                parts.append(doc.snippet)
                if doc.url:
                    parts.append(f"URL: {doc.url}")

    elif intent == IntentCategory.BUG_REPORT:
        ticket = state.get("bug_ticket")
        if ticket:
            parts.append("\n## Bug Ticket Filed")
            parts.append(f"Ticket ID: {ticket.ticket_id}")
            parts.append(f"Status: {ticket.status}")
            parts.append(f"URL: {ticket.url}")

    elif intent == IntentCategory.HUMAN_REVIEW:
        parts.append("\n## Note")
        parts.append(
            "This email required human review before classification. "
            "Draft a polite acknowledgement and ask for any missing information."
        )

    parts.append("\n## Task")
    parts.append("Draft a reply to the customer's email using the context above.")

    return "\n".join(parts)


# ── Parser ─────────────────────────────────────────────────────────────────────

def _parse_draft(raw: str, thinking: ThinkingBlock) -> DraftReply:
    clean = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(clean)
        return DraftReply(
            subject=data.get("subject", "Re: your request"),
            body=data.get("body", ""),
            confidence=float(data.get("confidence", 0.5)),
            requires_human_review=bool(data.get("requires_human_review", False)),
            thinking=thinking,
        )
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        logger.error("draft_parse_error", error=str(exc), raw=raw[:200])
        return DraftReply(
            subject="Re: your request",
            body=(
                "Thank you for reaching out. We have received your message and "
                "a member of our team will be in touch shortly."
            ),
            confidence=0.0,
            requires_human_review=True,
            thinking=thinking,
        )