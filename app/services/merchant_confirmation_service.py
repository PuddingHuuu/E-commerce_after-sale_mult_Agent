# -*- coding: utf-8 -*-
"""未发货换货/改规格的商家确认服务。"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import TicketStatus
from app.execution.safety import make_plan_hash
from app.execution.state import ExecutionStatus, ExecutionType
from app.models import (
    Merchant,
    MerchantConfirmation,
    Order,
    OrderItem,
    ProductSKU,
    Ticket,
    TicketExecution,
)
from app.services.conversation_service import transfer_ticket_to_human

logger = logging.getLogger(__name__)


CONFIRMATION_PENDING = "pending"
CONFIRMATION_ACCEPTED = "accepted"
CONFIRMATION_REJECTED = "rejected"
CONFIRMATION_CANCELLED = "cancelled"
CONFIRMATION_EXPIRED = "expired"

CONFIRMATION_STATUSES = {
    CONFIRMATION_PENDING,
    CONFIRMATION_ACCEPTED,
    CONFIRMATION_REJECTED,
    CONFIRMATION_CANCELLED,
    CONFIRMATION_EXPIRED,
}

CONFIRMATION_EXPIRE_HOURS = 48

# 工单仍占用订单售后流程的状态
_ACTIVE_TICKET_STATUSES = {
    TicketStatus.AI_PROCESSING.value,
    TicketStatus.AWAITING_CLARIFICATION.value,
    TicketStatus.AWAITING_FEEDBACK.value,
    TicketStatus.WAITING_HUMAN.value,
    TicketStatus.HUMAN_PROCESSING.value,
    TicketStatus.WAITING_MERCHANT.value,
    TicketStatus.EXECUTING.value,
}


def _item_for_ticket(ticket: Ticket, order: Order) -> OrderItem | None:
    """商家确认只支持单件商品；多商品请求在派发阶段已转人工。"""
    items = list(ticket.selected_items or [])
    if items:
        return items[0] if len(items) == 1 else None
    order_items = list(order.items or [])
    return order_items[0] if len(order_items) == 1 else None


def _money(value: Any) -> Decimal:
    return Decimal(str(value or 0))


def _normalize_spec(value: str | None) -> str:
    return "".join(str(value or "").split()).casefold()


_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)")


def _mask_pii(text: str | None) -> str | None:
    """商家端不需要完整手机号，买家备注做基础脱敏。"""
    if not text:
        return text
    return _PHONE_RE.sub(r"\1****\3", text)


def _match_product_sku(db: Session, item: OrderItem, spec: str) -> ProductSKU | None:
    if item.product_id is None:
        return None
    target = _normalize_spec(spec)
    if not target:
        return None
    skus = db.scalars(
        select(ProductSKU).where(
            ProductSKU.product_id == item.product_id,
            ProductSKU.status == "active",
        )
    ).all()
    for sku in skus:
        if _normalize_spec(sku.spec) == target:
            return sku
    return None


def _refresh_order_after_sale_status(db: Session, order: Order) -> None:
    """按订单下所有工单重算售后状态：进行中 > 已拒绝 > 已完成。"""
    tickets = db.scalars(select(Ticket).where(Ticket.order_id == order.id)).all()
    if any(ticket.status in _ACTIVE_TICKET_STATUSES for ticket in tickets):
        order.after_sale_status = "processing"
    elif any(ticket.resolution == "rejected" for ticket in tickets):
        order.after_sale_status = "rejected"
    elif any(ticket.status == TicketStatus.RESOLVED.value for ticket in tickets):
        order.after_sale_status = "completed"
    else:
        order.after_sale_status = "none"


def _transfer_after_expiry(db: Session, ticket: Ticket, reason: str) -> None:
    ticket.ai_reply = "商家未在约定时限内确认本次修改请求，已转平台人工客服继续处理。"
    try:
        transfer_ticket_to_human(db, ticket, reason)
    except Exception:  # noqa: BLE001
        logger.exception("商家确认超时转人工失败 ticket=%s", ticket.id)
        ticket.status = TicketStatus.WAITING_HUMAN.value
        ticket.escalation_reason = reason[:500]
        ticket.updated_at = datetime.now()


def _expire_one(db: Session, confirmation: MerchantConfirmation, now: datetime) -> None:
    confirmation.status = CONFIRMATION_EXPIRED
    ticket = db.get(Ticket, confirmation.ticket_id)
    if ticket is None:
        return
    if ticket.status == TicketStatus.WAITING_MERCHANT.value:
        _transfer_after_expiry(db, ticket, "商家确认超时，已转平台人工处理")
        if ticket.order is not None:
            ticket.order.after_sale_status = "processing"


def expire_due_confirmations(
    db: Session,
    *,
    merchant_id: int | None = None,
    customer_id: int | None = None,
    ticket_id: int | None = None,
    confirmation_id: int | None = None,
) -> int:
    """懒过期：读取相关请求时把已超时的 pending 请求转人工。

    平台没有后台定时任务，因此在商家列表、买家详情/列表和商家操作前调用。
    """
    now = datetime.now()
    stmt = select(MerchantConfirmation).where(
        MerchantConfirmation.status == CONFIRMATION_PENDING,
        MerchantConfirmation.expires_at.is_not(None),
        MerchantConfirmation.expires_at < now,
    )
    if confirmation_id is not None:
        stmt = stmt.where(MerchantConfirmation.id == confirmation_id)
    if merchant_id is not None:
        stmt = stmt.where(MerchantConfirmation.merchant_id == merchant_id)
    if ticket_id is not None:
        stmt = stmt.where(MerchantConfirmation.ticket_id == ticket_id)
    if customer_id is not None:
        stmt = stmt.join(Ticket, Ticket.id == MerchantConfirmation.ticket_id).where(
            Ticket.customer_id == customer_id
        )

    due = db.scalars(stmt).all()
    for confirmation in due:
        _expire_one(db, confirmation, now)
    if due:
        db.commit()
    return len(due)


def _available_specs(db: Session, item: OrderItem | None) -> list[dict[str, Any]]:
    if item is None or item.product_id is None:
        return []
    skus = db.scalars(
        select(ProductSKU)
        .where(ProductSKU.product_id == item.product_id, ProductSKU.status == "active")
        .order_by(ProductSKU.id)
    ).all()
    return [
        {"sku_id": sku.sku_id, "spec": sku.spec, "price": str(sku.price)}
        for sku in skus
        if sku.spec
    ]


def confirmation_to_dict(
    db: Session,
    confirmation: MerchantConfirmation,
) -> dict[str, Any]:
    ticket = db.get(Ticket, confirmation.ticket_id)
    order = db.get(Order, ticket.order_id) if ticket else None
    item = db.get(OrderItem, confirmation.order_item_id) if confirmation.order_item_id else None
    return {
        "id": confirmation.id,
        "ticket_id": confirmation.ticket_id,
        "order_no": order.order_no if order else None,
        "product_name": item.product_name if item else None,
        "quantity": item.quantity if item else None,
        "change_type": confirmation.change_type,
        "current_spec": confirmation.current_spec,
        "current_price": str(item.unit_price) if item else None,
        "requested_spec": confirmation.requested_spec,
        "accepted_spec": confirmation.accepted_spec,
        "current_address": confirmation.current_address,
        "requested_address": confirmation.requested_address,
        "accepted_address": confirmation.accepted_address,
        "status": confirmation.status,
        "buyer_note": _mask_pii(confirmation.buyer_note),
        "merchant_note": confirmation.merchant_note,
        "expires_at": confirmation.expires_at,
        "responded_at": confirmation.responded_at,
        "created_at": confirmation.created_at,
        "available_specs": _available_specs(db, item),
    }


def create_confirmation_for_ticket(
    db: Session,
    ticket: Ticket,
    order: Order,
) -> MerchantConfirmation:
    """为未发货换货/改规格创建商家确认请求。"""
    existing = db.scalar(
        select(MerchantConfirmation).where(MerchantConfirmation.ticket_id == ticket.id)
    )
    if existing is not None:
        return existing

    item = _item_for_ticket(ticket, order)
    if item is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="订单没有可修改的商品项")
    if item.order_id != order.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="商品项不属于该订单")

    now = datetime.now()
    confirmation = MerchantConfirmation(
        ticket_id=ticket.id,
        merchant_id=order.shop_id,
        order_item_id=item.id,
        change_type="spec",
        current_spec=item.sku_spec,
        requested_spec=ticket.target_spec,
        status=CONFIRMATION_PENDING,
        buyer_note=ticket.description[:1000],
        expires_at=now + timedelta(hours=CONFIRMATION_EXPIRE_HOURS),
    )
    db.add(confirmation)

    ticket.merchant_confirmation = confirmation
    ticket.status = TicketStatus.WAITING_MERCHANT.value
    ticket.updated_at = now
    order.after_sale_status = "processing"
    db.flush()
    return confirmation


def _current_receiver_text(order: Order) -> str:
    address = "".join(
        part for part in (
            order.receiver_province,
            order.receiver_city,
            order.receiver_district,
            order.receiver_address,
        )
        if part
    )
    return f"{order.receiver_name} {order.receiver_phone} {address}".strip()


def create_address_confirmation_for_ticket(
    db: Session,
    ticket: Ticket,
    order: Order,
    requested_address: str,
) -> MerchantConfirmation:
    """为未发货订单的收货地址修改创建商家确认请求。"""
    existing = db.scalar(
        select(MerchantConfirmation).where(MerchantConfirmation.ticket_id == ticket.id)
    )
    if existing is not None:
        return existing

    now = datetime.now()
    confirmation = MerchantConfirmation(
        ticket_id=ticket.id,
        merchant_id=order.shop_id,
        order_item_id=None,
        change_type="address",
        current_address=_current_receiver_text(order)[:500],
        requested_address=requested_address.strip()[:500],
        status=CONFIRMATION_PENDING,
        buyer_note=ticket.description[:1000],
        expires_at=now + timedelta(hours=CONFIRMATION_EXPIRE_HOURS),
    )
    db.add(confirmation)

    ticket.merchant_confirmation = confirmation
    ticket.status = TicketStatus.WAITING_MERCHANT.value
    ticket.updated_at = now
    order.after_sale_status = "processing"
    db.flush()
    return confirmation


def list_merchant_confirmations(
    db: Session,
    merchant: Merchant,
    *,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    value = (status_filter or "").strip()
    if value and value != "all" and value not in CONFIRMATION_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法的确认状态")

    expire_due_confirmations(db, merchant_id=merchant.id)

    stmt = select(MerchantConfirmation).where(MerchantConfirmation.merchant_id == merchant.id)
    if value and value != "all":
        stmt = stmt.where(MerchantConfirmation.status == value)
    confirmations = db.scalars(
        stmt.order_by(MerchantConfirmation.created_at.desc()).limit(100)
    ).all()
    return [confirmation_to_dict(db, item) for item in confirmations]


def _load_pending(
    db: Session,
    confirmation_id: int,
    merchant: Merchant,
) -> tuple[MerchantConfirmation, Ticket, Order]:
    expire_due_confirmations(db, confirmation_id=confirmation_id)

    confirmation = db.get(MerchantConfirmation, confirmation_id)
    if confirmation is None or confirmation.merchant_id != merchant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="确认请求不存在")
    if confirmation.status != CONFIRMATION_PENDING:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="确认请求已处理")

    ticket = db.get(Ticket, confirmation.ticket_id)
    order = db.get(Order, ticket.order_id) if ticket else None
    if ticket is None or order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="关联工单或订单不存在")
    if ticket.status != TicketStatus.WAITING_MERCHANT.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="工单已不在等待商家确认状态")
    if order.shop_id != merchant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="确认请求不存在")
    return confirmation, ticket, order


def _record_order_modify_execution(
    db: Session,
    ticket: Ticket,
    *,
    plan: dict[str, Any],
    item_ids: list[int],
    merchant: Merchant,
    accept_note: str,
    apply_note: str,
    now: datetime,
) -> None:
    existing = db.scalar(select(TicketExecution).where(TicketExecution.ticket_id == ticket.id))
    if existing is not None:
        return

    execution = TicketExecution(
        ticket_id=ticket.id,
        execution_type=ExecutionType.ORDER_MODIFY.value,
        status=ExecutionStatus.COMPLETED.value,
        plan_hash=make_plan_hash(plan, item_ids),
        selected_item_ids=item_ids or None,
        requested_at=now,
        audit_history=[
            {
                "action": "merchant_accept",
                "actor": f"merchant:{merchant.id}",
                "result": "success",
                "note": accept_note,
                "at": now.isoformat(timespec="seconds"),
            },
            {
                "action": "apply_order_modify",
                "actor": "system",
                "result": "success",
                "note": apply_note,
                "at": now.isoformat(timespec="seconds"),
            },
        ],
    )
    db.add(execution)


def _cancel_due_to_state_change(
    db: Session,
    confirmation: MerchantConfirmation,
    ticket: Ticket,
    order: Order,
    now: datetime,
) -> None:
    reason = "订单状态已变化，无法修改订单信息，已转平台人工处理"
    confirmation.status = CONFIRMATION_CANCELLED
    confirmation.merchant_note = reason
    confirmation.responded_at = now
    ticket.ai_reply = "订单已进入发货或其他状态，无法再修改订单信息，已转平台人工客服处理。"
    try:
        transfer_ticket_to_human(db, ticket, reason)
    except Exception:  # noqa: BLE001
        logger.exception("订单状态变化后转人工失败 ticket=%s", ticket.id)
        ticket.status = TicketStatus.WAITING_HUMAN.value
        ticket.escalation_reason = reason[:500]
        ticket.updated_at = now
    order.after_sale_status = "processing"
    db.commit()


def accept_confirmation(
    db: Session,
    confirmation_id: int,
    merchant: Merchant,
    *,
    accepted_spec: str | None,
    accepted_address: str | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    confirmation, ticket, order = _load_pending(db, confirmation_id, merchant)
    now = datetime.now()

    if not (
        order.order_status == "pending_shipment"
        and order.payment_status == "paid"
        and order.shipping_status == "unshipped"
    ):
        _cancel_due_to_state_change(db, confirmation, ticket, order, now)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="订单状态已变化，无法修改订单信息，已转平台人工处理",
        )

    if confirmation.change_type == "address":
        address = (accepted_address or confirmation.requested_address or "").strip()
        if not address:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写新的收货地址")

        old_address = confirmation.current_address
        order.receiver_address = address[:255]
        order.updated_at = now
        _record_order_modify_execution(
            db,
            ticket,
            plan={
                "action": "order_modify",
                "resolution": "closed",
                "change_type": "address",
                "from_address": old_address,
                "to_address": address,
            },
            item_ids=[],
            merchant=merchant,
            accept_note=f"商家确认修改收货地址：{old_address or '原地址'} → {address}",
            apply_note="未发货订单修改收货地址",
            now=now,
        )

        confirmation.status = CONFIRMATION_ACCEPTED
        confirmation.accepted_address = address[:500]
        confirmation.merchant_note = note
        confirmation.responded_at = now

        ticket.status = TicketStatus.RESOLVED.value
        ticket.resolution = "closed"
        ticket.resolved_at = now
        ticket.updated_at = now
        ticket.escalation_reason = None
        ticket.ai_reply = f"商家已确认修改收货地址，订单将按新地址发货：{address}。"
        data = dict(ticket.ai_result_json or {})
        data["merchant_confirmation"] = {
            "id": confirmation.id,
            "status": confirmation.status,
            "change_type": confirmation.change_type,
            "current_address": confirmation.current_address,
            "requested_address": confirmation.requested_address,
            "accepted_address": confirmation.accepted_address,
        }
        data["order_update"] = {
            "applied": True,
            "action": "order_modify",
            "change_type": "address",
            "from_address": old_address,
            "to_address": address,
        }
        ticket.ai_result_json = data

        _refresh_order_after_sale_status(db, order)
        db.commit()
        db.refresh(confirmation)
        return confirmation_to_dict(db, confirmation)

    item = db.get(OrderItem, confirmation.order_item_id) if confirmation.order_item_id else None
    if item is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单商品项不存在")
    if item.order_id != order.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="商品项不属于该订单")

    spec = (accepted_spec or confirmation.requested_spec or "").strip()
    if not spec:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写可换的商品规格")

    old_spec = item.sku_spec
    matched_sku = _match_product_sku(db, item, spec)
    if matched_sku is not None:
        if _normalize_spec(matched_sku.spec) == _normalize_spec(item.sku_spec):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目标规格与当前规格相同，请选择其他规格",
            )
        if _money(matched_sku.price) != _money(item.unit_price):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="仅支持同价规格互换，如有差价请联系平台客服",
            )
        item.sku_id = matched_sku.sku_id
        item.sku_spec = (matched_sku.spec or spec)[:200]
    elif item.product_id is None:
        # 历史订单没有商品主数据时无法校验，保留自由文本兼容
        item.sku_spec = spec[:200]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="该规格不在商品可选规格中，请选择目录中的规格",
        )

    order.updated_at = now
    _record_order_modify_execution(
        db,
        ticket,
        plan={
            "action": "order_modify",
            "resolution": "closed",
            "change_type": "spec",
            "order_item_id": item.id,
            "from_spec": old_spec,
            "to_spec": item.sku_spec,
        },
        item_ids=[item.id],
        merchant=merchant,
        accept_note=f"商家确认换货：{old_spec or '默认规格'} → {item.sku_spec}",
        apply_note="未发货订单改规格，订单金额不变",
        now=now,
    )

    confirmation.status = CONFIRMATION_ACCEPTED
    confirmation.accepted_spec = item.sku_spec
    confirmation.merchant_note = note
    confirmation.responded_at = now

    ticket.status = TicketStatus.RESOLVED.value
    ticket.resolution = "closed"
    ticket.resolved_at = now
    ticket.updated_at = now
    ticket.escalation_reason = None
    ticket.ai_reply = (
        f"商家已确认换货，商品规格已更新为「{item.sku_spec}」。"
        "订单仍按原计划发货，请留意订单状态。"
    )
    data = dict(ticket.ai_result_json or {})
    data["merchant_confirmation"] = {
        "id": confirmation.id,
        "status": confirmation.status,
        "change_type": confirmation.change_type,
        "current_spec": confirmation.current_spec,
        "requested_spec": confirmation.requested_spec,
        "accepted_spec": confirmation.accepted_spec,
    }
    data["order_update"] = {
        "applied": True,
        "action": "order_modify",
        "change_type": "spec",
        "order_item_id": item.id,
        "from_spec": old_spec,
        "to_spec": item.sku_spec,
    }
    ticket.ai_result_json = data

    _refresh_order_after_sale_status(db, order)
    db.commit()
    db.refresh(confirmation)
    return confirmation_to_dict(db, confirmation)


def reject_confirmation(
    db: Session,
    confirmation_id: int,
    merchant: Merchant,
    *,
    note: str | None = None,
) -> dict[str, Any]:
    confirmation, ticket, order = _load_pending(db, confirmation_id, merchant)
    now = datetime.now()

    reason = (note or "").strip() or "当前修改请求暂无法处理"
    confirmation.status = CONFIRMATION_REJECTED
    confirmation.merchant_note = reason
    confirmation.responded_at = now

    ticket.status = TicketStatus.RESOLVED.value
    ticket.resolution = "rejected"
    ticket.resolved_at = now
    ticket.updated_at = now
    ticket.ai_reply = f"商家未同意本次修改请求：{reason}。您可以重新提交或联系平台客服。"
    data = dict(ticket.ai_result_json or {})
    data["merchant_confirmation"] = {
        "id": confirmation.id,
        "status": confirmation.status,
        "change_type": confirmation.change_type,
        "current_spec": confirmation.current_spec,
        "requested_spec": confirmation.requested_spec,
        "current_address": confirmation.current_address,
        "requested_address": confirmation.requested_address,
        "merchant_note": reason,
    }
    ticket.ai_result_json = data

    _refresh_order_after_sale_status(db, order)
    db.commit()
    db.refresh(confirmation)
    return confirmation_to_dict(db, confirmation)


def cancel_confirmation_for_ticket(db: Session, ticket: Ticket) -> None:
    confirmation = db.scalar(
        select(MerchantConfirmation).where(MerchantConfirmation.ticket_id == ticket.id)
    )
    if confirmation is None:
        return
    if confirmation.status == CONFIRMATION_PENDING:
        confirmation.status = CONFIRMATION_CANCELLED
        confirmation.responded_at = datetime.now()
        db.flush()


__all__ = [
    "expire_due_confirmations",
    "create_confirmation_for_ticket",
    "create_address_confirmation_for_ticket",
    "list_merchant_confirmations",
    "accept_confirmation",
    "reject_confirmation",
    "cancel_confirmation_for_ticket",
]
