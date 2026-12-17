# -*- coding: utf-8 -*-
"""执行 Agent 的安全审查与计划绑定。"""
from __future__ import annotations

import hashlib
import json
from decimal import Decimal
from typing import Any, Iterable

from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.models import Order, Ticket
from app.order_ops.selection import resolve_target_items, scope_pay_amount


def make_plan_hash(
    plan: dict[str, Any] | None,
    item_ids: Iterable[int] | None,
    item_quantities: dict[int, int] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "plan": plan or {},
        "item_ids": sorted({int(item_id) for item_id in (item_ids or [])}),
    }
    if item_quantities:
        payload["item_quantities"] = {
            str(int(item_id)): int(quantity)
            for item_id, quantity in sorted(item_quantities.items())
            if int(quantity) > 0
        }
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def validate_plan_for_execution(ticket: Ticket, plan: dict[str, Any] | None) -> tuple[bool, str]:
    if not plan:
        return False, "缺少用户确认后的执行计划"
    action = plan.get("action")
    if action and ticket.ticket_type and action != ticket.ticket_type:
        return False, f"计划动作 {action} 与工单类型 {ticket.ticket_type} 不一致"
    expected = TICKET_TYPE_RESOLUTION.get(ticket.ticket_type or "")
    resolution = plan.get("resolution")
    if expected is not None and resolution != expected:
        return False, f"工单类型 {ticket.ticket_type} 应使用 {expected}，实际为 {resolution}"
    return True, ""


def scoped_refund_amount(
    order: Order,
    item_ids: list[int] | None,
    planned_amount: Any | None = None,
    item_quantities: dict[int, int] | None = None,
) -> Decimal:
    if planned_amount is not None:
        amount = Decimal(str(planned_amount))
    else:
        items = resolve_target_items(order, item_ids)
        amount = scope_pay_amount(items, item_quantities)
    if amount < 0:
        raise ValueError("退款金额不能为负")
    max_amount = Decimal(str(order.paid_amount or 0))
    if amount > max_amount:
        raise ValueError("退款金额不能超过订单实付金额")
    return amount.quantize(Decimal("0.01"))


__all__ = ["make_plan_hash", "validate_plan_for_execution", "scoped_refund_amount"]
