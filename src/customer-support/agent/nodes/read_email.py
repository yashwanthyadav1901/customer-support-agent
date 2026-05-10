"""
Node: read_email
─────────────────
Ingests the inbound email from state (already populated by the caller),
validates it, normalises whitespace, and records the pipeline start time.

In a real deployment this node would pull from an email queue (SQS, Pub/Sub,
IMAP IDLE, etc.).  Here we just validate what was passed in and mark the run
as IN_PROGRESS.
"""

from __future__ import annotations

import time
from uuid import uuid4

import structlog

from agent.state import AgentState
from models.schemas import AgentStatus, InboundEmail

logger = structlog.get_logger(__name__)


async def read_email_node(state: AgentState) -> dict:
    """
    Entry node – validates & normalises the inbound email.

    Returns a partial state update.
    """
    node_name = "read_email"
    t0 = time.perf_counter()

    run_id = state.get("run_id") or uuid4()
    email: InboundEmail | None = state.get("email")

    log = logger.bind(run_id=str(run_id), node=node_name)
    log.info("node_start")

    if email is None:
        raise ValueError("AgentState.email must be set before the graph is invoked.")

    # ── Normalise ──────────────────────────────────────────────────────────────
    normalised = email.model_copy(
        update={
            "subject": email.subject.strip(),
            "body": _clean_body(email.body),
        }
    )

    elapsed = time.perf_counter() - t0
    log.info("node_complete", elapsed_s=round(elapsed, 4))

    return {
        "run_id": run_id,
        "email": normalised,
        "status": AgentStatus.IN_PROGRESS,
        "errors": state.get("errors", []),
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
        "thinking_traces": state.get("thinking_traces", []),
    }


# ── Helpers ────────────────────────────────────────────────────────────────────

def _clean_body(body: str) -> str:
    """
    Strip excessive whitespace and quoted-reply footers from the email body.
    A production version would use a library like ``talon`` or ``email-reply-parser``.
    """
    lines = body.splitlines()
    cleaned: list[str] = []
    for line in lines:
        # Heuristic: stop at common quote markers
        if line.startswith(">") or line.startswith("On ") and "wrote:" in line:
            break
        cleaned.append(line)
    return "\n".join(cleaned).strip()