"""
Thin wrapper around the Anthropic SDK.

Provides:
  - A pre-configured ``AsyncAnthropic`` client (singleton).
  - ``call_with_thinking()``  – fires a request with extended thinking enabled
    and returns both the thinking blocks and the final text response.
  - ``call_standard()``       – plain request without thinking (faster / cheaper).
  - Automatic exponential-backoff retry via ``tenacity``.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

import anthropic
import structlog
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from config.settings import settings
from models.schemas import ThinkingBlock

logger = structlog.get_logger(__name__)

# ── Singleton client ───────────────────────────────────────────────────────────
_client: anthropic.AsyncAnthropic | None = None


def get_client() -> anthropic.AsyncAnthropic:
    global _client
    if _client is None:
        _client = anthropic.AsyncAnthropic(
            api_key=settings.anthropic_api_key.get_secret_value()
        )
    return _client


# ── Retry predicate ───────────────────────────────────────────────────────────
_RETRYABLE = (
    anthropic.APITimeoutError,
    anthropic.APIConnectionError,
    anthropic.RateLimitError,
    anthropic.InternalServerError,
)


async def call_with_thinking(
    *,
    node_name: str,
    system: str,
    user_content: str | list[dict[str, Any]],
    extra_messages: list[dict[str, Any]] | None = None,
) -> tuple[ThinkingBlock, str]:
    """
    Call Claude with extended thinking enabled.

    Returns a ``(ThinkingBlock, reply_text)`` tuple.
    The ThinkingBlock captures the model's full reasoning trace so it can
    be stored in the agent state for observability / auditing.
    """
    client = get_client()
    messages: list[dict[str, Any]] = []
    if extra_messages:
        messages.extend(extra_messages)

    if isinstance(user_content, str):
        messages.append({"role": "user", "content": user_content})
    else:
        messages.append({"role": "user", "content": user_content})

    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(settings.max_retries),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(_RETRYABLE),
        reraise=True,
    ):
        with attempt:
            logger.debug("llm_call_start", node=node_name, thinking=True)
            response = await client.messages.create(
                model=settings.claude_model,
                max_tokens=settings.max_tokens,
                thinking={
                    "type": "enabled",
                    "budget_tokens": settings.thinking_budget_tokens,
                },
                system=system,
                messages=messages,
            )

    # ── Extract thinking and text blocks ──────────────────────────────────────
    thinking_text = ""
    reply_text = ""
    for block in response.content:
        if block.type == "thinking":
            thinking_text += block.thinking
        elif block.type == "text":
            reply_text += block.text

    thinking_block = ThinkingBlock(
        budget_tokens=settings.thinking_budget_tokens,
        thinking_text=thinking_text,
        node_name=node_name,
        timestamp=datetime.utcnow(),
    )

    logger.debug(
        "llm_call_complete",
        node=node_name,
        thinking_chars=len(thinking_text),
        reply_chars=len(reply_text),
        input_tokens=response.usage.input_tokens,
        output_tokens=response.usage.output_tokens,
    )
    return thinking_block, reply_text


async def call_standard(
    *,
    node_name: str,
    system: str,
    user_content: str,
) -> str:
    """
    Plain Claude call (no extended thinking).
    Use for cheaper / latency-sensitive steps.
    """
    client = get_client()

    async for attempt in AsyncRetrying(
        stop=stop_after_attempt(settings.max_retries),
        wait=wait_exponential(multiplier=1, min=2, max=30),
        retry=retry_if_exception_type(_RETRYABLE),
        reraise=True,
    ):
        with attempt:
            logger.debug("llm_call_start", node=node_name, thinking=False)
            response = await client.messages.create(
                model=settings.claude_model,
                max_tokens=settings.max_tokens,
                system=system,
                messages=[{"role": "user", "content": user_content}],
            )

    text = "".join(
        block.text for block in response.content if block.type == "text"
    )
    logger.debug("llm_call_complete", node=node_name, reply_chars=len(text))
    return text