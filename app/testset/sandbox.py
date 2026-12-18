"""沙箱完整流程评测：每条用例在独立内存 SQLite 中跑真实 LangGraph 全链路。

主库只读取商品主数据，其余（订单、工单、会话、商家确认、执行单、Agent 轨迹）
全部写入该用例专属的内存库，评测结束即丢弃，不污染任何线上数据。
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
from app.testset.evaluator import score_case

SANDBOX_SHOP_ID = 0
SANDBOX_USER_LOGIN = "testset-sandbox-user"


def _product_snapshot() -> list[dict[str, Any]]:
    """从主库只读复制商品与 SKU 快照，用于沙箱库初始化。"""
    db = SessionLocal()
    try:
        products = db.scalars(select(Product)).all()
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
    candidates = products
    if category:
        matched = [p for p in products if p["category"] == category and p["skus"]]
        if matched:
            candidates = matched
    for product in candidates:
        if product["skus"]:
            return product, product["skus"][0]
    return None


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
        "extra_json": None,
    }


def run_sandbox_case(case: dict[str, Any]) -> dict[str, Any]:
    """在独立沙箱库中运行单条用例的完整 LangGraph 流程。"""
    started = time.perf_counter()
    item = _base_item(case)
    engine = None
    try:
        now = datetime.now()
        products = _product_snapshot()
        picked = _pick_product(products, case.get("category"))
        if picked is None:
            raise RuntimeError("主库没有可用的商品数据，无法构造沙箱订单")
        product, sku = picked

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
                items=[
                    {
                        "product_id": product["id"],
                        "sku_id": sku["sku_id"],
                        "product_name": product["name"],
                        "sku_spec": sku["spec"],
                        "unit_price": sku["price"],
                        "quantity": 1,
                    }
                ],
                receiver_name="沙箱测试",
                receiver_phone="13800000000",
                receiver_province="上海市",
                receiver_city="上海市",
                receiver_district="浦东新区",
                receiver_address="沙箱测试地址 1 号",
                payment_method="wechat",
                **_order_fields(case, now),
            )
            order_item = order.items[0]

            ticket = Ticket(
                ticket_no=f"SBX{uuid4().hex[:12].upper()}",
                customer_id=sandbox_user.id,
                order_id=order.id,
                subject=str(case.get("text") or "")[:60],
                description=str(case.get("text") or ""),
                expected_resolution=None,
                status=TicketStatus.AI_PROCESSING.value,
                priority="normal",
            )
            db.add(ticket)
            db.flush()
            db.add(
                TicketOrderItem(
                    ticket_id=ticket.id,
                    order_item_id=order_item.id,
                    quantity=1,
                )
            )
            order.after_sale_status = "processing"
            db.commit()
            ticket_id = ticket.id
            ticket_no = ticket.ticket_no
            order_id = order.id
            order_item_id = order_item.id
            user_id = sandbox_user.id
        finally:
            db.close()

        state: dict[str, Any] = {
            "ticket_id": ticket_id,
            "ticket_no": ticket_no,
            "order_id": order_id,
            "order_item_ids": [order_item_id],
            "order_item_quantities": {order_item_id: 1},
            "customer_id": user_id,
            "description": str(case.get("text") or ""),
            "expected_resolution": None,
            "graph_version": GRAPH_VERSION,
            "errors": [],
            "retry_count": 0,
        }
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

            pred_problem_type = classification.get("problem_type")
            pred_action = normalize_action(classification.get("action"))
            ticket_type = ticket.ticket_type or decision.get("ticket_type") or classification.get("ticket_type")
            need_human = bool(
                decision.get("need_human")
                or ticket.status in {TicketStatus.WAITING_HUMAN.value, TicketStatus.HUMAN_PROCESSING.value}
            )
            scored = score_case(case, pred_problem_type, pred_action, ticket_type)

            status_ok = ticket.status != TicketStatus.AI_PROCESSING.value
            reply_ok = bool(ticket.ai_reply)
            runs_ok = len(runs) >= 7
            errors_ok = not state_errors
            flow_ok = bool(status_ok and reply_ok and runs_ok and errors_ok)
            checks = {
                "status_finalized": status_ok,
                "reply_present": reply_ok,
                "agent_runs_complete": runs_ok,
                "no_state_errors": errors_ok,
                "verify_passed": bool(verify.get("passed")),
            }

            extra = {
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
                    "order_status": order.order_status,
                    "payment_status": order.payment_status,
                    "shipping_status": order.shipping_status,
                    "after_sale_status": order.after_sale_status,
                    "paid_amount": order.paid_amount,
                    "refund_amount": order.refund_amount,
                },
                "order_phase": final_state.get("order_phase"),
                "gate": final_state.get("gate"),
                "verify": verify,
                "knowledge": {
                    "citations": knowledge.get("citations"),
                    "warnings": list(knowledge.get("warnings") or []),
                    "policy": (knowledge.get("policy") or {}).get("policy_ref")
                    if knowledge.get("policy")
                    else None,
                    "script_id": (knowledge.get("scripts") or [{}])[0].get("script_id")
                    if knowledge.get("scripts")
                    else None,
                },
                "agent_runs": [
                    {
                        "agent_name": run.agent_name,
                        "sequence": run.sequence,
                        "status": run.status,
                        "model_name": run.model_name,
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
                "confidence": classification.get("confidence"),
                "ticket_type": ticket_type,
                "need_human": need_human,
                "policy_ref": decision.get("policy_ref") or classification.get("policy_ref"),
                "reason": decision.get("reason"),
                "problem_ok": scored["problem_ok"],
                "action_ok": scored["action_ok"],
                "passed": bool(scored["passed"] and flow_ok),
                "error": None if errors_ok else "；".join(str(e) for e in state_errors),
                "extra_json": _jsonable(extra),
            })
        finally:
            read_db.close()
    except Exception as exc:  # noqa: BLE001
        item.update({
            "pred_problem_type": None,
            "pred_action": None,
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
