"""
Tool: doc_search
─────────────────
Searches the internal knowledge base / documentation index for content
relevant to the user's question.

In production this would call an embedding search (e.g. pgvector, Pinecone,
Weaviate) or a BM25 index.  The stub below returns deterministic fake
results so the rest of the pipeline can be tested without external services.
"""

from __future__ import annotations

import asyncio
import hashlib
from typing import Any

import structlog

from models.schemas import DocSearchResult

logger = structlog.get_logger(__name__)

# ── Stub knowledge base ────────────────────────────────────────────────────────
_KNOWLEDGE_BASE: list[dict[str, Any]] = [
    {
        "doc_id": "KB-001",
        "title": "Getting started with the API",
        "content": "To authenticate, pass your API key in the Authorization header as 'Bearer <key>'. "
                   "All requests must be sent over HTTPS.",
        "url": "https://docs.example.com/api/getting-started",
    },
    {
        "doc_id": "KB-002",
        "title": "Rate limits and quotas",
        "content": "Free tier: 60 requests/minute. Pro tier: 600 requests/minute. "
                   "Exceeding the limit returns HTTP 429.",
        "url": "https://docs.example.com/api/rate-limits",
    },
    {
        "doc_id": "KB-003",
        "title": "Webhooks setup guide",
        "content": "Configure a webhook endpoint in Dashboard → Settings → Webhooks. "
                   "We sign every payload with HMAC-SHA256 using your webhook secret.",
        "url": "https://docs.example.com/webhooks",
    },
    {
        "doc_id": "KB-004",
        "title": "SDK installation",
        "content": "Install our Python SDK: pip install example-sdk. "
                   "Node.js: npm install @example/sdk.",
        "url": "https://docs.example.com/sdks",
    },
    {
        "doc_id": "KB-005",
        "title": "Data export and GDPR",
        "content": "To export your data, go to Settings → Data → Export. "
                   "Exports are delivered as a ZIP within 24 hours.",
        "url": "https://docs.example.com/data/export",
    },
]


async def search_docs(query: str, top_k: int = 3) -> list[DocSearchResult]:
    """
    Retrieve the top-k most relevant documentation snippets for ``query``.

    Replace the body of this function with a real vector / keyword search
    call when integrating with a production knowledge base.
    """
    logger.debug("doc_search_start", query=query[:80], top_k=top_k)

    # Simulate async I/O latency
    await asyncio.sleep(0.05)

    results: list[DocSearchResult] = []
    query_lower = query.lower()

    for doc in _KNOWLEDGE_BASE:
        combined = (doc["title"] + " " + doc["content"]).lower()
        # Naïve keyword overlap score (replace with cosine similarity in prod)
        score = _keyword_overlap(query_lower, combined)
        if score > 0:
            results.append(
                DocSearchResult(
                    doc_id=doc["doc_id"],
                    title=doc["title"],
                    snippet=doc["content"][:200],
                    relevance_score=min(score, 1.0),
                    url=doc.get("url"),
                )
            )

    results.sort(key=lambda r: r.relevance_score, reverse=True)
    top = results[:top_k]

    logger.debug("doc_search_complete", hits=len(top))
    return top


def _keyword_overlap(query: str, doc: str) -> float:
    """Simple keyword overlap ratio (0-1)."""
    q_words = set(query.split())
    d_words = set(doc.split())
    if not q_words:
        return 0.0
    overlap = len(q_words & d_words)
    return overlap / len(q_words)