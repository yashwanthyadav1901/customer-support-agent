"""
Domain models used across the entire agent pipeline.
Using Pydantic v2 for runtime validation and JSON serialisation.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel, Field


# ── Enumerations ───────────────────────────────────────────────────────────────

class IntentCategory(str, Enum):
    """Top-level intent classes the classifier can assign."""
    DOC_SEARCH = "doc_search"        # User needs documentation / how-to help
    BUG_REPORT = "bug_report"        # User is reporting a product bug
    HUMAN_REVIEW = "human_review"    # Ambiguous / sensitive → escalate


class ReviewDecision(str, Enum):
    """Human-in-the-loop decision after reviewing a draft reply."""
    APPROVED = "approved"
    REJECTED = "rejected"
    EDITED = "edited"


class AgentStatus(str, Enum):
    """High-level pipeline status for observability."""
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    AWAITING_HUMAN = "awaiting_human"
    COMPLETED = "completed"
    FAILED = "failed"


# ── Core domain objects ────────────────────────────────────────────────────────

class InboundEmail(BaseModel):
    """Represents an inbound support email."""
    id: UUID = Field(default_factory=uuid4)
    from_address: str
    subject: str
    body: str
    received_at: datetime = Field(default_factory=datetime.utcnow)
    attachments: list[str] = Field(default_factory=list)
    thread_id: str | None = None
    raw_headers: dict[str, str] = Field(default_factory=dict)


class ThinkingBlock(BaseModel):
    """Captured reasoning produced by Claude extended thinking."""
    budget_tokens: int
    thinking_text: str
    node_name: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class ClassificationResult(BaseModel):
    """Output of the Classify Intent node."""
    intent: IntentCategory
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning_summary: str
    extracted_entities: dict[str, Any] = Field(default_factory=dict)
    thinking: ThinkingBlock | None = None


class DocSearchResult(BaseModel):
    """A single document snippet returned by the Doc Search tool."""
    doc_id: str
    title: str
    snippet: str
    relevance_score: float = Field(ge=0.0, le=1.0)
    url: str | None = None


class BugTicket(BaseModel):
    """A bug ticket created or looked up in the tracker."""
    ticket_id: str
    title: str
    status: str
    severity: str
    url: str
    created: bool = False   # True when freshly created


class DraftReply(BaseModel):
    """A reply drafted by the agent."""
    subject: str
    body: str
    confidence: float = Field(ge=0.0, le=1.0)
    requires_human_review: bool = False
    thinking: ThinkingBlock | None = None


class HumanReviewPayload(BaseModel):
    """Data passed to the human-review interface."""
    ticket_id: UUID = Field(default_factory=uuid4)
    reason: str
    draft: DraftReply | None = None
    original_email: InboundEmail | None = None


class HumanReviewOutcome(BaseModel):
    """Result returned after a human reviews a ticket or draft."""
    decision: ReviewDecision
    edited_body: str | None = None
    reviewer_notes: str | None = None
    reviewed_at: datetime = Field(default_factory=datetime.utcnow)


class SentEmail(BaseModel):
    """Confirmation that a reply was dispatched."""
    message_id: str
    to_address: str
    subject: str
    sent_at: datetime = Field(default_factory=datetime.utcnow)
    provider_response: dict[str, Any] = Field(default_factory=dict)