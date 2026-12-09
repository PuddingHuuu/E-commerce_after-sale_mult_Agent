# -*- coding: utf-8 -*-
"""用户确认满意后的订单回写。

LangGraph 只生成 order_update_plan；本模块负责在用户确认后校验并执行。
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import RESOLUTION_LABELS
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.models import Order, Ticket
from app.order_ops.after_sale import apply_after_sale_result
from app.order_ops.selection import (
    is_full_item_selection,
    resolve_target_items,
    scope_pay_amount,
    ticket_selected_item_ids,
)

MONEY = Decimal("0.01")


def _money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(MONEY)


def extract_order_update_plan(ticket: Ticket) -> dict[str, Any] | None:
    data = ticket.ai_result_json or {}
    ticket_result = data.get("ticket_result") or {}
    plan = ticket_result.get("order_update_plan")
    return plan if isinstance(plan, dict) else None


def _save_result(ticket: Ticket, result: dict[str, Any]) -> None:
    data = dict(ticket.ai_result_json or {})
    data["order_update"] = result
    ticket.ai_result_json = data


def apply_confirmed_order_update(
    db: Session,
    ticket: Ticket,
    order: Order,
    *,
    auto_max_refund: float | None = None,
) -> dict[str, Any]:
    """执行用户确认后的订单计划；返回 applied / needs_human / reason。"""
    data = ticket.ai_result_json or {}
    existing = data.get("order_update") or {}
    if existing.get("applied"):
        return {**existing, "applied": True, "already_applied": True}

    plan = extract_order_update_plan(ticket)
    if not plan:
        result = {"applied": False, "needs_human": False, "reason": "no_plan"}
        _save_result(ticket, result)
        return result

    resolution = plan.get("resolution")
    if resolution not in RESOLUTION_LABELS:
        result = {"applied": False, "needs_human": True, "reason": "计划中的处理结果不合法"}
        _save_result(ticket, result)
        return result

    plan_action = plan.get("action")
    if plan_action and ticket.ticket_type and plan_action != ticket.ticket_type:
        result = {
            "applied": False,
            "needs_human": True,
            "reason": f"计划动作 {plan_action} 与工单类型 {ticket.ticket_type} 不一致",
        }
        _save_result(ticket, result)
        return result

    expected_resolution = TICKET_TYPE_RESOLUTION.get(ticket.ticket_type or "")
    if expected_resolution is not None and resolution != expected_resolution:
        result = {
            "applied": False,
            "needs_human": True,
            "reason": f"工单类型 {ticket.ticket_type} 与处理结果 {resolution} 不一致",
        }
        _save_result(ticket, result)
        return result

    selected_ids = ticket_selected_item_ids(ticket)
    refund_amount = plan.get("refund_amount")
    if resolution == "refunded":
        if refund_amount is not None:
            target = _money(refund_amount)
        elif is_full_item_selection(order, selected_ids):
            target = _money(order.paid_amount)
        else:
            target = _money(scope_pay_amount(resolve_target_items(order, selected_ids)))
        limit = _money(auto_max_refund if auto_max_refund is not None else settings.order_update_auto_max_refund)
        if target > limit:
            result = {
                "applied": False,
                "needs_human": True,
                "reason": f"退款金额 {target} 超过自动审核上限 {limit}",
                "resolution": resolution,
                "refund_amount": f"{target:.2f}",
            }
            _save_result(ticket, result)
            return result
        refund_amount = target

    if plan.get("requires_human_approval"):
        result = {
            "applied": False,
            "needs_human": True,
            "reason": plan.get("reason") or "计划要求人工审批",
            "resolution": resolution,
        }
        _save_result(ticket, result)
        return result

    apply_after_sale_result(
        db,
        order,
        resolution=resolution,
        refund_amount=refund_amount,
        order_item_ids=selected_ids or None,
    )
    result = {
        "applied": True,
        "needs_human": False,
        "resolution": resolution,
        "refund_amount": f"{_money(order.refund_amount):.2f}",
        "applied_at": datetime.now().isoformat(timespec="seconds"),
        "order_status": order.order_status,
        "payment_status": order.payment_status,
        "after_sale_status": order.after_sale_status,
    }
    _save_result(ticket, result)
    db.flush()
    return result


__all__ = ["apply_confirmed_order_update", "extract_order_update_plan"]
