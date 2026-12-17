# -*- coding: utf-8 -*-
"""退款自动审批策略。

已付款未发货订单在买家确认后可以直接退款；整单退款会同时取消订单。
本模块只做确定性判断，不修改订单，具体回写仍由 `after_sale.py` 负责。

安全边界：
  - 当前订单必须仍是 paid + unshipped，且没有发货/签收时间证据；
  - AI 建单时的订单快照也必须是未发货，快照未发货但当前已变化视为竞态，转人工；
  - 同订单不能存在其他进行中的售后、商家确认或执行单；
  - 退款金额不能超过订单实付或所选商品剩余可退金额。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.money import money
from app.models import MerchantConfirmation, Order, Ticket, TicketExecution
from app.order_ops.selection import (
    is_full_item_selection,
    resolve_scoped_items,
    resolve_target_items,
    scope_pay_amount,
)
from app.order_ops.state import OrderPhase, derive_phase
from app.order_ops.ticket_status import ACTIVE_TICKET_STATUSES

# 执行单仍占用订单售后流程的状态；已完成/失败/取消不再阻塞。
TERMINAL_EXECUTION_STATUSES = {
    "completed",
    "failed",
    "cancelled",
}


@dataclass(frozen=True)
class RefundApproval:
    """退款自动审批结果。"""

    allow: bool
    policy: str
    reason: str = ""
    # blocked=True 表示必须转人工；False 表示回退到金额上限逻辑。
    blocked: bool = False
    details: dict[str, Any] = field(default_factory=dict)


def _snapshot(ticket: Ticket) -> dict[str, Any]:
    data = ticket.ai_result_json or {}
    snapshot = data.get("order_snapshot")
    return snapshot if isinstance(snapshot, dict) else {}


def _has_shipment_evidence(order: Order) -> bool:
    # 物流单号可能是提前生成的，不能单独作为已发货证据；以发货/签收时间为准。
    return bool(order.shipped_at is not None or order.received_at is not None)


def is_paid_unshipped(order: Order) -> bool:
    """严格判断订单是否仍处于「已付款、未发货、无发货/签收时间」状态。"""
    return bool(
        order.payment_status == "paid"
        and order.shipping_status == "unshipped"
        and derive_phase(
            order.order_status,
            order.payment_status,
            order.shipping_status,
        )
        == OrderPhase.PAID_UNSHIPPED
        and not _has_shipment_evidence(order)
    )


def _active_order_conflict(db: Session, ticket: Ticket, order: Order) -> str | None:
    """同订单存在其他进行中的售后/商家确认/执行单时，不做自动退款。"""
    other_ticket = db.scalar(
        select(Ticket.id)
        .where(
            Ticket.order_id == order.id,
            Ticket.id != ticket.id,
            Ticket.status.in_(ACTIVE_TICKET_STATUSES),
        )
        .limit(1)
    )
    if other_ticket is not None:
        return "订单存在其他进行中的售后工单，需要人工核实"

    pending_confirmation = db.scalar(
        select(MerchantConfirmation.id)
        .join(Ticket, Ticket.id == MerchantConfirmation.ticket_id)
        .where(
            Ticket.order_id == order.id,
            Ticket.id != ticket.id,
            MerchantConfirmation.status == "pending",
        )
        .limit(1)
    )
    if pending_confirmation is not None:
        return "订单存在待处理的商家确认请求，需要人工核实"

    active_execution = db.scalar(
        select(TicketExecution.id)
        .join(Ticket, Ticket.id == TicketExecution.ticket_id)
        .where(
            Ticket.order_id == order.id,
            Ticket.id != ticket.id,
            TicketExecution.status.notin_(TERMINAL_EXECUTION_STATUSES),
        )
        .limit(1)
    )
    if active_execution is not None:
        return "订单存在进行中的售后执行单，需要人工核实"
    return None


def validate_refund_scope(
    order: Order,
    selected_ids: Iterable[int] | None,
    target: Any,
    item_quantities: dict[int, int] | None = None,
) -> str | None:
    """校验退款目标金额是否在所选商品/订单实付范围内；通过返回 None。"""
    amount = money(target)
    if amount <= 0:
        return "退款金额必须大于 0"

    items = resolve_target_items(order, selected_ids)
    if not items:
        return "所选商品不存在或不属于该订单"

    if is_full_item_selection(order, selected_ids, item_quantities):
        if amount > money(order.paid_amount):
            return "退款金额不能超过订单实付金额"
        return None

    if item_quantities is not None:
        scopes = resolve_scoped_items(order, selected_ids, item_quantities)
        for item, qty in scopes:
            remaining_qty = max(
                0, int(item.quantity or 0) - int(item.refund_quantity or 0)
            )
            if qty > remaining_qty:
                return f"{item.product_name} 退款数量超过可退数量"
        scope_pay = money(scope_pay_amount(items, item_quantities))
        if scope_pay <= 0:
            return "所选商品已退款或无可退金额"
        if amount > scope_pay:
            return "退款金额不能超过所选商品剩余可退金额"
        return None

    scope_pay = money(scope_pay_amount(items))
    if scope_pay <= 0:
        return "所选商品无可退金额"
    if amount > scope_pay:
        return "退款金额不能超过所选商品实付金额"

    remaining = sum(
        (
            max(Decimal("0.00"), money(item.pay_amount) - money(item.refund_amount))
            for item in items
        ),
        Decimal("0.00"),
    )
    if remaining <= 0:
        return "所选商品已退款"
    if amount > remaining:
        return "退款金额超过所选商品剩余可退金额"
    return None


def evaluate_unshipped_refund_approval(
    db: Session,
    ticket: Ticket,
    order: Order,
    target: Any,
    selected_ids: Iterable[int] | None,
    item_quantities: dict[int, int] | None = None,
) -> RefundApproval:
    """判断买家确认后的退款是否可以跳过人工审核。

    `blocked=True` 时调用方应直接转人工；未放行且未 blocked 时回退到
    `order_update_auto_max_refund` 金额上限。
    """
    if not settings.auto_approve_unshipped_refund:
        return RefundApproval(False, "disabled", "未发货自动退款开关已关闭")

    snapshot_shipping = str(_snapshot(ticket).get("shipping_status") or "")
    current_phase = derive_phase(
        order.order_status,
        order.payment_status,
        order.shipping_status,
    )

    # 建单时未发货，确认时订单已变化（发货/签收/取消/退款中）→ 竞态转人工。
    if (
        current_phase != OrderPhase.PAID_UNSHIPPED
        or order.payment_status != "paid"
        or order.shipping_status != "unshipped"
    ):
        if snapshot_shipping == "unshipped":
            return RefundApproval(
                False,
                "state_changed",
                "订单状态在买家确认前已变化，需要人工核实",
                blocked=True,
                details={"snapshot_shipping_status": snapshot_shipping},
            )
        return RefundApproval(False, "amount_ceiling")

    # 仍显示未发货，但已记录发货/签收时间：保守回退金额上限。
    if _has_shipment_evidence(order):
        return RefundApproval(
            False,
            "shipment_evidence",
            "订单已记录发货或签收时间，按金额上限审核",
        )

    conflict = _active_order_conflict(db, ticket, order)
    if conflict:
        return RefundApproval(False, "conflict", conflict, blocked=True)

    scope_error = validate_refund_scope(order, selected_ids, target, item_quantities)
    if scope_error:
        return RefundApproval(False, "scope_invalid", scope_error, blocked=True)

    return RefundApproval(
        True,
        "unshipped_auto_approve",
        "订单未发货，确认后可直接退款",
        details={"target": f"{money(target):.2f}"},
    )


__all__ = [
    "RefundApproval",
    "evaluate_unshipped_refund_approval",
    "is_paid_unshipped",
    "validate_refund_scope",
]
