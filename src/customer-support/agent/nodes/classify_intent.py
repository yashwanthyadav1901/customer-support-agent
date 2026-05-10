"""
Node: classify_intent
──────────────────────
Uses Claude with **extended thinking** to classify the inbound email into one
of three intents:

  • doc_search    – user needs documentation / how-to guidance
  • bug_report    – user is reporting a reproducible product defect
  • human_review  – ambiguous, sensitive, or high-stakes → escalate

The thinking block is stored verbatim in state so engineers can audit *why*
the model chose a particular intent, which is invaluable for debugging edge
cases and improving the confidence threshold over time.
"""

from __future__ import annotations

import json
import time

import structlog

from agent.llm_client import call_with_thinking
from agent.state import AgentState
from config.settings import settings
from models.schemas import (
    ClassificationResult,
    IntentCategory,
    ThinkingBlock,
)

logger = structlog.get_logger(__name__)

# ── Prompts ────────────────────────────────────────────────────────────────────

SYSTEM_PROMPT = """\
You are an expert customer-support triage agent.
Your task is to classify the intent of inbound support emails.

Available intents:
  - doc_search   : The user needs help understanding how to use a feature,
                   looking for documentation, or asking a "how do I…" question.
  - bug_report   : The user is describing unexpected behaviour, an error, a crash,
                   or something that used to work but no longer does.
  - human_review : The email is ambiguous, emotionally charged, contains a legal /
                   billing dispute, or falls outside the two categories above.

Respond ONLY with a valid JSON object in this exact schema – no prose, no markdown:
{
  "intent": "<doc_search|bug_report|human_review>",
  "confidence": <float 0-1>,
  "reasoning_summary": "<one sentence>",
  "extracted_entities": {
    "product": "<product name if mentioned, else null>",
    "version": "<version if mentioned, else null>",
    "error_code": "<error code if mentioned, else null>"
  }
}
"""


def _build_user_prompt(subject: str, body: str) -> str:
    return (
        f"Subject: {subject}\n\n"
        f"Body:\n{body}\n\n"
        "Classify the intent of this email."
    )


# ── Node ───────────────────────────────────────────────────────────────────────

async def classify_intent_node(state: AgentState) -> dict:
    """
    Classify the inbound email intent using Claude extended thinking.
    Returns a partial state update with the classification result.
    """
    node_name = "classify_intent"
    t0 = time.perf_counter()

    email = state["email"]
    log = logger.bind(run_id=str(state.get("run_id")), node=node_name)
    log.info("node_start", subject=email.subject[:80])

    thinking_block, raw_json = await call_with_thinking(
        node_name=node_name,
        system=SYSTEM_PROMPT,
        user_content=_build_user_prompt(email.subject, email.body),
    )

    classification = _parse_classification(raw_json, thinking_block)

    # ── Route to human review if confidence is too low ─────────────────────────
    if classification.confidence < settings.confidence_threshold:
        log.warning(
            "low_confidence_escalation",
            intent=classification.intent,
            confidence=classification.confidence,
        )
        classification = classification.model_copy(
            update={"intent": IntentCategory.HUMAN_REVIEW}
        )

    elapsed = time.perf_counter() - t0
    log.info(
        "node_complete",
        intent=classification.intent,
        confidence=classification.confidence,
        elapsed_s=round(elapsed, 4),
    )

    traces = state.get("thinking_traces", [])
    traces.append(thinking_block)

    return {
        "classification": classification,
        "thinking_traces": traces,
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def _parse_classification(raw: str, thinking: ThinkingBlock) -> ClassificationResult:
    """
    Parse the JSON reply from Claude into a ``ClassificationResult``.
    Falls back to human_review on any parse error.
    """
    # Strip accidental markdown fences
    clean = raw.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        data = json.loads(clean)
        intent_str = data.get("intent", "human_review")
        try:
            intent = IntentCategory(intent_str)
        except ValueError:
            intent = IntentCategory.HUMAN_REVIEW

        return ClassificationResult(
            intent=intent,
            confidence=float(data.get("confidence", 0.5)),
            reasoning_summary=data.get("reasoning_summary", ""),
            extracted_entities=data.get("extracted_entities", {}),
            thinking=thinking,
        )
    except (json.JSONDecodeError, KeyError, ValueError) as exc:
        logger.error("classification_parse_error", error=str(exc), raw=raw[:200])
        return ClassificationResult(
            intent=IntentCategory.HUMAN_REVIEW,
            confidence=0.0,
            reasoning_summary=f"Parse error – escalating to human review: {exc}",
            thinking=thinking,
        )