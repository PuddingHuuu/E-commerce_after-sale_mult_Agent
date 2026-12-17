# -*- coding: utf-8 -*-
"""售后处理结果 → 订单数据回写。

所有状态变化集中在 apply_after_sale_result，避免结案接口、流程推进、
平台直接标记解决等多条路径各写一套。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.constants import RESOLUTION_LABELS, WORKFLOW_DEFAULT_RESOLUTION
from app.core.money import money
from app.models import Order
from app.order_ops.selection import (
    is_full_item_selection,
    quantity_refund_amount,
    resolve_scoped_items,
    resolve_target_items,
    scope_pay_amount,
)
from app.order_ops.state import validate_transition

def _set_full_item_refunds(order: Order) -> None:
    for item in order.items:
        item.refund_quantity = item.quantity
        item.refund_amount = money(item.pay_amount)


def _set_partial_item_refunds(order: Order, refund_amount: Decimal, paid_amount: Decimal) -> None:
    """按支付比例分摊退款金额到商品明细；最后一笔吸收舍入误差。"""
    items = list(order.items)
    if not items or paid_amount <= 0:
        return

    ratio = refund_amount / paid_amount
    remaining = refund_amount
    for index, item in enumerate(items):
        item_pay = money(item.pay_amount)
        if index == len(items) - 1:
            allocated = min(remaining, item_pay)
        else:
            allocated = min(money(item_pay * ratio), remaining, item_pay)
        item.refund_amount = allocated
        item.refund_quantity = item.quantity if allocated >= item_pay else 0
        remaining -= allocated


def _apply_quantity_refund(item, qty: int, amount: Decimal) -> Decimal:
    """按数量给订单项追加退款；返回实际新增金额。"""
    remaining_qty = max(0, int(item.quantity or 0) - int(item.refund_quantity or 0))
    remaining_amount = max(Decimal("0.00"), money(item.pay_amount) - money(item.refund_amount))
    applied_qty = min(int(qty), remaining_qty)
    applied_amount = min(money(amount), remaining_amount)
    if applied_qty <= 0 or applied_amount <= 0:
        return Decimal("0.00")
    item.refund_amount = min(money(item.pay_amount), money(item.refund_amount) + applied_amount)
    item.refund_quantity = int(item.quantity or 0) if (
        applied_amount >= remaining_amount
        or item.refund_quantity + applied_qty >= int(item.quantity or 0)
    ) else int(item.refund_quantity or 0) + applied_qty
    if item.refund_amount >= money(item.pay_amount) or item.refund_quantity >= int(item.quantity or 0):
        item.refund_amount = money(item.pay_amount)
        item.refund_quantity = int(item.quantity or 0)
    return applied_amount


def _allocate_quantity_refund(
    scopes: list[tuple[Any, int]],
    capacities: list[Decimal],
    target: Decimal,
) -> Decimal:
    """把明确的退款金额按所选数量容量分摊；全额覆盖时同步累计数量。"""
    total_capacity = sum(capacities, Decimal("0.00"))
    if target <= 0 or total_capacity <= 0:
        return Decimal("0.00")
    remaining_target = min(money(target), total_capacity)
    last_index = max(
        (index for index, capacity in enumerate(capacities) if capacity > 0),
        default=None,
    )
    added = Decimal("0.00")
    for index, ((item, qty), capacity) in enumerate(zip(scopes, capacities)):
        if capacity <= 0 or remaining_target <= 0:
            continue
        if index == last_index:
            allocated = min(remaining_target, capacity)
        else:
            allocated = min(
                money(money(target) * capacity / total_capacity),
                remaining_target,
                capacity,
            )
        if allocated <= 0:
            continue
        if allocated >= capacity - Decimal("0.005"):
            added += _apply_quantity_refund(item, qty, capacity)
        else:
            remaining_amount = max(
                Decimal("0.00"), money(item.pay_amount) - money(item.refund_amount)
            )
            applied = min(money(allocated), remaining_amount)
            item.refund_amount = min(money(item.pay_amount), money(item.refund_amount) + applied)
            if item.refund_amount >= money(item.pay_amount):
                item.refund_amount = money(item.pay_amount)
                item.refund_quantity = int(item.quantity or 0)
            added += applied
        remaining_target -= allocated
    return added


def _add_item_refunds(items: list, amount: Decimal) -> Decimal:
    """按各订单项的剩余可退额度分摊额外退款，返回实际新增金额。

    未选订单项不参与；已部分退款的订单项只追加剩余额度，不会把退款额改小。
    """
    if amount <= 0 or not items:
        return Decimal("0.00")

    capacities: list[Decimal] = []
    total_capacity = Decimal("0.00")
    for item in items:
        pay = money(item.pay_amount)
        refunded = money(item.refund_amount)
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
            allocated = min(money(amount * capacity / total_capacity), remaining, capacity)
        if allocated <= 0:
            continue
        item.refund_amount = min(money(item.pay_amount), money(item.refund_amount) + allocated)
        if item.refund_amount >= money(item.pay_amount):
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
    item_quantities: dict[int, int] | None = None,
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
        if money(order.paid_amount) > 0 or order.payment_status not in {"unpaid", "closed"}:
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
        paid_amount = money(order.paid_amount)
        if paid_amount <= 0:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="订单未支付，无法执行退款",
            )

        if is_full_item_selection(order, order_item_ids, item_quantities):
            # 整单/全部剩余数量退款：保持原有语义，默认退实付金额（含运费）。
            target = paid_amount if refund_amount is None else money(refund_amount)
            if target <= 0 or target > paid_amount:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退款金额必须大于 0 且不能超过实付金额",
                )
            target = max(target, money(order.refund_amount))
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
        elif item_quantities is None:
            # 兼容旧调用：只传订单项 ID 时按整项退款。
            selected = resolve_target_items(order, order_item_ids)
            if not selected:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品不存在",
                )
            scope_pay = money(scope_pay_amount(selected))
            if scope_pay <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品无可退金额",
                )
            target = scope_pay if refund_amount is None else money(refund_amount)
            if target <= 0 or target > scope_pay:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退款金额必须大于 0 且不能超过所选商品实付金额",
                )
            previous = sum((money(item.refund_amount) for item in selected), Decimal("0.00"))
            desired = max(target, previous)
            added = _add_item_refunds(selected, desired - previous)
            order.refund_amount = min(paid_amount, money(order.refund_amount) + added)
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
        else:
            # 按勾选数量退款：只处理所选订单项和数量。
            scopes = resolve_scoped_items(order, order_item_ids, item_quantities)
            if not scopes:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品不存在",
                )
            for item, qty in scopes:
                remaining_qty = max(
                    0, int(item.quantity or 0) - int(item.refund_quantity or 0)
                )
                if qty > remaining_qty:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"{item.product_name} 退款数量超过可退数量",
                    )
            scope_pay = money(
                sum(
                    (quantity_refund_amount(item, qty) for item, qty in scopes),
                    Decimal("0.00"),
                )
            )
            if scope_pay <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品无可退金额",
                )
            if refund_amount is None:
                target = scope_pay
                added = Decimal("0.00")
                for item, qty in scopes:
                    amount = quantity_refund_amount(item, qty)
                    added += _apply_quantity_refund(item, qty, amount)
            else:
                target = money(refund_amount)
                if target <= 0 or target > scope_pay:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail="退款金额必须大于 0 且不能超过所选商品实付金额",
                    )
                capacities = [quantity_refund_amount(item, qty) for item, qty in scopes]
                added = _allocate_quantity_refund(scopes, capacities, target)
            order.refund_amount = min(paid_amount, money(order.refund_amount) + added)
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
