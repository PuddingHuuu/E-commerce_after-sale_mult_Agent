# -*- coding: utf-8 -*-
"""分类子图。

分类 Agent 不只做文本分类：它调用订单/商品事实和确定性规则工具，
最终输出 problem_type / action / ticket_type / policy_ref。
LLM 子节点仍然只负责问题类型、动作和置信度。
"""
from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.classification.signals import detect_emotion, detect_wants
from app.order_ops.spec_matching import (
    detect_address_intent,
    detect_spec_intent,
    extract_address_phrase,
    resolve_target_spec,
)
from app.agents.graph.state import AfterSaleState
from app.agents.graph.timings import timed_node
from app.agents.problem_classifier import INTENTS, classify_problem
from app.core.config import settings
from app.core.taxonomy import TAXONOMY_VERSION, normalize_action, normalize_problem_type
from app.db.session import open_session
from app.order_ops.query import get_order_snapshot
from app.order_ops.scope import build_order_scope_context, resolve_effective_scope
from app.product_ops import get_products_for_order_items
from app.order_ops.policy import Decision, build_facts_from_snapshot, decide

logger = logging.getLogger(__name__)


def _append_error(state: AfterSaleState, message: str) -> list[str]:
    return [*(state.get("errors") or []), message]


def _facts_payload(facts: Any) -> dict[str, Any]:
    return {
        "shipping_status": facts.shipping_status,
        "order_status": facts.order_status,
        "payment_status": facts.payment_status,
        "days_since_sign": facts.days_since_sign,
        "in_warranty": facts.in_warranty,
        "category": facts.category,
        "paid_amount": facts.paid_amount,
        "logistics_stale_days": facts.logistics_stale_days,
        "human_damage": facts.human_damage,
        "damage_severity": facts.damage_severity,
        "has_shipping_insurance": facts.has_shipping_insurance,
        "product_names": facts.product_names,
    }


def _policy_recall_context(query: str) -> tuple[str, list[str]]:
    """分类前语义召回相关条款摘要，失败时静默降级为空。"""
    if not query:
        return "", []
    try:
        from app.knowledge.semantic import format_policy_context, search_policies

        hits = search_policies(query)
        if not hits:
            return "", []
        refs = [hit.ref_id for hit in hits if hit.ref_id]
        return format_policy_context(hits), refs
    except Exception as exc:  # noqa: BLE001
        logger.warning("分类语义召回跳过：%s: %s", type(exc).__name__, exc)
        return "", []


@timed_node("classifier")
def classify_node(state: AfterSaleState) -> dict[str, Any]:
    text = f"{state.get('description', '')} {state.get('expected_resolution') or ''}".strip()
    order_context = build_order_scope_context(state.get("order_facts"))
    policy_context, recalled_refs = _policy_recall_context(text)
    problem = classify_problem(
        state.get("description", ""),
        state.get("expected_resolution"),
        order_context=order_context or None,
        policy_context=policy_context or None,
    )
    problem_type = normalize_problem_type(problem.get("problem_type"))
    intent = str(problem.get("intent") or "")
    if intent not in INTENTS:
        intent = "after_sale" if problem_type != "其他" else "unclear"
    action = normalize_action(problem.get("action") or detect_wants(text))
    if intent in {"gibberish", "unclear"}:
        action = "澄清"
    elif intent in {"unrelated", "abuse"}:
        action = "拒绝"
    elif intent == "complaint":
        action = "咨询"
    elif intent == "human_request":
        action = "咨询"
    classification = {
        **problem,
        "intent": intent,
        "problem_type": problem_type,
        "action": action,
        "classifier_source": problem.get("source"),
        "scope_items": problem.get("scope_items") or [],
        "scope_confidence": problem.get("scope_confidence") or 0.0,
        "scope_conflict": bool(problem.get("scope_conflict")),
        "scope_conflict_kind": problem.get("scope_conflict_kind"),
        "mentioned_products": problem.get("mentioned_products") or [],
        "taxonomy_version": TAXONOMY_VERSION,
    }
    if recalled_refs:
        classification["recalled_policy_refs"] = recalled_refs
    return {
        "classification": classification,
        "emotion": detect_emotion(text),
        "llm_usage": [*(state.get("llm_usage") or []), *(problem.get("llm_usage") or [])],
    }


