"""
Tests for the customer support agent nodes and graph routing logic.
Uses pytest-asyncio; no real API calls are made (LLM is mocked).
"""

from __future__ import annotations

from unittest.mock import AsyncMock, patch
from uuid import uuid4

import pytest

from models.schemas import (
    AgentStatus,
    BugTicket,
    ClassificationResult,
    DocSearchResult,
    DraftReply,
    InboundEmail,
    IntentCategory,
    ThinkingBlock,
)
from agent.nodes.read_email import read_email_node, _clean_body
from agent.nodes.classify_intent import _parse_classification
from agent.nodes.draft_reply import route_after_draft, _parse_draft
from agent.nodes.human_review import route_after_draft_review
from agent.graph import route_by_intent
from models.schemas import ReviewDecision, HumanReviewOutcome


# ── Fixtures ───────────────────────────────────────────────────────────────────

@pytest.fixture
def sample_email() -> InboundEmail:
    return InboundEmail(
        from_address="test@example.com",
        subject="How do I reset my password?",
        body="Hi, I forgot my password and cannot log in. Please help.",
    )


@pytest.fixture
def base_state(sample_email) -> dict:
    return {
        "run_id": uuid4(),
        "email": sample_email,
        "errors": [],
        "node_timings": {},
        "thinking_traces": [],
        "messages": [],
    }


@pytest.fixture
def dummy_thinking() -> ThinkingBlock:
    return ThinkingBlock(
        budget_tokens=1000,
        thinking_text="I need to classify this email...",
        node_name="test",
    )


# ── read_email_node ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_read_email_normalises_subject(base_state):
    base_state["email"] = base_state["email"].model_copy(
        update={"subject": "  trailing spaces  "}
    )
    result = await read_email_node(base_state)
    assert result["email"].subject == "trailing spaces"


@pytest.mark.asyncio
async def test_read_email_strips_quoted_reply(base_state):
    base_state["email"] = base_state["email"].model_copy(
        update={"body": "Hello\n\nOn Mon wrote:\n> old message"}
    )
    result = await read_email_node(base_state)
    assert "On Mon wrote:" not in result["email"].body
    assert "> old message" not in result["email"].body


@pytest.mark.asyncio
async def test_read_email_sets_status(base_state):
    result = await read_email_node(base_state)
    assert result["status"] == AgentStatus.IN_PROGRESS


@pytest.mark.asyncio
async def test_read_email_raises_without_email():
    with pytest.raises(ValueError, match="AgentState.email must be set"):
        await read_email_node({"errors": [], "node_timings": {}, "thinking_traces": []})


# ── _clean_body ────────────────────────────────────────────────────────────────

def test_clean_body_removes_quoted_lines():
    body = "Hi there\n\n> This was the old message"
    assert ">" not in _clean_body(body)


# ── classify_intent ────────────────────────────────────────────────────────────

def test_parse_classification_doc_search(dummy_thinking):
    raw = '{"intent": "doc_search", "confidence": 0.92, "reasoning_summary": "How-to question", "extracted_entities": {}}'
    result = _parse_classification(raw, dummy_thinking)
    assert result.intent == IntentCategory.DOC_SEARCH
    assert result.confidence == pytest.approx(0.92)


def test_parse_classification_bug_report(dummy_thinking):
    raw = '{"intent": "bug_report", "confidence": 0.88, "reasoning_summary": "Error report", "extracted_entities": {"error_code": "E500"}}'
    result = _parse_classification(raw, dummy_thinking)
    assert result.intent == IntentCategory.BUG_REPORT
    assert result.extracted_entities["error_code"] == "E500"


def test_parse_classification_fallback_on_bad_json(dummy_thinking):
    result = _parse_classification("NOT JSON", dummy_thinking)
    assert result.intent == IntentCategory.HUMAN_REVIEW
    assert result.confidence == 0.0


def test_parse_classification_strips_markdown_fence(dummy_thinking):
    raw = '```json\n{"intent": "human_review", "confidence": 0.5, "reasoning_summary": "Unclear", "extracted_entities": {}}\n```'
    result = _parse_classification(raw, dummy_thinking)
    assert result.intent == IntentCategory.HUMAN_REVIEW


# ── route_by_intent ────────────────────────────────────────────────────────────

def test_route_doc_search():
    state = {
        "classification": ClassificationResult(
            intent=IntentCategory.DOC_SEARCH,
            confidence=0.9,
            reasoning_summary="docs",
        )
    }
    assert route_by_intent(state) == "doc_search"


def test_route_bug_report():
    state = {
        "classification": ClassificationResult(
            intent=IntentCategory.BUG_REPORT,
            confidence=0.9,
            reasoning_summary="bug",
        )
    }
    assert route_by_intent(state) == "bug_track"


def test_route_human_review():
    state = {
        "classification": ClassificationResult(
            intent=IntentCategory.HUMAN_REVIEW,
            confidence=0.4,
            reasoning_summary="unclear",
        )
    }
    assert route_by_intent(state) == "human_review_pre"


def test_route_no_classification():
    assert route_by_intent({}) == "human_review_pre"


# ── draft_reply helpers ────────────────────────────────────────────────────────

def test_parse_draft_valid(dummy_thinking):
    raw = '{"subject": "Re: help", "body": "Hello, here is the info.", "confidence": 0.85, "requires_human_review": false}'
    draft = _parse_draft(raw, dummy_thinking)
    assert draft.subject == "Re: help"
    assert draft.confidence == pytest.approx(0.85)
    assert not draft.requires_human_review


def test_parse_draft_low_confidence_sets_review(dummy_thinking):
    raw = '{"subject": "Re: x", "body": "...", "confidence": 0.3, "requires_human_review": true}'
    draft = _parse_draft(raw, dummy_thinking)
    assert draft.requires_human_review is True


def test_parse_draft_bad_json_fallback(dummy_thinking):
    draft = _parse_draft("totally invalid", dummy_thinking)
    assert draft.requires_human_review is True
    assert draft.confidence == 0.0


# ── route_after_draft ─────────────────────────────────────────────────────────

def test_route_after_draft_high_confidence():
    state = {
        "draft_reply": DraftReply(
            subject="Re: x",
            body="body",
            confidence=0.9,
            requires_human_review=False,
        )
    }
    assert route_after_draft(state) == "send_reply"


def test_route_after_draft_low_confidence():
    state = {
        "draft_reply": DraftReply(
            subject="Re: x",
            body="body",
            confidence=0.4,
            requires_human_review=True,
        )
    }
    assert route_after_draft(state) == "human_review"


# ── route_after_draft_review ──────────────────────────────────────────────────

def test_route_approved_sends():
    state = {
        "human_review_outcome": HumanReviewOutcome(decision=ReviewDecision.APPROVED)
    }
    assert route_after_draft_review(state) == "send_reply"


def test_route_edited_sends():
    state = {
        "human_review_outcome": HumanReviewOutcome(
            decision=ReviewDecision.EDITED,
            edited_body="Updated body",
        )
    }
    assert route_after_draft_review(state) == "send_reply"


def test_route_rejected_ends():
    state = {
        "human_review_outcome": HumanReviewOutcome(decision=ReviewDecision.REJECTED)
    }
    assert route_after_draft_review(state) == "__end__"