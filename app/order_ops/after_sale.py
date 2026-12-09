# -*- coding: utf-8 -*-
"""售后处理结果 → 订单数据回写。

所有状态变化集中在 apply_after_sale_result，避免结案接口、流程推进、
平台直接标记解决等多条路径各写一套。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.constants import RESOLUTION_LABELS, WORKFLOW_DEFAULT_RESOLUTION
from app.models import Order
from app.order_ops.selection import (
    is_full_item_selection,
    resolve_target_items,
    scope_pay_amount,
)
from app.order_ops.state import validate_transition

MONEY = Decimal("0.01")


def _money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(MONEY, rounding=ROUND_HALF_UP)


def _set_full_item_refunds(order: Order) -> None:
    for item in order.items:
        item.refund_quantity = item.quantity
        item.refund_amount = _money(item.pay_amount)


def _set_partial_item_refunds(order: Order, refund_amount: Decimal, paid_amount: Decimal) -> None:
    """按支付比例分摊退款金额到商品明细；最后一笔吸收舍入误差。"""
    items = list(order.items)
    if not items or paid_amount <= 0:
        return

    ratio = refund_amount / paid_amount
    remaining = refund_amount
    for index, item in enumerate(items):
        item_pay = _money(item.pay_amount)
        if index == len(items) - 1:
            allocated = min(remaining, item_pay)
        else:
            allocated = min(_money(item_pay * ratio), remaining, item_pay)
        item.refund_amount = allocated
        item.refund_quantity = item.quantity if allocated >= item_pay else 0
        remaining -= allocated


def _add_item_refunds(items: list, amount: Decimal) -> Decimal:
    """按各订单项的剩余可退额度分摊额外退款，返回实际新增金额。

    未选订单项不参与；已部分退款的订单项只追加剩余额度，不会把退款额改小。
    """
    if amount <= 0 or not items:
        return Decimal("0.00")

    capacities: list[Decimal] = []
    total_capacity = Decimal("0.00")
    for item in items:
        pay = _money(item.pay_amount)
        refunded = _money(item.refund_amount)
        capacity = max(Decimal("0.00"), pay - refunded)
        capacities.append(capacity)
        total_capacity += capacity
    if total_capacity <= 0:
        return Decimal("0.00")

    remaining = min(amount, total_capacity)
    last_index = max(
        (index for index, capacity in enumerate(capacities) if capacity > 0),
        default=None,
    )
    added = Decimal("0.00")
    for index, item in enumerate(items):
        capacity = capacities[index]
        if capacity <= 0:
            continue
        if index == last_index:
            allocated = min(remaining, capacity)
        else:
            allocated = min(_money(amount * capacity / total_capacity), remaining, capacity)
        if allocated <= 0:
            continue
        item.refund_amount = min(_money(item.pay_amount), _money(item.refund_amount) + allocated)
        if item.refund_amount >= _money(item.pay_amount):
            item.refund_quantity = item.quantity
        remaining -= allocated
        added += allocated
        if remaining <= 0:
            break
    return added


def apply_after_sale_result(
    db: Session,
    order: Order,
    *,
    resolution: str,
    refund_amount: Any | None = None,
    order_item_ids: list[int] | None = None,
) -> Order:
    """把人工处理结果写回订单。

    resolution 取值见 app.core.constants.RESOLUTION_LABELS。
    退款金额默认全额；重复调用不会累加，也不会把退款金额改小。
    """
    if resolution not in RESOLUTION_LABELS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="处理结果不合法")

    allowed, reason = validate_transition(
        order.order_status,
        order.payment_status,
        order.shipping_status,
        resolution,
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    now = datetime.now()

    if resolution == "cancelled":
        if _money(order.paid_amount) > 0 or order.payment_status not in {"unpaid", "closed"}:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="订单已支付，不能直接取消，请走退款流程",
            )
        order.order_status = "cancelled"
        order.payment_status = "closed"
        order.cancelled_at = order.cancelled_at or now
        order.after_sale_status = "completed"
        order.refund_amount = Decimal("0.00")
        order.updated_at = now
        db.flush()
        return order

    if resolution == "refunded":
        paid_amount = _money(order.paid_amount)
        if paid_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="订单未支付，无法执行退款",
            )

        if is_full_item_selection(order, order_item_ids):
            # 整单退款：保持原有语义，默认退实付金额（含运费）。
            target = paid_amount if refund_amount is None else _money(refund_amount)
            if target <= 0 or target > paid_amount:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退款金额必须大于 0 且不能超过实付金额",
                )
            target = max(target, _money(order.refund_amount))
            order.refund_amount = target
            order.after_sale_status = "completed"

            if target >= paid_amount:
                order.payment_status = "refunded"
                if order.shipping_status == "unshipped":
                    order.order_status = "cancelled"
                    order.cancelled_at = order.cancelled_at or now
                else:
                    order.order_status = "completed"
                    order.completed_at = order.completed_at or now
                _set_full_item_refunds(order)
            else:
                if order.payment_status == "refunding":
                    order.payment_status = "paid"
                _set_partial_item_refunds(order, target, paid_amount)
        else:
            # 部分订单项退款：只处理所选商品，订单退款金额按增量累计。
            selected = resolve_target_items(order, order_item_ids)
            if not selected:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品不存在",
                )
            scope_pay = _money(scope_pay_amount(selected))
            if scope_pay <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品无可退金额",
                )
            target = scope_pay if refund_amount is None else _money(refund_amount)
            if target <= 0 or target > scope_pay:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退款金额必须大于 0 且不能超过所选商品实付金额",
                )
            previous = sum((_money(item.refund_amount) for item in selected), Decimal("0.00"))
            desired = max(target, previous)
            added = _add_item_refunds(selected, desired - previous)
            order.refund_amount = min(paid_amount, _money(order.refund_amount) + added)
            order.after_sale_status = "completed"

            if order.refund_amount >= paid_amount:
                order.payment_status = "refunded"
                if order.shipping_status == "unshipped":
                    order.order_status = "cancelled"
                    order.cancelled_at = order.cancelled_at or now
                else:
                    order.order_status = "completed"
                    order.completed_at = order.completed_at or now
            elif order.payment_status == "refunding":
                order.payment_status = "paid"

    elif resolution == "exchanged":
        order.after_sale_status = "completed"
    elif resolution == "repaired":
        order.after_sale_status = "completed"
    elif resolution == "rejected":
        order.after_sale_status = "rejected"
    else:  # closed
        if order.after_sale_status != "rejected":
            order.after_sale_status = "completed"

    order.updated_at = now
    db.flush()
    return order


def mark_after_sale_completed(db: Session, order: Order) -> Order:
    """用户确认 AI 已解决：只结束售后流程，不产生退款或状态跃迁。"""
    if order.after_sale_status != "rejected":
        order.after_sale_status = "completed"
    order.updated_at = datetime.now()
    db.flush()
    return order


def default_resolution_for_ticket_type(ticket_type: str | None) -> str:
    """流程走完时，按工单类型推断默认结案结果。"""
    return WORKFLOW_DEFAULT_RESOLUTION.get(ticket_type or "", "closed")


__all__ = [
    "apply_after_sale_result",
    "mark_after_sale_completed",
    "default_resolution_for_ticket_type",
]
