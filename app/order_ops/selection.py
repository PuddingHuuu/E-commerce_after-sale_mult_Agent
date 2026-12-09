# -*- coding: utf-8 -*-
"""售后范围：把工单所选的订单项解析为可处理的商品集合。

约定：工单未记录所选订单项时（旧数据 / 旧客户端），按整单处理。
"""
from __future__ import annotations

from decimal import Decimal
from typing import Iterable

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


def is_full_item_selection(
    order: Order,
    order_item_ids: Iterable[int] | None,
) -> bool:
    """是否选中了订单的全部订单项（空/缺省同样视为整单）。"""
    items = list(order.items or [])
    if not order_item_ids:
        return True
    return bool(items) and {item.id for item in items} <= set(order_item_ids)


def ticket_selected_item_ids(ticket: Ticket) -> list[int]:
    return [item.id for item in (ticket.selected_items or [])]


def scope_pay_amount(items: Iterable[OrderItem]) -> Decimal:
    total = Decimal("0.00")
    for item in items:
        total += Decimal(str(item.pay_amount or 0))
    return total


__all__ = [
    "is_full_item_selection",
    "resolve_target_items",
    "scope_pay_amount",
    "ticket_selected_item_ids",
]
