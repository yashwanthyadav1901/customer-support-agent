"""
Node: bug_track
────────────────
Triggered when ``classify_intent`` assigns ``IntentCategory.BUG_REPORT``.

1. Extracts structured bug metadata from the classification entities.
2. Creates a ticket in the bug tracker.
3. Stores the ticket reference in state so ``draft_reply`` can include it.
"""

from __future__ import annotations

import time

import structlog

from customer_support.agent.state import AgentState
from customer_support.tools.bug_tracker import create_bug_ticket

logger = structlog.get_logger(__name__)


async def bug_track_node(state: AgentState) -> dict:
    """Create a bug ticket and store it in state."""
    node_name = "bug_track"
    t0 = time.perf_counter()

    email = state["email"]
    classification = state["classification"]
    entities = classification.extracted_entities or {}

    log = logger.bind(run_id=str(state.get("run_id")), node=node_name)
    log.info("node_start")

    # Determine severity from simple heuristics on the email body
    severity = _infer_severity(email.body)

    ticket = await create_bug_ticket(
        title=f"[Support] {email.subject[:120]}",
        description=(
            f"Auto-filed from support email.\n\n"
            f"Reporter: {email.from_address}\n\n"
            f"Original message:\n{email.body[:2000]}"
        ),
        reporter_email=email.from_address,
        severity=severity,
        product=entities.get("product"),
        version=entities.get("version"),
        error_code=entities.get("error_code"),
    )

    elapsed = time.perf_counter() - t0
    log.info(
        "node_complete",
        ticket_id=ticket.ticket_id,
        severity=severity,
        elapsed_s=round(elapsed, 4),
    )

    return {
        "bug_ticket": ticket,
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

_HIGH_SEVERITY_KEYWORDS = {
    "down", "outage", "critical", "production", "data loss",
    "security", "breach", "urgent", "emergency", "crash", "broken",
}

_LOW_SEVERITY_KEYWORDS = {
    "minor", "cosmetic", "typo", "enhancement", "feature request",
    "suggestion", "nice to have",
}


def _infer_severity(body: str) -> str:
    body_lower = body.lower()
    if any(kw in body_lower for kw in _HIGH_SEVERITY_KEYWORDS):
        return "high"
    if any(kw in body_lower for kw in _LOW_SEVERITY_KEYWORDS):
        return "low"
    return "medium"