@timed_node("order_query")
def order_node(state: AfterSaleState) -> dict[str, Any]:
    existing = state.get("order_facts")
    if existing is not None:
        # 运行器已用“工单静态上下文 + 实时订单”合并好事实，避免分类节点重复查库。
        return {"order_facts": existing}
    order_id = state.get("order_id")
    if not order_id:
        return {
            "order_facts": None,
            "errors": _append_error(state, "缺少关联订单"),
            "classification": {
                **state.get("classification", {}),
                "need_human": True,
            },
        }
    db = open_session()
    try:
        snapshot = get_order_snapshot(
            db,
            int(order_id),
            order_item_ids=state.get("order_item_ids"),
            order_item_quantities=state.get("order_item_quantities"),
        )
    finally:
        db.close()
    if snapshot is None:
        return {
            "order_facts": None,
            "errors": _append_error(state, "关联订单不存在"),
            "classification": {
                **state.get("classification", {}),
                "need_human": True,
            },
        }
    return {"order_facts": snapshot}


@timed_node("product_query")
def products_node(state: AfterSaleState) -> dict[str, Any]:
    if "products" in state:
        return {"products": state.get("products") or []}
    snapshot = state.get("order_facts") or {}
    items = snapshot.get("items") or []
    if not items:
        return {"products": []}
    proxies = [
        SimpleNamespace(product_id=item.get("product_id"), sku_id=item.get("sku_id"))
        for item in items
    ]
    db = open_session()
    try:
        products = get_products_for_order_items(db, proxies)
    finally:
        db.close()
    return {"products": [product.as_dict() for product in products]}


