# -*- coding: utf-8 -*-
"""订单只读查询 DTO，供 AI 图、检索 Agent 和内部服务使用。

只返回售后判断需要的字段，不返回收货人手机号、详细地址等 PII。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.money import money_text as _money
from app.models import Order, Ticket
from app.order_ops.selection import resolve_target_items, scope_pay_amount


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _item_snapshot(
    item: Any,
    *,
    selected: bool | None = None,
    selected_quantity: int | None = None,
) -> dict[str, Any]:
    data = {
        "id": item.id,
        "product_id": item.product_id,
        "sku_id": item.sku_id,
        "product_name": item.product_name,
        "sku_spec": item.sku_spec,
        "quantity": item.quantity,
        "unit_price": _money(item.unit_price),
        "pay_amount": _money(item.pay_amount),
        "refund_quantity": item.refund_quantity,
        "refund_amount": _money(item.refund_amount),
    }
    if selected is not None:
        data["selected"] = selected
    if selected_quantity is not None:
        data["selected_quantity"] = selected_quantity
    return data


def _ticket_summary(ticket: Ticket) -> dict[str, Any]:
    return {
        "ticket_id": ticket.id,
        "ticket_no": ticket.ticket_no,
        "status": ticket.status,
        "problem_type": ticket.problem_type,
        "ticket_type": ticket.ticket_type,
        "resolution": ticket.resolution,
        "created_at": _iso(ticket.created_at),
    }


def get_order_snapshot(
    db: Session,
    order_id: int,
    order_item_ids: list[int] | None = None,
    order_item_quantities: dict[int, int] | None = None,
) -> dict[str, Any] | None:
    """按订单 ID 返回 AI 可用的订单事实快照。

    items 只包含本次勾选范围（兼容旧 AI 事实）；all_items 包含整单商品，
    用于让 AI 核对文本中提到的商品/数量，避免看不到未勾选商品。
    """
    order = db.get(Order, order_id)
    if order is None:
        return None

    tickets = db.scalars(
        select(Ticket)
        .where(Ticket.order_id == order.id)
        .order_by(Ticket.created_at.desc())
    ).all()
    scope_items = resolve_target_items(order, order_item_ids)
    scope_ids = {item.id for item in scope_items}
    quantities = order_item_quantities or {}

    def _selected_qty(item: Any) -> int:
        total = int(item.quantity or 0)
        qty = int(quantities.get(item.id, total) or 0)
        return max(1, min(qty, total)) if total > 0 and item.id in scope_ids else 0

    selected_items = [
        _item_snapshot(
            item,
            selected=True,
            selected_quantity=_selected_qty(item),
        )
        for item in scope_items
    ]
    all_items = [
        _item_snapshot(
            item,
            selected=item.id in scope_ids,
            selected_quantity=_selected_qty(item),
        )
        for item in order.items
    ]

    return {
        "order_id": order.id,
        "order_no": order.order_no,
        "order_status": order.order_status,
        "payment_status": order.payment_status,
        "shipping_status": order.shipping_status,
        "after_sale_status": order.after_sale_status,
        "currency": order.currency,
        "goods_amount": _money(order.goods_amount),
        "discount_amount": _money(order.discount_amount),
        "freight_amount": _money(order.freight_amount),
        "payable_amount": _money(order.payable_amount),
        "paid_amount": _money(order.paid_amount),
        "refund_amount": _money(order.refund_amount),
        "payment_method": order.payment_method,
        "logistics_company": order.logistics_company,
        "tracking_no": order.tracking_no,
        "item_count": order.item_count,
        "created_at": _iso(order.created_at),
        "updated_at": _iso(order.updated_at),
        "paid_at": _iso(order.paid_at),
        "shipped_at": _iso(order.shipped_at),
        "received_at": _iso(order.received_at),
        "completed_at": _iso(order.completed_at),
        "cancelled_at": _iso(order.cancelled_at),
        "items": selected_items,
        "all_items": all_items,
        "selected_item_ids": [item.id for item in scope_items],
        "selected_item_quantities": {
            str(item_id): qty
            for item_id, qty in ((item["id"], item["selected_quantity"]) for item in selected_items)
            if qty
        },
        "scope_pay_amount": _money(
            scope_pay_amount(scope_items, order_item_quantities if order_item_quantities else None)
        ),
        "after_sale_tickets": [_ticket_summary(ticket) for ticket in tickets],
    }


__all__ = ["get_order_snapshot"]
