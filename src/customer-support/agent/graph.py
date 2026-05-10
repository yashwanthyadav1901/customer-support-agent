"""
graph.py — LangGraph pipeline definition
─────────────────────────────────────────
Assembles all nodes into the directed graph shown in the architecture diagram:

    START
      │
      ▼
  read_email
      │
      ▼
  classify_intent  ──────────────────────────────────────────────┐
      │                                                           │
      ├─(doc_search)──► doc_search ──────────────────────────►   │
      │                                                       │   │
      ├─(bug_report)──► bug_track  ──────────────────────────►   │
      │                                                       │   │
      └─(human_review)─► human_review (pre-draft) ───────────►   │
                                                              │   │
                                                              ▼   ▼
                                                          draft_reply
                                                              │
                              ┌───────────────────────────────┤
                              │                               │
                              ▼ (requires review)             ▼ (high confidence)
                          human_review                    send_reply
                         (post-draft)                         │
                              │                               ▼
                              │                             END
                              ├─(approved/edited)──► send_reply
                              │
                              └─(rejected)──────────────► END

Thinking traces from ``classify_intent`` and ``draft_reply`` are stored in
``AgentState.thinking_traces`` and accessible after the run for auditing.
"""

from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from agent.nodes.bug_track import bug_track_node
from agent.nodes.classify_intent import classify_intent_node
from agent.nodes.doc_search import doc_search_node
from agent.nodes.draft_reply import draft_reply_node, route_after_draft
from agent.nodes.human_review import (
    human_review_node,
    route_after_draft_review,
)
from agent.nodes.read_email import read_email_node
from agent.nodes.send_reply import send_reply_node
from agent.state import AgentState
from models.schemas import IntentCategory


# ── Intent router (after classify_intent) ────────────────────────────────────

def route_by_intent(state: AgentState) -> str:
    """
    Conditional edge: routes to the appropriate specialised node
    based on the classified intent.
    """
    classification = state.get("classification")
    if classification is None:
        return "human_review_pre"

    intent_map = {
        IntentCategory.DOC_SEARCH: "doc_search",
        IntentCategory.BUG_REPORT: "bug_track",
        IntentCategory.HUMAN_REVIEW: "human_review_pre",
    }
    return intent_map.get(classification.intent, "human_review_pre")


# ── Graph builder ─────────────────────────────────────────────────────────────

def build_graph(*, checkpointer: MemorySaver | None = None) -> StateGraph:
    """
    Construct and compile the LangGraph StateGraph.

    Pass a ``checkpointer`` (e.g. ``MemorySaver()``) to enable persistence
    and the human-in-the-loop ``interrupt`` mechanism.

    Returns the compiled graph ready to ``.invoke()`` or ``.stream()``.
    """
    builder = StateGraph(AgentState)

    # ── Register nodes ────────────────────────────────────────────────────────
    builder.add_node("read_email", read_email_node)
    builder.add_node("classify_intent", classify_intent_node)
    builder.add_node("doc_search", doc_search_node)
    builder.add_node("bug_track", bug_track_node)
    # Two separate human-review "instances" share the same function but are
    # registered under different names so the graph can distinguish pre- vs
    # post-draft review in traces and interrupts.
    builder.add_node("human_review_pre", human_review_node)
    builder.add_node("draft_reply", draft_reply_node)
    builder.add_node("human_review_post", human_review_node)
    builder.add_node("send_reply", send_reply_node)

    # ── Entry edge ────────────────────────────────────────────────────────────
    builder.add_edge(START, "read_email")
    builder.add_edge("read_email", "classify_intent")

    # ── Intent routing ────────────────────────────────────────────────────────
    builder.add_conditional_edges(
        "classify_intent",
        route_by_intent,
        {
            "doc_search": "doc_search",
            "bug_track": "bug_track",
            "human_review_pre": "human_review_pre",
        },
    )

    # ── Specialised nodes → draft_reply ──────────────────────────────────────
    builder.add_edge("doc_search", "draft_reply")
    builder.add_edge("bug_track", "draft_reply")
    builder.add_edge("human_review_pre", "draft_reply")

    # ── Draft → conditional send / review ────────────────────────────────────
    builder.add_conditional_edges(
        "draft_reply",
        route_after_draft,
        {
            "send_reply": "send_reply",
            "human_review": "human_review_post",
        },
    )

    # ── Post-draft review → send or end ──────────────────────────────────────
    builder.add_conditional_edges(
        "human_review_post",
        route_after_draft_review,
        {
            "send_reply": "send_reply",
            "__end__": END,
        },
    )

    # ── Terminal edge ─────────────────────────────────────────────────────────
    builder.add_edge("send_reply", END)

    # ── Compile ───────────────────────────────────────────────────────────────
    compile_kwargs: dict = {}
    if checkpointer is not None:
        compile_kwargs["checkpointer"] = checkpointer
        compile_kwargs["interrupt_before"] = ["human_review_pre", "human_review_post"]

    return builder.compile(**compile_kwargs)


# ── Convenience singleton (no persistence) ────────────────────────────────────
graph = build_graph()

# ── Persistence-enabled graph (required for human-in-the-loop) ───────────────
def build_persistent_graph() -> StateGraph:
    """Build the graph with an in-memory checkpointer for HITL support."""
    return build_graph(checkpointer=MemorySaver())