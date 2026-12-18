# -*- coding: utf-8 -*-
"""知识检索子图（第二阶段检索）。

输入：分类 Agent 聚合结果（含 ticket_type / policy_ref）+ 订单事实 + 商品画像。
输出：政策、标准话术、赔付规则、商品文档和引用。
"""
from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.clarify import CLARIFY_SCRIPT_ID
from app.agents.comfort import COMFORT_SCRIPT_ID
from app.agents.graph.state import AfterSaleState
from app.agents.graph.timings import timed_node
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.knowledge import get_retriever


_FIXED_SCRIPT_IDS = {CLARIFY_SCRIPT_ID, COMFORT_SCRIPT_ID}


def _recall_scripts(
    state: AfterSaleState,
    classification: dict[str, Any],
    gate_verdict: str | None,
    resolution: str | None,
):
    """语义召回候选话术，失败或未启用时返回空列表。"""
    query = f"{state.get('description', '')} {state.get('expected_resolution') or ''}".strip()
    if not query:
        return []
    try:
        from app.knowledge.semantic import search_scripts

        return search_scripts(
            query,
            problem_type=classification.get("problem_type"),
            ticket_type=classification.get("ticket_type"),
            gate_verdict=gate_verdict,
            policy_ref=classification.get("policy_ref"),
            resolution=resolution,
            top_k=4,
        )
    except Exception:  # noqa: BLE001
        return []


def _select_fallback_script(
    retriever,
    hits,
    *,
    gate_verdict: str | None,
    resolution: str | None,
):
    for hit in hits:
        script_id = hit.ref_id
        if not script_id or script_id in _FIXED_SCRIPT_IDS:
            continue
        script = retriever.get_script_by_id(script_id)
        if not script:
            continue
        meta = script.get("metadata") or {}
        if str(meta.get("comfort_role") or "").strip():
            continue
        script_gate = str(meta.get("gate_verdict") or "").strip()
        if gate_verdict:
            if script_gate and script_gate not in {gate_verdict, "any", "通用"}:
                continue
        elif script_gate and script_gate not in {"any", "通用"}:
            continue
        script_resolution = str(meta.get("resolution") or "").strip()
        if resolution and script_resolution and script_resolution != resolution:
            continue
        return script, hit
    return None, None


def _related_script_refs(
    retriever,
    hits,
    primary_script_id: str | None,
    gate_verdict: str | None,
) -> list[dict[str, Any]]:
    related: list[dict[str, Any]] = []
    seen = {primary_script_id} if primary_script_id else set()
    for hit in hits:
        script_id = hit.ref_id
        if not script_id or script_id in seen or script_id in _FIXED_SCRIPT_IDS:
            continue
        seen.add(script_id)
        script = retriever.get_script_by_id(script_id)
        if not script:
            continue
        meta = script.get("metadata") or {}
        if str(meta.get("comfort_role") or "").strip():
            continue
        script_gate = str(meta.get("gate_verdict") or "").strip()
        if gate_verdict:
            if script_gate and script_gate not in {gate_verdict, "any", "通用"}:
                continue
        elif script_gate and script_gate not in {"any", "通用"}:
            continue
        related.append(
            {
                "script_id": script_id,
                "title": script.get("title") or "",
                "scene_desc": meta.get("scene_desc") or "",
                "tone": meta.get("tone") or "",
                "policy_ref": meta.get("policy_ref") or "",
            }
        )
        if len(related) >= 2:
            break
    return related


def _knowledge(state: AfterSaleState) -> dict[str, Any]:
    return dict(state.get("knowledge") or {})


@timed_node("retrieve_policy")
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


@timed_node("retrieve_scripts")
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
    comfort_scripts: dict[str, Any] = {}
    knowledge_extra: dict[str, Any] = {}
    if classification.get("ticket_type") == "clarify":
        # 通用澄清固定使用统一模板，避免地址/规格澄清误命中未付款专属话术。
        script = retriever.get_script_by_id(CLARIFY_SCRIPT_ID)
    elif classification.get("ticket_type") == "comfort":
        # 情绪安抚固定使用骨架模板，同时取回情绪/对象片段由确定性渲染器拼装。
        script = retriever.get_script_by_id(COMFORT_SCRIPT_ID)
        comfort_scripts = retriever.get_comfort_scripts()
    else:
        script = retriever.get_script(
            classification.get("problem_type"),
            classification.get("ticket_type"),
            resolution=resolution,
            emotion=state.get("emotion"),
            policy_ref=classification.get("policy_ref"),
            gate_verdict=gate_verdict,
        )
        hits = _recall_scripts(state, classification, gate_verdict, resolution)
        script_fallback: dict[str, Any] | None = None
        if script is None and hits:
            fallback, hit = _select_fallback_script(
                retriever, hits, gate_verdict=gate_verdict, resolution=resolution
            )
            if fallback is not None and hit is not None:
                script = fallback
                script_fallback = {
                    "script_id": script.get("script_id"),
                    "score": round(hit.score, 4),
                }
        related_scripts = _related_script_refs(
            retriever,
            hits,
            script.get("script_id") if script else None,
            gate_verdict,
        )
        if script_fallback:
            knowledge_extra["script_fallback"] = script_fallback
        if related_scripts:
            knowledge_extra["related_scripts"] = related_scripts
    knowledge = {
        **_knowledge(state),
        "scripts": [script] if script else [],
        **knowledge_extra,
    }
    if comfort_scripts:
        knowledge["comfort_scripts"] = comfort_scripts
    return {"knowledge": knowledge}


@timed_node("retrieve_compensation")
def compensation_node(state: AfterSaleState) -> dict[str, Any]:
    classification = state.get("classification") or {}
    rule = get_retriever().get_compensation(
        ticket_type=classification.get("ticket_type"),
        policy_ref=classification.get("policy_ref"),
    )
    return {"knowledge": {**_knowledge(state), "compensation": rule}}


@timed_node("retrieve_product_docs")
def product_docs_node(state: AfterSaleState) -> dict[str, Any]:
    product_ids = [
        int(product["product_id"])
        for product in (state.get("products") or [])
        if product.get("product_id") is not None
    ]
    docs = get_retriever().get_product_docs(product_ids)
    return {"knowledge": {**_knowledge(state), "product_docs": docs}}


@timed_node("finalize_retrieval")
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


def build_knowledge_retrieval_graph():
    graph = StateGraph(AfterSaleState)
    graph.add_node("retrieve_policy", policy_node)
    graph.add_node("retrieve_scripts", scripts_node)
    graph.add_node("retrieve_compensation", compensation_node)
    graph.add_node("retrieve_product_docs", product_docs_node)
    graph.add_node("finalize_retrieval", finalize_node)

    graph.add_edge(START, "retrieve_policy")
    graph.add_edge("retrieve_policy", "retrieve_scripts")
    graph.add_edge("retrieve_scripts", "retrieve_compensation")
    graph.add_edge("retrieve_compensation", "retrieve_product_docs")
    graph.add_edge("retrieve_product_docs", "finalize_retrieval")
    graph.add_edge("finalize_retrieval", END)
    return graph.compile()


__all__ = [
    "build_knowledge_retrieval_graph",
    "policy_node",
    "scripts_node",
    "compensation_node",
    "product_docs_node",
    "finalize_node",
]
