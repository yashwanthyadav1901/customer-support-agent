"""
Node: human_review
───────────────────
This node has TWO call sites in the graph:

  A) Pre-draft escalation  – when the classifier decides the email is too
     ambiguous or sensitive to handle automatically.

  B) Post-draft review     – when the draft confidence is below threshold,
     a human must approve/edit the reply before it is sent.

In a real system this node would:
  • Write a review task to a work-queue (e.g. Zendesk, Freshdesk, internal UI).
  • Block (or be interrupted by LangGraph's ``interrupt_before``) until an agent
    resolves the task.
  • Return the human's decision back into the graph.

For this implementation we use LangGraph's ``interrupt`` mechanism so the graph
pauses and can be resumed programmatically with a ``HumanReviewOutcome``.
"""

from __future__ import annotations

import time
from uuid import uuid4

import structlog
from langgraph.types import interrupt

from agent.state import AgentState
from models.schemas import (
    AgentStatus,
    HumanReviewOutcome,
    HumanReviewPayload,
    ReviewDecision,
)

logger = structlog.get_logger(__name__)


async def human_review_node(state: AgentState) -> dict:
    """
    Pause the graph and hand off to a human agent.

    Calls ``interrupt()`` which raises ``GraphInterrupt`` inside LangGraph,
    serialises the state, and waits for the graph to be resumed via
    ``graph.invoke(..., config=..., resume=<HumanReviewOutcome>)``.

    If a review outcome is already present in state (i.e. we are resuming
    after the human acted), skip the interrupt and return immediately.
    """
    node_name = "human_review"
    t0 = time.perf_counter()

    log = logger.bind(run_id=str(state.get("run_id")), node=node_name)

    # ── Already resumed by human? ──────────────────────────────────────────────
    existing_outcome: HumanReviewOutcome | None = state.get("human_review_outcome")
    if existing_outcome is not None:
        log.info("node_resume", decision=existing_outcome.decision)
        elapsed = time.perf_counter() - t0
        return {
            "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
        }

    # ── First pass – build payload and interrupt ───────────────────────────────
    classification = state.get("classification")
    draft = state.get("draft_reply")

    reason = _build_reason(state)
    payload = HumanReviewPayload(
        ticket_id=uuid4(),
        reason=reason,
        draft=draft,
        original_email=state.get("email"),
    )

    log.info(
        "node_start",
        reason=reason[:100],
        has_draft=draft is not None,
    )

    # ── Notify the work-queue (stub) ───────────────────────────────────────────
    _dispatch_to_review_queue(payload)

    # ── Interrupt: graph pauses here until resumed with an outcome ─────────────
    # ``interrupt()`` raises GraphInterrupt, so nothing after this line runs
    # on the first pass.  On resume, LangGraph calls this node again with the
    # ``resume`` value injected as the return value of ``interrupt()``.
    outcome_data: dict = interrupt(
        {
            "type": "human_review",
            "ticket_id": str(payload.ticket_id),
            "reason": payload.reason,
            "draft_subject": draft.subject if draft else None,
            "draft_body": draft.body if draft else None,
        }
    )

    # ── Resumed – parse the outcome ────────────────────────────────────────────
    outcome = HumanReviewOutcome(
        decision=ReviewDecision(outcome_data.get("decision", "approved")),
        edited_body=outcome_data.get("edited_body"),
        reviewer_notes=outcome_data.get("reviewer_notes"),
    )

    elapsed = time.perf_counter() - t0
    log.info("node_complete", decision=outcome.decision, elapsed_s=round(elapsed, 4))

    return {
        "human_review_outcome": outcome,
        "status": AgentStatus.IN_PROGRESS,
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
    }


# ── Routing helpers ────────────────────────────────────────────────────────────

def route_after_draft_review(state: AgentState) -> str:
    """
    After human review of a draft, decide whether to send or end.
    Returns the next node name.
    """
    outcome: HumanReviewOutcome | None = state.get("human_review_outcome")
    if outcome is None:
        return "send_reply"  # fallback – shouldn't happen
    if outcome.decision in (ReviewDecision.APPROVED, ReviewDecision.EDITED):
        return "send_reply"
    # Rejected: end without sending
    return "__end__"


# ── Private helpers ────────────────────────────────────────────────────────────

def _build_reason(state: AgentState) -> str:
    cls = state.get("classification")
    draft = state.get("draft_reply")
    if draft is not None:
        return (
            f"Draft reply confidence ({draft.confidence:.0%}) is below threshold. "
            "A human must review before sending."
        )
    if cls is not None:
        return (
            f"Email classified as '{cls.intent.value}' with confidence "
            f"{cls.confidence:.0%}. Manual triage required."
        )
    return "Intent could not be determined. Manual triage required."


def _dispatch_to_review_queue(payload: HumanReviewPayload) -> None:
    """
    Stub: in production, POST payload to Zendesk / Freshdesk / internal API.
    """
    logger.info(
        "review_queue_dispatch",
        ticket_id=str(payload.ticket_id),
        reason=payload.reason[:80],
    )