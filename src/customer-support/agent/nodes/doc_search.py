"""
Node: doc_search
─────────────────
Triggered when ``classify_intent`` assigns ``IntentCategory.DOC_SEARCH``.

1. Builds a search query from the email subject + body.
2. Calls the doc search tool to retrieve relevant documentation snippets.
3. Stores results in state so ``draft_reply`` can use them as context.
"""

from __future__ import annotations

import time

import structlog

from agent.state import AgentState
from tools.search import search_docs

logger = structlog.get_logger(__name__)


async def doc_search_node(state: AgentState) -> dict:
    """Search the knowledge base and store top-k results in state."""
    node_name = "doc_search"
    t0 = time.perf_counter()

    email = state["email"]
    log = logger.bind(run_id=str(state.get("run_id")), node=node_name)
    log.info("node_start")

    # Combine subject + first 500 chars of body for the query
    query = f"{email.subject} {email.body[:500]}"
    doc_results = await search_docs(query, top_k=3)

    elapsed = time.perf_counter() - t0
    log.info("node_complete", results=len(doc_results), elapsed_s=round(elapsed, 4))

    return {
        "doc_results": doc_results,
        "node_timings": {**state.get("node_timings", {}), node_name: elapsed},
    }