@timed_node("policy")
def decision_node(state: AfterSaleState) -> dict[str, Any]:
    classification = dict(state.get("classification") or {})
    snapshot = state.get("order_facts")
    if not snapshot:
        classification.update(
            {
                "ticket_type": "other",
                "policy_ref": "规则未覆盖",
                "need_human": True,
            }
        )
        return {"decision": None, "classification": classification}

    text = f"{state.get('description', '')} {state.get('expected_resolution') or ''}".strip()
    products = state.get("products") or []
    facts = build_facts_from_snapshot(
        snapshot,
        products=products,
        human_damage=classification.get("human_damage"),
        damage_severity=classification.get("damage_severity"),
    )
    action = normalize_action(classification.get("action"))
    decision = decide(classification.get("problem_type", "其他"), facts, action)

    # 已付款未发货的订单修改：AI 从表单提取目标规格/地址，并用商品或订单数据核实。
    # 信息不清晰时追问；规格确实不存在时直接给出结论，不占用平台人工。
    if (
        decision.ticket_type == "order_modify"
        and facts.payment_status == "paid"
        and facts.shipping_status == "unshipped"
    ):
        text = f"{state.get('description', '')} {state.get('expected_resolution') or ''}".strip()
        spec_intent = detect_spec_intent(text, classification.get("target_spec"), action)
        address_intent = detect_address_intent(text, classification.get("target_address"))
        classification["spec_intent"] = spec_intent
        if spec_intent:
            classification["change_type"] = "spec"
            classification["target_address"] = None
            resolved_spec, available_specs = resolve_target_spec(
                text,
                classification.get("target_spec"),
                products,
            )
            classification["available_specs"] = available_specs
            if resolved_spec:
                classification["target_spec"] = resolved_spec
            else:
                classification["target_spec"] = None
                if available_specs:
                    options = "、".join(available_specs[:6])
                    decision = Decision(
                        "clarify", "none", 0, False, "需补充信息",
                        f"请补充希望更换的颜色、尺码或型号；可选规格：{options}。",
                    )
                else:
                    decision = Decision(
                        "reject", "none", 0, False, "订单修改",
                        "该商品暂无可更换的其他规格，本次换货申请无法受理。",
                    )
        elif address_intent:
            classification["change_type"] = "address"
            classification["target_spec"] = None
            target_address = (
                str(classification.get("target_address") or "").strip()
                or extract_address_phrase(text)
                or ""
            )
            if target_address:
                classification["target_address"] = target_address[:500]
            else:
                classification["target_address"] = None
                decision = Decision(
                    "clarify", "none", 0, False, "需补充信息",
                    "请提供新的收货地址，包含省市区、详细地址，最好同时提供收货人和电话。",
                )
        else:
            # 未说明要改规格还是地址，先追问而不是直接转人工
            classification["change_type"] = None
            classification["target_spec"] = None
            classification["target_address"] = None
            decision = Decision(
                "clarify", "none", 0, False, "需补充信息",
                "请说明需要修改的内容：商品规格（颜色/尺码/型号）或收货地址。",
            )

    if decision.ticket_type in {"reject", "clarify", "cancel_order"}:
        # 打回/澄清/未付款取消是确定性安全动作，不因分类歧义强制转人工
        need_human = decision.need_human
    else:
        need_human = decision.need_human or bool(classification.get("need_human"))
    classification.update(
        {
            "ticket_type": decision.ticket_type,
            "policy_ref": decision.policy_ref,
            "need_human": need_human,
            "ticket_type_source": "rules",
        }
    )

    scope_resolution = resolve_effective_scope(
        classification=classification,
        snapshot=snapshot,
        requested_ids=state.get("order_item_ids") or [],
        requested_quantities=state.get("order_item_quantities") or {},
        text=text,
    )
    classification["effective_scope"] = scope_resolution.effective_scope
    classification["scope_source"] = scope_resolution.source
    classification["scope_conflict"] = scope_resolution.conflict
    classification["scope_conflict_kind"] = scope_resolution.kind
    classification["scope_conflict_reason"] = scope_resolution.reason
    classification["mentioned_products"] = scope_resolution.mentioned_products
    if scope_resolution.conflict and scope_resolution.kind == "product":
        decision = Decision(
            "reject",
            "none",
            0,
            False,
            "商品不匹配",
            scope_resolution.reason or "描述中的商品与本次勾选商品不一致，请重新发起工单",
        )
        classification.update(
            {
                "ticket_type": "reject",
                "policy_ref": "商品不匹配",
                "need_human": False,
                "ticket_type_source": "scope_mismatch",
            }
        )
    elif scope_resolution.conflict and decision.ticket_type != "reject":
        decision = Decision(
            "clarify",
            "none",
            0,
            False,
            "需补充信息",
            scope_resolution.reason or "请确认本次要处理的商品范围",
        )
        classification.update(
            {
                "ticket_type": "clarify",
                "policy_ref": "需补充信息",
                "need_human": False,
                "ticket_type_source": "scope_resolution",
            }
        )

    return {
        "classification": classification,
        "decision": decision.as_dict(),
        "facts_payload": _facts_payload(facts),
    }


@timed_node("classification_finalize")
def finalize_node(state: AfterSaleState) -> dict[str, Any]:
    classification = dict(state.get("classification") or {})
    classification.setdefault("ticket_type", "other")
    classification.setdefault("policy_ref", "规则未覆盖")
    classification.setdefault("need_human", True)
    confidence = classification.get("confidence")
    review_required = bool(
        isinstance(confidence, (int, float))
        and confidence < settings.ai_confidence_threshold
    )
    classification["review_required"] = review_required
    classification["review_reason"] = classification.get("reason") if review_required else None
    classification["taxonomy_version"] = TAXONOMY_VERSION
    classification["source"] = "llm+rules"
    return {"classification": classification}


def build_classification_graph():
    graph = StateGraph(AfterSaleState)
    graph.add_node("classify_problem", classify_node)
    graph.add_node("retrieve_order_facts", order_node)
    graph.add_node("retrieve_products", products_node)
    graph.add_node("decide_ticket_type", decision_node)
    graph.add_node("finalize_classification", finalize_node)

    graph.add_edge(START, "retrieve_order_facts")
    graph.add_edge("retrieve_order_facts", "retrieve_products")
    graph.add_edge("retrieve_products", "classify_problem")
    graph.add_edge("classify_problem", "decide_ticket_type")
    graph.add_edge("decide_ticket_type", "finalize_classification")
    graph.add_edge("finalize_classification", END)
    return graph.compile()


__all__ = [
    "build_classification_graph",
    "classify_node",
    "order_node",
    "products_node",
    "decision_node",
    "finalize_node",
]
