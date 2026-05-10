"""
Node: send_reply
─────────────────
The terminal action node.  Takes the (optionally human-edited) draft reply
and sends it to the customer.

In production this integrates with:
  • SendGrid / Amazon SES / Mailgun for transactional email, or
  • Zendesk / Freshdesk / Intercom to update the support thread.

The stub logs the outbound email and returns a synthetic ``SentEmail``.
"""

from __future__ import annotations

import asyncio
import time
from datetime import datetime
from uuid import uuid4

import structlog

from agent.state import AgentState
from models.schemas import AgentStatus, ReviewDecision, SentEmail

logger = structlog.get_logger(__name__)


async def send_reply_node(state: AgentState) -> dict:
    """
    Send the final reply to the customer and mark the pipeline as complete.
    """
    node_name = "send_reply"
    t0 = time.perf_counter()

    email = state["email"]
    draft = state["draft_reply"]

    log = logger.bind(run_id=str(state.get("run_id")), node=node_name)
    log.info("node_start", to=email.from_address)

    # ── Apply any human edits ──────────────────────────────────────────────────
    final_body = draft.body
    outcome = state.get("human_review_outcome")
    if outcome is not None and outcome.decision == ReviewDecision.EDITED and outcome.edited_body:
        final_body = outcome.edited_body
        log.info("applied_human_edit")

    # ── Send (stub) ────────────────────────────────────────────────────────────
    sent = await _send_email(
        to=email.from_address,
        subject=draft.subject if draft.subject.startswith("Re:") else f"Re: {draft.subject}",
        body=final_body,
        thread_id=email.thread_id,
    )

    elapsed = time.perf_counter() - t0
    log.info(
        "node_complete",
        message_id=sent.message_id,
        elapsed_s=round(elapsed, 4),
    )

    return {
        "sent_email": sent,
        "status": AgentStatus.COMPLETED,
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
    }


# ── Private ────────────────────────────────────────────────────────────────────

async def _send_email(
    *,
    to: str,
    subject: str,
    body: str,
    thread_id: str | None,
) -> SentEmail:
    """
    Stub email sender.  Replace with real SMTP / API call.
    """
    # Simulate network latency
    await asyncio.sleep(0.05)

    message_id = f"<{uuid4()}@support.example.com>"

    # In production:
    # async with httpx.AsyncClient() as client:
    #     resp = await client.post(
    #         "https://api.sendgrid.com/v3/mail/send",
    #         headers={"Authorization": f"Bearer {settings.sendgrid_api_key}"},
    #         json={...},
    #     )
    #     resp.raise_for_status()

    logger.info(
        "email_sent_stub",
        to=to,
        subject=subject,
        message_id=message_id,
        body_preview=body[:80],
    )

    return SentEmail(
        message_id=message_id,
        to_address=to,
        subject=subject,
        sent_at=datetime.utcnow(),
        provider_response={"status": "sent", "stub": True},
    )