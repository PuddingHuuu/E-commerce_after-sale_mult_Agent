# -*- coding: utf-8 -*-
"""主图：分类 Agent → 知识检索 Agent → 回复 Agent → 校验 → 落库。"""
from __future__ import annotations

from langgraph.graph import END, START, StateGraph

from app.agents.classification.graph import build_classification_graph
from app.agents.graph.persist import persist_node
from app.agents.graph.state import AfterSaleState
from app.agents.graph.state_gate import (
    gate_reply_node,
    route_after_retrieval,
    state_gate_node,
)
from app.agents.graph.verify import (
    retry_node,
    route_after_retry,
    route_after_verify,
    verify_node,
)
from app.agents.reply.agent import reply_node
from app.agents.retrieval.graph import build_knowledge_retrieval_graph


def build_after_sale_graph():
    graph = StateGraph(AfterSaleState)

    graph.add_node("classification", build_classification_graph())
    graph.add_node("state_gate", state_gate_node)
    graph.add_node("knowledge_retrieval", build_knowledge_retrieval_graph())
    graph.add_node("gate_reply", gate_reply_node)
    graph.add_node("reply", reply_node)
    graph.add_node("verify", verify_node)
    graph.add_node("retry_reply", retry_node)
    graph.add_node("persist", persist_node)

    graph.add_edge(START, "classification")
    graph.add_edge("classification", "state_gate")
    graph.add_edge("state_gate", "knowledge_retrieval")
    graph.add_conditional_edges(
        "knowledge_retrieval",
        route_after_retrieval,
        {
            "reply": "reply",
            "gate_reply": "gate_reply",
        },
    )
    graph.add_edge("gate_reply", "verify")
    graph.add_edge("reply", "verify")
    graph.add_conditional_edges(
        "verify",
        route_after_verify,
        {
            "retry_reply": "retry_reply",
            "persist": "persist",
        },
    )
    graph.add_conditional_edges(
        "retry_reply",
        route_after_retry,
        {
            "reply": "reply",
            "gate_reply": "gate_reply",
        },
    )
    graph.add_edge("persist", END)
    return graph.compile()


__all__ = ["build_after_sale_graph"]
