# -*- coding: utf-8 -*-
"""分类子图。

分类 Agent 不只做文本分类：它调用订单/商品事实和确定性规则工具，
最终输出 problem_type / action / ticket_type / policy_ref。
LLM 子节点仍然只负责问题类型、动作和置信度。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

from langgraph.graph import END, START, StateGraph

from app.agents.classification.signals import detect_emotion, detect_wants
from app.agents.classification.spec import (
    detect_address_intent,
    detect_spec_intent,
    extract_address_phrase,
    resolve_target_spec,
)
from app.agents.graph.state import AfterSaleState
from app.agents.problem_classifier import classify_problem
from app.core.config import settings
from app.core.taxonomy import TAXONOMY_VERSION, normalize_action, normalize_problem_type
from app.db.session import SessionLocal
from app.order_ops.query import get_order_snapshot
from app.product_ops import get_products_for_order_items
from app.services.ticket_type_decider import Decision, build_facts_from_snapshot, decide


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


def classify_node(state: AfterSaleState) -> dict[str, Any]:
    text = f"{state.get('description', '')} {state.get('expected_resolution') or ''}".strip()
    problem = classify_problem(state.get("description", ""), state.get("expected_resolution"))
    problem_type = normalize_problem_type(problem.get("problem_type"))
    action = normalize_action(problem.get("action") or detect_wants(text))
    classification = {
        **problem,
        "problem_type": problem_type,
        "action": action,
        "classifier_source": problem.get("source"),
        "taxonomy_version": TAXONOMY_VERSION,
    }
    return {
        "classification": classification,
        "emotion": detect_emotion(text),
    }


def order_node(state: AfterSaleState) -> dict[str, Any]:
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
    db = SessionLocal()
    try:
        snapshot = get_order_snapshot(
            db,
            int(order_id),
            order_item_ids=state.get("order_item_ids"),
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


def products_node(state: AfterSaleState) -> dict[str, Any]:
    snapshot = state.get("order_facts") or {}
    items = snapshot.get("items") or []
    if not items:
        return {"products": []}
    proxies = [
        SimpleNamespace(product_id=item.get("product_id"), sku_id=item.get("sku_id"))
        for item in items
    ]
    db = SessionLocal()
    try:
        products = get_products_for_order_items(db, proxies)
    finally:
        db.close()
    return {"products": [product.as_dict() for product in products]}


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
                        "clarify", "none", 0, False, "需补充换货规格",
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
                    "clarify", "none", 0, False, "需补充收货地址",
                    "请提供新的收货地址，包含省市区、详细地址，最好同时提供收货人和电话。",
                )
        else:
            # 未说明要改规格还是地址，先追问而不是直接转人工
            classification["change_type"] = None
            classification["target_spec"] = None
            classification["target_address"] = None
            decision = Decision(
                "clarify", "none", 0, False, "需补充修改内容",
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
    return {
        "classification": classification,
        "decision": decision.as_dict(),
        "facts_payload": _facts_payload(facts),
    }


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

    graph.add_edge(START, "classify_problem")
    graph.add_edge("classify_problem", "retrieve_order_facts")
    graph.add_edge("retrieve_order_facts", "retrieve_products")
    graph.add_edge("retrieve_products", "decide_ticket_type")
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
