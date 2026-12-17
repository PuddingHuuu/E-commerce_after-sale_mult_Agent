# -*- coding: utf-8 -*-
"""售后范围：把工单所选的订单项和数量解析为可处理的商品集合。

约定：
  - ticket_order_items.quantity 是用户本次申请的数量；空值兼容旧数据，按订单项数量处理。
  - 工单未记录所选订单项时（旧数据 / 旧客户端），按整单处理。
  - AI 可以从文本中收敛范围，结果保存在 ai_result_json.effective_scope；
    有效范围只能小于或等于用户勾选范围。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable

from app.core.money import money
from app.models import Order, OrderItem, Ticket


def resolve_target_items(
    order: Order,
    order_item_ids: Iterable[int] | None,
) -> list[OrderItem]:
    """返回工单需要处理的订单项；未指定时回退为整单全部订单项。"""
    items = list(order.items or [])
    if not order_item_ids:
        return items
    wanted = set(order_item_ids)
    return [item for item in items if item.id in wanted]


def resolve_scoped_items(
    order: Order,
    order_item_ids: Iterable[int] | None,
    item_quantities: dict[int, int] | None = None,
) -> list[tuple[OrderItem, int]]:
    """返回 (订单项, 本次处理数量) 列表。"""
    result: list[tuple[OrderItem, int]] = []
    for item in resolve_target_items(order, order_item_ids):
        total = int(item.quantity or 0)
        if total <= 0:
            continue
        qty = total if item_quantities is None else int(item_quantities.get(item.id, total) or 0)
        qty = max(1, min(qty, total))
        result.append((item, qty))
    return result


def quantity_refund_amount(item: OrderItem, qty: int) -> Decimal:
    """计算订单项本次退 qty 件对应的退款金额（按剩余可退额度封顶）。"""
    total_qty = int(item.quantity or 0)
    if total_qty <= 0 or qty <= 0:
        return Decimal("0.00")
    pay = money(item.pay_amount)
    refunded_amount = money(item.refund_amount)
    remaining_capacity = max(Decimal("0.00"), pay - refunded_amount)
    remaining_qty = max(0, total_qty - int(item.refund_quantity or 0))
    if remaining_qty <= 0 or remaining_capacity <= 0:
        return Decimal("0.00")
    qty = min(int(qty), remaining_qty)
    if qty >= remaining_qty:
        # 退完剩余数量时吸收分摊舍入差额
        return remaining_capacity
    unit = pay / Decimal(total_qty)
    return min(money(unit * Decimal(qty)), remaining_capacity)


def is_full_item_selection(
    order: Order,
    order_item_ids: Iterable[int] | None,
    item_quantities: dict[int, int] | None = None,
) -> bool:
    """是否选中了订单全部商品的全部剩余数量（空/缺省同样视为整单）。"""
    items = list(order.items or [])
    if not order_item_ids and not item_quantities:
        return True
    selected_ids = {int(item_id) for item_id in (order_item_ids or [])}
    if item_quantities:
        selected_ids |= {
            int(item_id)
            for item_id, quantity in item_quantities.items()
            if int(quantity or 0) > 0
        }
    if not selected_ids:
        return True
    for item in items:
        remaining_qty = max(0, int(item.quantity or 0) - int(item.refund_quantity or 0))
        if remaining_qty <= 0:
            continue
        if item.id not in selected_ids:
            return False
        if item_quantities is not None:
            qty = int(item_quantities.get(item.id, item.quantity) or 0)
        else:
            qty = int(item.quantity or 0)
        if qty < remaining_qty:
            return False
    return bool(items)


def _association_quantities(ticket: Ticket) -> dict[int, int]:
    result: dict[int, int] = {}
    for selection in ticket.item_selections or []:
        if selection.quantity is not None and int(selection.quantity) > 0:
            result[int(selection.order_item_id)] = int(selection.quantity)
    return result


def ticket_requested_scope(ticket: Ticket) -> list[tuple[int, int]]:
    """用户勾选范围（不含 AI 收敛），供 AI 重新分析和审计使用。"""
    item_map = {item.id: item for item in (ticket.selected_items or [])}
    if not item_map:
        return []
    association = _association_quantities(ticket)
    scope: list[tuple[int, int]] = []
    for item in ticket.selected_items or []:
        total = int(item.quantity or 1)
        qty = association.get(item.id, total)
        qty = max(1, min(int(qty), total))
        scope.append((item.id, qty))
    return scope


def ticket_effective_scope(ticket: Ticket) -> list[tuple[int, int]]:
    """本次有效处理范围：AI 收敛结果优先，否则回退用户勾选范围。"""
    item_map = {item.id: item for item in (ticket.selected_items or [])}
    data = ticket.ai_result_json or {}
    raw = data.get("effective_scope")
    if isinstance(raw, list) and raw and item_map:
        scope: list[tuple[int, int]] = []
        seen: set[int] = set()
        for entry in raw:
            if not isinstance(entry, dict):
                continue
            try:
                item_id = int(entry.get("order_item_id"))
                qty = int(entry.get("quantity"))
            except (TypeError, ValueError):
                continue
            item = item_map.get(item_id)
            if item is None or qty <= 0 or item_id in seen:
                continue
            seen.add(item_id)
            total = int(item.quantity or 1)
            scope.append((item_id, max(1, min(qty, total))))
        if scope:
            return scope
    return ticket_requested_scope(ticket)


def ticket_selected_item_ids(ticket: Ticket) -> list[int]:
    return [item_id for item_id, _ in ticket_effective_scope(ticket)]


def ticket_selected_item_quantities(ticket: Ticket) -> dict[int, int]:
    return {item_id: qty for item_id, qty in ticket_effective_scope(ticket)}


def ticket_effective_items(ticket: Ticket) -> list[OrderItem]:
    effective_ids = {item_id for item_id, _ in ticket_effective_scope(ticket)}
    if not effective_ids:
        return []
    return [item for item in (ticket.selected_items or []) if item.id in effective_ids]


def ticket_effective_items_with_quantities(ticket: Ticket) -> list[tuple[OrderItem, int]]:
    item_map = {item.id: item for item in (ticket.selected_items or [])}
    return [
        (item_map[item_id], qty)
        for item_id, qty in ticket_effective_scope(ticket)
        if item_id in item_map
    ]


def scope_pay_amount(
    items: Iterable[OrderItem],
    item_quantities: dict[int, int] | None = None,
) -> Decimal:
    total = Decimal("0.00")
    for item in items:
        if item_quantities is None:
            total += Decimal(str(item.pay_amount or 0))
        else:
            qty = int(item_quantities.get(item.id, item.quantity) or 0)
            total += quantity_refund_amount(item, qty)
    return total


__all__ = [
    "is_full_item_selection",
    "quantity_refund_amount",
    "resolve_scoped_items",
    "resolve_target_items",
    "scope_pay_amount",
    "ticket_effective_items",
    "ticket_effective_items_with_quantities",
    "ticket_effective_scope",
    "ticket_requested_scope",
    "ticket_selected_item_ids",
    "ticket_selected_item_quantities",
]
