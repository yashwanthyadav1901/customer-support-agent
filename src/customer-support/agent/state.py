"""
Typed state that flows through every node in the LangGraph pipeline.

LangGraph passes this dict between nodes; each node receives the full state
and returns a partial update (only the keys it touched).
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from langgraph.graph import add_messages
from typing_extensions import TypedDict

from models.schemas import (
    AgentStatus,
    BugTicket,
    ClassificationResult,
    DocSearchResult,
    DraftReply,
    HumanReviewOutcome,
    HumanReviewPayload,
    InboundEmail,
    SentEmail,
    ThinkingBlock,
)


class AgentState(TypedDict, total=False):
    """
    Central state object for the customer-support LangGraph.

    Keys marked ``total=False`` are optional — nodes only need to populate
    the keys they produce / consume.
    """

    # ── Input ──────────────────────────────────────────────────────────────────
    run_id: UUID
    email: InboundEmail

    # ── Thinking traces (one entry per LLM call that used extended thinking) ──
    thinking_traces: list[ThinkingBlock]

    # ── Node outputs ──────────────────────────────────────────────────────────
    classification: ClassificationResult
    doc_results: list[DocSearchResult]
    bug_ticket: BugTicket
    draft_reply: DraftReply
    human_review_payload: HumanReviewPayload
    human_review_outcome: HumanReviewOutcome
    sent_email: SentEmail

    # ── Pipeline metadata ──────────────────────────────────────────────────────
    status: AgentStatus
    errors: list[dict[str, Any]]     # Non-fatal errors accumulated along the way
    node_timings: dict[str, float]   # Wall-clock seconds per node (observability)

    # ── LangGraph built-in message accumulator (optional chat history) ─────────
    messages: Annotated[list[Any], add_messages]