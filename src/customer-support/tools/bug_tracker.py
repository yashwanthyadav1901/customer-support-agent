"""
Tool: bug_tracker
──────────────────
Creates or looks up bug tickets in the internal issue tracker.

In production this would call the Jira / Linear / GitHub Issues REST API.
The stub below generates deterministic ticket IDs so the pipeline can be
tested end-to-end without external services.
"""

from __future__ import annotations

import asyncio
import hashlib
from uuid import uuid4

import structlog

from config.settings import settings
from models.schemas import BugTicket

logger = structlog.get_logger(__name__)


async def create_bug_ticket(
    *,
    title: str,
    description: str,
    reporter_email: str,
    severity: str = "medium",
    product: str | None = None,
    version: str | None = None,
    error_code: str | None = None,
) -> BugTicket:
    """
    Create a new bug ticket in the issue tracker.

    Returns the created ``BugTicket``.
    """
    logger.info(
        "bug_ticket_create",
        title=title[:80],
        severity=severity,
        reporter=reporter_email,
    )

    # Simulate async HTTP call
    await asyncio.sleep(0.05)

    # In prod: POST to settings.bug_tracker_url with settings.bug_tracker_token
    ticket_id = _deterministic_ticket_id(title + reporter_email)

    body_parts = [f"**Reporter:** {reporter_email}", f"**Description:**\n{description}"]
    if product:
        body_parts.append(f"**Product:** {product}")
    if version:
        body_parts.append(f"**Version:** {version}")
    if error_code:
        body_parts.append(f"**Error code:** {error_code}")

    ticket = BugTicket(
        ticket_id=ticket_id,
        title=title,
        status="open",
        severity=severity,
        url=f"https://tracker.example.com/issues/{ticket_id}",
        created=True,
    )

    logger.info("bug_ticket_created", ticket_id=ticket_id, url=ticket.url)
    return ticket


async def lookup_bug_ticket(ticket_id: str) -> BugTicket | None:
    """
    Fetch an existing ticket by ID.  Returns ``None`` if not found.
    """
    await asyncio.sleep(0.03)
    # Stub – always returns a synthetic ticket for demonstration
    if not ticket_id.startswith("BUG-"):
        return None
    return BugTicket(
        ticket_id=ticket_id,
        title="[Stub] Fetched ticket",
        status="in_progress",
        severity="medium",
        url=f"https://tracker.example.com/issues/{ticket_id}",
        created=False,
    )


# ── Helpers ────────────────────────────────────────────────────────────────────

def _deterministic_ticket_id(seed: str) -> str:
    digest = hashlib.sha1(seed.encode()).hexdigest()[:6].upper()
    return f"BUG-{digest}"