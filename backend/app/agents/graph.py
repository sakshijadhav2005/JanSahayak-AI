"""LangGraph workflow (guide section 9).

    classify ──► route ─┬─► retrieve_evidence ──► compose (verify inside) ──► END
                        ├─► reviewed_checklist ──► END   (documents/steps for a known scheme;
                        │          └─ none published ──► retrieve_evidence)
                        └─► eligibility_assessment ──► compose_eligibility ──► END

Nodes are plain functions over typed state. Dependencies (DB session, retriever,
optional LLM) are passed per request through `config["configurable"]["deps"]`,
so the LLM never gets direct database access.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from typing import Any

from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from app.agents.nodes.checklist import after_checklist, checklist_node
from app.agents.nodes.classify import classify_node, route_by_intent
from app.agents.nodes.compose import compose_eligibility_node, compose_node
from app.agents.nodes.eligibility import eligibility_node
from app.agents.nodes.retrieve import retrieve_node
from app.agents.state import JanSahayakState

MAX_STEPS = 10  # recursion limit: the graph is acyclic, so this only guards against future loops


@dataclass
class Deps:
    db: Session
    retriever: Any
    llm: Any | None
    today: date
    top_k: int = 6


@lru_cache
def build_graph():
    g = StateGraph(JanSahayakState)
    g.add_node("classify", classify_node)
    g.add_node("retrieve_evidence", retrieve_node)
    g.add_node("compose", compose_node)
    g.add_node("eligibility_assessment", eligibility_node)
    g.add_node("reviewed_checklist", checklist_node)
    g.add_node("compose_eligibility", compose_eligibility_node)

    g.add_edge(START, "classify")
    g.add_conditional_edges(
        "classify", route_by_intent, {"retrieve_evidence": "retrieve_evidence",
                                      "eligibility_assessment": "eligibility_assessment",
                                      "reviewed_checklist": "reviewed_checklist"}
    )
    g.add_conditional_edges("reviewed_checklist", after_checklist,
                            {"done": END, "retrieve_evidence": "retrieve_evidence"})
    g.add_edge("retrieve_evidence", "compose")
    g.add_edge("compose", END)
    g.add_edge("eligibility_assessment", "compose_eligibility")
    g.add_edge("compose_eligibility", END)
    return g.compile()


def run(inputs: JanSahayakState, deps: Deps) -> JanSahayakState:
    return build_graph().invoke(inputs, config={"configurable": {"deps": deps}, "recursion_limit": MAX_STEPS})
