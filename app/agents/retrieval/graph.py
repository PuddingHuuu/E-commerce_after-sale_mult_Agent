# -*- coding: utf-8 -*-
"""知识检索子图（第二阶段检索）。

输入：分类 Agent 聚合结果（含 ticket_type / policy_ref）+ 订单事实 + 商品画像。
输出：政策、标准话术、赔付规则、商品文档和引用。
"""
from __future__ import annotations

import logging
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.clarify import CLARIFY_SCRIPT_ID
from app.agents.graph.state import AfterSaleState
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.knowledge import get_retriever
from app.knowledge.semantic import is_enabled as semantic_enabled
from app.knowledge.semantic import semantic_search

logger = logging.getLogger(__name__)


def _knowledge(state: AfterSaleState) -> dict[str, Any]:
    return dict(state.get("knowledge") or {})


def policy_node(state: AfterSaleState) -> dict[str, Any]:
    classification = state.get("classification") or {}
    retriever = get_retriever()
    primary_ref = classification.get("policy_ref")
    policy = retriever.get_policy(primary_ref)

    option_policies: dict[str, dict[str, Any]] = {}
    proposal = state.get("proposed_actions") or {}
    for option in proposal.get("options") or []:
        ref = str(option.get("policy_ref") or "").strip()
        if not ref or ref == primary_ref or ref in option_policies:
            continue
        doc = retriever.get_policy(ref)
        if doc:
            option_policies[ref] = doc

    knowledge = {**_knowledge(state), "policy": policy}
    if option_policies:
        knowledge["option_policies"] = option_policies
    return {"knowledge": knowledge}


def scripts_node(state: AfterSaleState) -> dict[str, Any]:
    classification = state.get("classification") or {}
    gate = state.get("gate") or {}
    gate_verdict = gate.get("verdict")
    if gate_verdict == "allow":
        gate_verdict = None
    resolution = classification.get("resolution")
    if gate_verdict and resolution is None:
        resolution = TICKET_TYPE_RESOLUTION.get(classification.get("ticket_type") or "")
    retriever = get_retriever()
    if classification.get("ticket_type") == "clarify":
        # 通用澄清固定使用统一模板，避免地址/规格澄清误命中未付款专属话术。
        script = retriever.get_script_by_id(CLARIFY_SCRIPT_ID)
    else:
        script = retriever.get_script(
            classification.get("problem_type"),
            classification.get("ticket_type"),
            resolution=resolution,
            emotion=state.get("emotion"),
            policy_ref=classification.get("policy_ref"),
            gate_verdict=gate_verdict,
        )
    return {
        "knowledge": {
            **_knowledge(state),
            "scripts": [script] if script else [],
        }
    }


def compensation_node(state: AfterSaleState) -> dict[str, Any]:
    classification = state.get("classification") or {}
    rule = get_retriever().get_compensation(
        ticket_type=classification.get("ticket_type"),
        policy_ref=classification.get("policy_ref"),
    )
    return {"knowledge": {**_knowledge(state), "compensation": rule}}


def product_docs_node(state: AfterSaleState) -> dict[str, Any]:
    product_ids = [
        int(product["product_id"])
        for product in (state.get("products") or [])
        if product.get("product_id") is not None
    ]
    docs = get_retriever().get_product_docs(product_ids)
    return {"knowledge": {**_knowledge(state), "product_docs": docs}}


