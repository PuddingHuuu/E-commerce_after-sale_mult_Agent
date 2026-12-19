"""沙箱完整流程评测：每条用例在独立内存 SQLite 中跑真实 LangGraph 全链路。

主库只读取商品主数据，其余（订单、工单、会话、商家确认、执行单、Agent 轨迹）
全部写入该用例专属的内存库，评测结束即丢弃，不污染任何线上数据。
入口先经过与真实建单一致的输入门禁与静态上下文构造。
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import uuid4

from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.agents.graph.runner import get_graph
from app.agents.graph.state import GRAPH_VERSION
from app.core.constants import TicketStatus
from app.core.input_gate import check_submission
from app.core.taxonomy import normalize_action
from app.db.base import Base
from app.db.session import SessionLocal, use_session_factory
from app.models import (
    Conversation,
    MerchantConfirmation,
    Order,
    Product,
    ProductSKU,
    Ticket,
    TicketAgentRun,
    TicketExecution,
    TicketOrderItem,
    User,
)
from app.order_ops import create_order
from app.order_ops.context import build_ticket_context, hydrate_ticket_context
from app.testset.evaluator import score_case

SANDBOX_SHOP_ID = 0
SANDBOX_USER_LOGIN = "testset-sandbox-user"
CATEGORY_ALIASES = {"服装": "服饰"}


def _product_snapshot() -> list[dict[str, Any]]:
    """从主库只读复制商品与 SKU 快照，用于沙箱库初始化。"""
    db = SessionLocal()
    try:
        products = db.scalars(select(Product).order_by(Product.id)).all()
        return [
            {
                "id": product.id,
                "name": product.name,
                "category": product.category,
                "brand": product.brand,
                "description": product.description,
                "attributes": product.attributes,
                "warranty_months": product.warranty_months,
                "is_special_category": product.is_special_category,
                "after_sale_note": product.after_sale_note,
                "status": product.status,
                "skus": [
                    {
                        "id": sku.id,
                        "sku_id": sku.sku_id,
                        "spec": sku.spec,
                        "price": sku.price,
                        "status": sku.status,
                    }
                    for sku in product.skus
                ],
            }
            for product in products
        ]
    finally:
        db.close()


def _create_sandbox_engine():
    engine = create_engine(
        "sqlite://",
        poolclass=StaticPool,
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    factory = sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )
    return engine, factory


def _seed_products(db, products: list[dict[str, Any]]) -> None:
    for item in products:
        product = Product(
            id=item["id"],
            name=item["name"],
            category=item["category"],
            brand=item["brand"],
            description=item["description"],
            attributes=item["attributes"],
            warranty_months=item["warranty_months"],
            is_special_category=item["is_special_category"],
            after_sale_note=item["after_sale_note"],
            status=item["status"],
        )
        db.add(product)
        for sku in item["skus"]:
            db.add(
                ProductSKU(
                    id=sku["id"],
                    product_id=item["id"],
                    sku_id=sku["sku_id"],
                    spec=sku["spec"],
                    price=sku["price"],
                    status=sku["status"],
                )
            )
    db.commit()


def _pick_product(
    products: list[dict[str, Any]], category: str | None
) -> tuple[dict[str, Any], dict[str, Any]] | None:
    target = CATEGORY_ALIASES.get(category or "", category)
    if not target:
        return None
    matched = [p for p in products if p["category"] == target and p["skus"]]
    if not matched:
        return None
    return matched[0], matched[0]["skus"][0]


def _case_items_specs(
    case: dict[str, Any],
    products: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    by_id = {int(product["id"]): product for product in products}
    raw = case.get("items")
    if isinstance(raw, list) and raw:
        specs: list[dict[str, Any]] = []
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            product = None
            if entry.get("product_id") is not None:
                product = by_id.get(int(entry["product_id"]))
                if product is None or not product["skus"]:
                    raise RuntimeError(
                        f"测试用例 {case.get('id')} 引用的商品不存在：{entry.get('product_id')}"
                    )
            else:
                picked = _pick_product(products, entry.get("category") or case.get("category"))
                if picked is None:
                    raise RuntimeError(
                        f"测试用例 {case.get('id')} 缺少可匹配商品：{entry.get('category')}"
                    )
                product = picked[0]
            sku = product["skus"][0]
            quantity = max(1, int(entry.get("quantity") or 1))
            selected = int(entry.get("selected_quantity", quantity) or 0)
            specs.append(
                {
                    "product": product,
                    "sku": sku,
                    "category": product["category"],
                    "quantity": quantity,
                    "selected_quantity": max(0, min(selected, quantity)),
                }
            )
        if specs:
            return specs
    picked = _pick_product(products, case.get("category"))
    if picked is None:
        raise RuntimeError(f"测试用例 {case.get('id')} 缺少可匹配商品：{case.get('category')}")
    product, sku = picked
    quantity = max(1, int(case.get("quantity") or 1))
    selected = int(case.get("selected_quantity", quantity) or 0)
    return [
        {
            "product": product,
            "sku": sku,
            "category": product["category"],
            "quantity": quantity,
            "selected_quantity": max(0, min(selected, quantity)),
        }
    ]


def _load_fixture_order(order_no: str) -> dict[str, Any]:
    """从主库只读读取专用测试订单（关联真实订单号与商品快照）。"""
    if not order_no:
        raise RuntimeError("测试用例缺少 fixture_order_no")
    db = SessionLocal()
    try:
        order = db.scalar(select(Order).where(Order.order_no == order_no))
        if order is None:
            raise RuntimeError(
                f"主库缺少测试订单 {order_no}，请重启后端执行 seed 同步测试订单"
            )
        return {
            "order_no": order.order_no,
            "items": [
                {
                    "product_id": int(item.product_id) if item.product_id is not None else None,
                    "sku_id": item.sku_id,
                    "product_name": item.product_name,
                    "sku_spec": item.sku_spec,
                    "unit_price": item.unit_price,
                    "quantity": int(item.quantity or 0),
                }
                for item in (order.items or [])
            ],
        }
    finally:
        db.close()


def _order_fields(case: dict[str, Any], now: datetime) -> dict[str, Any]:
    phase = str(case.get("phase") or "未发货")
    fields: dict[str, Any] = {
        "order_status": "pending_shipment",
        "payment_status": "paid",
        "shipping_status": "unshipped",
    }
    if phase == "未付款":
        fields.update(payment_status="unpaid", order_status="pending_payment")
    elif phase == "未发货":
        pass
    elif phase == "在途":
        fields.update(
            order_status="shipped",
            shipping_status="shipped",
            shipped_at=now - timedelta(days=2),
            logistics_company="顺丰速运",
            tracking_no="SF138000000001",
        )
    elif phase.startswith("签收"):
        match = re.match(r"签收(\d+)天", phase)
        days = int(match.group(1)) if match else 3
        status = "completed" if days > 15 else "received"
        fields.update(
            order_status=status,
            shipping_status="delivered",
            received_at=now - timedelta(days=days),
            shipped_at=now - timedelta(days=days + 2),
            logistics_company="顺丰速运",
            tracking_no="SF138000000001",
        )
    return fields


def _jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    return value


def _base_item(case: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": case.get("id"),
        "suite": case.get("suite") or "golden",
        "issue_ref": case.get("issue_ref"),
        "text": case.get("text"),
        "phase": case.get("phase"),
        "category": case.get("category"),
        "source": case.get("source"),
        "expected_problem_type": case.get("problem_type"),
        "expected_action": case.get("action"),
        "allowed_ticket_types": list(case.get("allowed_ticket_types") or []),
        "allowed_actions": list(case.get("allowed_actions") or []),
        "pred_intent": None,
        "entry_gate": "pass",
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "llm_calls": 0,
        "extra_json": None,
    }


def _entry_rejected_item(case: dict[str, Any], item: dict[str, Any], gate_check, started: float) -> dict[str, Any]:
    scored = score_case(case, None, None, "input_rejected", entry_gate="reject")
    item.update(
        {
            "pred_problem_type": None,
            "pred_action": None,
            "pred_intent": None,
            "entry_gate": "reject",
            "confidence": None,
            "ticket_type": "input_rejected",
            "need_human": False,
            "policy_ref": gate_check.code,
            "reason": gate_check.message,
            "problem_ok": scored["problem_ok"],
            "action_ok": scored["action_ok"],
            "passed": scored["passed"],
            "error": None,
            "extra_json": _jsonable(
                {
                    "entry_gate": "reject",
                    "entry_code": gate_check.code,
                    "entry_message": gate_check.message,
                    "token_usage": {
                        "prompt_tokens": 0,
                        "completion_tokens": 0,
                        "total_tokens": 0,
                        "llm_calls": 0,
                    },
                    "checks": {"entry_gate_reject": scored["passed"]},
                }
            ),
        }
    )
    item["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return item


def run_sandbox_case(case: dict[str, Any]) -> dict[str, Any]:
    """在独立沙箱库中运行单条用例的完整 LangGraph 流程。"""
    started = time.perf_counter()
    item = _base_item(case)
    text = str(case.get("text") or "")
    entry_check = check_submission(text)
    if not entry_check.allowed:
        return _entry_rejected_item(case, item, entry_check, started)

    engine = None
    try:
        now = datetime.now()
        products = _product_snapshot()
        specs = _case_items_specs(case, products)
        fixture = _load_fixture_order(str(case.get("fixture_order_no") or ""))
        fixture_items = {
            int(item["product_id"]): item
            for item in fixture["items"]
            if item.get("product_id") is not None
        }
        resolved: list[tuple[dict[str, Any], dict[str, Any], int, int]] = []
        order_payload: list[dict[str, Any]] = []
        for spec in specs:
            product = spec["product"]
            sku = spec["sku"]
            fixture_item = fixture_items.get(int(product["id"]))
            if fixture_item is None:
                raise RuntimeError(
                    f"测试订单 {fixture['order_no']} 缺少商品 {product['id']} {product['name']}"
                )
            quantity = int(spec["quantity"])
            selected_quantity = int(spec["selected_quantity"])
            resolved.append((product, sku, quantity, selected_quantity))
            order_payload.append(
                {
                    "product_id": product["id"],
                    "sku_id": fixture_item.get("sku_id") or sku["sku_id"],
                    "product_name": fixture_item.get("product_name") or product["name"],
                    "sku_spec": fixture_item.get("sku_spec") or sku["spec"],
                    "unit_price": fixture_item.get("unit_price") or sku["price"],
                    "quantity": quantity,
                }
            )
        extra_fixture_items = set(fixture_items) - {int(spec["product"]["id"]) for spec in specs}
        if extra_fixture_items:
            raise RuntimeError(
                f"测试用例 {case.get('id')} 的 items 与测试订单 {fixture['order_no']} 不一致"
            )

        engine, sandbox_factory = _create_sandbox_engine()
        db = sandbox_factory()
        try:
            _seed_products(db, products)
            sandbox_user = User(
                role="consumer",
                login_name=SANDBOX_USER_LOGIN,
                password_hash="!",
                display_name="测试集沙箱用户",
                status="active",
            )
            db.add(sandbox_user)
            db.flush()

            order = create_order(
                db,
                user_id=sandbox_user.id,
                shop_id=SANDBOX_SHOP_ID,
                items=order_payload,
                receiver_name="沙箱测试",
                receiver_phone="13800000000",
                receiver_province="上海市",
                receiver_city="上海市",
                receiver_district="浦东新区",
                receiver_address="沙箱测试地址 1 号",
                payment_method="wechat",
                buyer_note="testset fixture",
                **_order_fields(case, now),
            )
            order.order_no = fixture["order_no"]
            order.order_source = "testset"

            ticket = Ticket(
                ticket_no=f"SBX{uuid4().hex[:12].upper()}",
                customer_id=sandbox_user.id,
                order_id=order.id,
                subject=text[:60],
                description=text,
                expected_resolution=None,
                status=TicketStatus.AI_PROCESSING.value,
                priority="normal",
            )
            db.add(ticket)
            db.flush()

            selections: list[tuple[int, int]] = []
            for order_item, (_, _, quantity, selected_quantity) in zip(order.items, resolved):
                safe_selected = max(0, min(selected_quantity, quantity))
                if safe_selected > 0:
                    db.add(
                        TicketOrderItem(
                            ticket_id=ticket.id,
                            order_item_id=order_item.id,
                            quantity=safe_selected,
                        )
                    )
                    selections.append((order_item.id, safe_selected))
            if not selections and order.items:
                first = order.items[0]
                first_qty = max(1, int(first.quantity or 1))
                db.add(
                    TicketOrderItem(
                        ticket_id=ticket.id,
                        order_item_id=first.id,
                        quantity=first_qty,
                    )
                )
                selections = [(first.id, first_qty)]

            context = build_ticket_context(db, order, selections)
            ticket.input_context_json = context
            order.after_sale_status = "processing"
            db.commit()

            ticket_id = ticket.id
            ticket_no = ticket.ticket_no
            order_id = order.id
            user_id = sandbox_user.id
            order_item_ids = [item_id for item_id, _ in selections]
            order_item_quantities = {item_id: qty for item_id, qty in selections}
            hydrated = hydrate_ticket_context(context, order)
        finally:
            db.close()

        context_used = hydrated is not None
        state: dict[str, Any] = {
            "ticket_id": ticket_id,
            "ticket_no": ticket_no,
            "order_id": order_id,
            "order_item_ids": order_item_ids,
            "order_item_quantities": order_item_quantities,
            "customer_id": user_id,
            "description": text,
            "expected_resolution": None,
            "graph_version": GRAPH_VERSION,
            "errors": [],
            "retry_count": 0,
            "timings": {},
        }
        if hydrated is not None:
            order_facts, products_state = hydrated
            state["order_facts"] = order_facts
            state["products"] = products_state

        config = {
            "run_name": f"testset-sandbox-{case.get('id')}",
            "tags": ["testset", "sandbox"],
            "metadata": {
                "case_id": case.get("id"),
                "suite": case.get("suite"),
                "phase": case.get("phase"),
            },
            "recursion_limit": 50,
        }
        with use_session_factory(sandbox_factory):
            final_state = get_graph().invoke(state, config=config)

        read_db = sandbox_factory()
        try:
            ticket = read_db.get(Ticket, ticket_id)
            order = read_db.get(Order, order_id)
            runs = read_db.scalars(
                select(TicketAgentRun)
                .where(TicketAgentRun.ticket_id == ticket_id)
                .order_by(TicketAgentRun.sequence)
            ).all()
            confirmation = read_db.scalar(
                select(MerchantConfirmation).where(MerchantConfirmation.ticket_id == ticket_id)
            )
            execution = read_db.scalar(
                select(TicketExecution).where(TicketExecution.ticket_id == ticket_id)
            )
            conversation = read_db.scalar(
                select(Conversation)
                .where(Conversation.customer_id == user_id)
                .order_by(Conversation.id.desc())
            )

            classification = dict(final_state.get("classification") or {})
            decision = dict(final_state.get("decision") or {})
            verify = dict(final_state.get("verify") or {})
            knowledge = dict(final_state.get("knowledge") or {})
            state_errors = list(final_state.get("errors") or [])
            knowledge_policy = knowledge.get("policy") or {}
            knowledge_scripts = knowledge.get("scripts") or []

            pred_problem_type = classification.get("problem_type")
            pred_action = normalize_action(classification.get("action"))
            pred_intent = classification.get("intent")
            ticket_type = ticket.ticket_type or decision.get("ticket_type") or classification.get("ticket_type")
            need_human = bool(
                decision.get("need_human")
                or ticket.status in {TicketStatus.WAITING_HUMAN.value, TicketStatus.HUMAN_PROCESSING.value}
            )
            policy_ref = (
                decision.get("policy_ref")
                or classification.get("policy_ref")
                or knowledge_policy.get("policy_ref")
            )
            script_id = knowledge_scripts[0].get("script_id") if knowledge_scripts else None
            ticket_result = (ticket.ai_result_json or {}).get("ticket_result") or {}
            comfort_options = ticket_result.get("comfort_options")
            selected_quantities = {
                selection.order_item_id: int(selection.quantity or 0)
                for selection in (ticket.item_selections or [])
            }
            order_items = [
                {
                    "id": item.id,
                    "product_id": item.product_id,
                    "sku_id": item.sku_id,
                    "product_name": item.product_name,
                    "sku_spec": item.sku_spec,
                    "unit_price": item.unit_price,
                    "quantity": item.quantity,
                    "pay_amount": item.pay_amount,
                    "selected_quantity": selected_quantities.get(item.id, 0),
                    "refund_quantity": item.refund_quantity,
                    "refund_amount": item.refund_amount,
                }
                for item in (order.items or [])
            ]
            run_prompt_tokens = sum(int(run.prompt_tokens or 0) for run in runs)
            run_completion_tokens = sum(int(run.completion_tokens or 0) for run in runs)
            ai_llm_usage = (ticket.ai_result_json or {}).get("llm_usage") or {}
            llm_calls = int(ai_llm_usage.get("llm_calls") or 0)
            if not llm_calls:
                llm_calls = sum(
                    1
                    for run in runs
                    if int(run.prompt_tokens or 0) or int(run.completion_tokens or 0)
                )
            token_usage = {
                "prompt_tokens": run_prompt_tokens,
                "completion_tokens": run_completion_tokens,
                "total_tokens": run_prompt_tokens + run_completion_tokens,
                "llm_calls": llm_calls,
            }
            if ai_llm_usage.get("calls"):
                token_usage["calls"] = list(ai_llm_usage.get("calls") or [])
                token_usage["llm_usage"] = ai_llm_usage
            persisted_timings = (ticket.ai_result_json or {}).get("timings") or (
                final_state.get("timings") or {}
            )
            scored = score_case(
                case,
                pred_problem_type,
                pred_action,
                ticket_type,
                intent=pred_intent,
                entry_gate="pass",
                policy_ref=policy_ref,
                script_id=script_id,
                options=comfort_options,
                need_human=need_human,
                check_retrieval=True,
                check_options=True,
            )

            status_ok = ticket.status != TicketStatus.AI_PROCESSING.value
            reply_ok = bool(ticket.ai_reply)
            runs_ok = len(runs) >= 7
            errors_ok = not state_errors
            flow_ok = bool(status_ok and reply_ok and runs_ok and errors_ok and context_used)
            checks = {
                "status_finalized": status_ok,
                "reply_present": reply_ok,
                "agent_runs_complete": runs_ok,
                "no_state_errors": errors_ok,
                "verify_passed": bool(verify.get("passed")),
                "ticket_context_used": context_used,
                "intent_ok": bool(scored.get("intent_ok")),
                "policy_ok": bool(scored.get("policy_ok")),
                "script_ok": bool(scored.get("script_ok")),
                "options_ok": bool(scored.get("options_ok")),
                "need_human_ok": bool(scored.get("need_human_ok")),
            }

            extra = {
                "entry_gate": "pass",
                "intent": pred_intent,
                "ticket": {
                    "status": ticket.status,
                    "ticket_type": ticket.ticket_type,
                    "problem_type": ticket.problem_type,
                    "resolution": ticket.resolution,
                    "need_human": need_human,
                    "escalation_reason": ticket.escalation_reason,
                    "ai_reply": ticket.ai_reply,
                    "confidence": ticket.confidence,
                },
                "order": {
                    "id": order.id,
                    "order_no": order.order_no,
                    "order_status": order.order_status,
                    "payment_status": order.payment_status,
                    "shipping_status": order.shipping_status,
                    "after_sale_status": order.after_sale_status,
                    "item_count": order.item_count,
                    "goods_amount": order.goods_amount,
                    "paid_amount": order.paid_amount,
                    "refund_amount": order.refund_amount,
                    "items": order_items,
                },
                "order_phase": final_state.get("order_phase"),
                "gate": final_state.get("gate"),
                "verify": verify,
                "knowledge": {
                    "citations": knowledge.get("citations"),
                    "warnings": list(knowledge.get("warnings") or []),
                    "policy": knowledge_policy.get("policy_ref") if knowledge_policy else None,
                    "script_id": script_id,
                },
                "comfort_options": comfort_options,
                "token_usage": token_usage,
                "timings": persisted_timings,
                "agent_runs": [
                    {
                        "agent_name": run.agent_name,
                        "sequence": run.sequence,
                        "run_round": int(run.run_round or 1),
                        "status": run.status,
                        "model_name": run.model_name,
                        "prompt_tokens": int(run.prompt_tokens or 0),
                        "completion_tokens": int(run.completion_tokens or 0),
                        "duration_ms": run.duration_ms,
                    }
                    for run in runs
                ],
                "merchant_confirmation": (
                    {
                        "status": confirmation.status,
                        "change_type": confirmation.change_type,
                        "requested_spec": confirmation.requested_spec,
                        "requested_address": confirmation.requested_address,
                    }
                    if confirmation is not None
                    else None
                ),
                "conversation": (
                    {
                        "id": conversation.id,
                        "status": conversation.status,
                        "message_count": len(conversation.messages),
                    }
                    if conversation is not None
                    else None
                ),
                "execution": (
                    {
                        "execution_type": execution.execution_type,
                        "status": execution.status,
                        "actual_refund_amount": execution.actual_refund_amount,
                    }
                    if execution is not None
                    else None
                ),
                "state_errors": state_errors,
                "checks": checks,
                "flow_ok": flow_ok,
            }

            item.update({
                "pred_problem_type": pred_problem_type,
                "pred_action": pred_action,
                "pred_intent": pred_intent,
                "entry_gate": "pass",
                "confidence": classification.get("confidence"),
                "ticket_type": ticket_type,
                "need_human": need_human,
                "policy_ref": policy_ref,
                "reason": decision.get("reason"),
                "problem_ok": scored["problem_ok"],
                "action_ok": scored["action_ok"],
                "passed": bool(scored["passed"] and flow_ok),
                "error": None if errors_ok else "；".join(str(e) for e in state_errors),
                "prompt_tokens": run_prompt_tokens,
                "completion_tokens": run_completion_tokens,
                "total_tokens": run_prompt_tokens + run_completion_tokens,
                "llm_calls": llm_calls,
                "extra_json": _jsonable(extra),
            })
        finally:
            read_db.close()
    except Exception as exc:  # noqa: BLE001
        item.update({
            "pred_problem_type": None,
            "pred_action": None,
            "pred_intent": None,
            "entry_gate": None,
            "confidence": None,
            "ticket_type": None,
            "need_human": None,
            "policy_ref": None,
            "reason": None,
            "problem_ok": None,
            "action_ok": None,
            "passed": False,
            "error": f"{type(exc).__name__}: {exc}",
        })
    finally:
        if engine is not None:
            engine.dispose()
    item["duration_ms"] = int((time.perf_counter() - started) * 1000)
    return item


__all__ = ["run_sandbox_case"]