def finalize_node(state: AfterSaleState) -> dict[str, Any]:
    knowledge = _knowledge(state)
    classification = state.get("classification") or {}
    policy = knowledge.get("policy")
    scripts = knowledge.get("scripts") or []
    compensation = knowledge.get("compensation")
    product_ids = [
        int(product["product_id"])
        for product in (state.get("products") or [])
        if product.get("product_id") is not None
    ]

    warnings: list[str] = list(knowledge.get("warnings") or [])
    if classification.get("policy_ref") and not policy:
        warnings.append(f"未找到政策条款：{classification['policy_ref']}")
    if not scripts:
        warnings.append(
            f"未找到场景话术：{classification.get('problem_type')} / {classification.get('ticket_type')}"
        )
    option_policies = knowledge.get("option_policies") or {}
    proposal = state.get("proposed_actions") or {}
    missing_option_refs: list[str] = []
    for option in proposal.get("options") or []:
        ref = str(option.get("policy_ref") or "").strip()
        if ref and ref != classification.get("policy_ref") and ref not in option_policies:
            missing_option_refs.append(ref)
    for ref in dict.fromkeys(missing_option_refs):
        warnings.append(f"未找到方案政策条款：{ref}")

    citations = {
        "policy_ref": classification.get("policy_ref"),
        "policy_path": policy.get("path") if policy else None,
        "script_id": scripts[0].get("script_id") if scripts else None,
        "compensation_rule_id": compensation.get("rule_id") if compensation else None,
        "product_ids": product_ids,
    }
    if option_policies:
        citations["option_policy_refs"] = {
            ref: doc.get("path") for ref, doc in option_policies.items()
        }
    return {"knowledge": {**knowledge, "citations": citations, "warnings": warnings}}


def semantic_fallback_node(state: AfterSaleState) -> dict[str, Any]:
    """语义兜底：精确检索留了 warning 时，用向量检索补位。

    触发条件（同时满足）：
        1. 开关 SEMANTIC_RETRIEVAL_ENABLED 打开（默认关闭）；
        2. 前一步 finalize 记录了 warning（说明精确检索没查到条款/话术）；
        3. 工单里有用户原话。

    结果写入 ``knowledge["semantic"]`` 与 ``citations["semantic_hits"]``，
    并清掉对应的 warning。**不改动** policy/scripts 的结构，避免影响回复 Agent。
    """
    if not semantic_enabled():
        return {}

    knowledge = _knowledge(state)
    warnings: list[str] = list(knowledge.get("warnings") or [])
    if not warnings:
        return {}

    query = (state.get("description") or "").strip()
    if not query:
        return {}

    hits = semantic_search(query, top_k=3, doc_types=("policy", "script"))
    if not hits:
        return {}

    citations = dict(knowledge.get("citations") or {})
    citations["semantic_hits"] = [hit["chunk_id"] for hit in hits]
    logger.info(
        "语义兜底命中 %d 条 ticket=%s top=%s",
        len(hits),
        state.get("ticket_no"),
        hits[0].get("chunk_id"),
    )
    return {
        "knowledge": {
            **knowledge,
            "semantic": hits,
            "citations": citations,
            # 已经用语义补到了依据，剩下没命中的 warning 保留原样
            "warnings": warnings,
        }
    }


def build_knowledge_retrieval_graph():
    graph = StateGraph(AfterSaleState)
    graph.add_node("retrieve_policy", policy_node)
    graph.add_node("retrieve_scripts", scripts_node)
    graph.add_node("retrieve_compensation", compensation_node)
    graph.add_node("retrieve_product_docs", product_docs_node)
    graph.add_node("finalize_retrieval", finalize_node)
    graph.add_node("semantic_fallback", semantic_fallback_node)

    graph.add_edge(START, "retrieve_policy")
    graph.add_edge("retrieve_policy", "retrieve_scripts")
    graph.add_edge("retrieve_scripts", "retrieve_compensation")
    graph.add_edge("retrieve_compensation", "retrieve_product_docs")
    graph.add_edge("retrieve_product_docs", "finalize_retrieval")
    graph.add_edge("finalize_retrieval", "semantic_fallback")
    graph.add_edge("semantic_fallback", END)
    return graph.compile()


__all__ = [
    "build_knowledge_retrieval_graph",
    "policy_node",
    "scripts_node",
    "compensation_node",
    "product_docs_node",
    "finalize_node",
    "semantic_fallback_node",
]
