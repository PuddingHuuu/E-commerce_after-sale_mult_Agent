# -*- coding: utf-8 -*-
"""售后执行 Agent 的确定性服务。

流程：
  用户确认 → 创建执行单 → 用户寄回 → 平台确认收货 → 自动退款/完成换货维修

所有资金动作都在状态守卫和 plan_hash 校验通过后才调用 order_ops。
"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.constants import TicketStatus
from app.execution.audit import append_audit
from app.execution.safety import scoped_refund_amount, make_plan_hash, validate_plan_for_execution
from app.execution.state import (
    CANCELLABLE_EXECUTION_STATUSES,
    RECEIVABLE_EXECUTION_STATUSES,
    RETURN_REQUIRED_TYPES,
    ExecutionStatus,
    ExecutionType,
    execution_type_for_ticket,
)
from app.models import Order, Ticket, TicketExecution
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.order_ops import apply_after_sale_result
from app.order_ops.confirmation import extract_order_update_plan
from app.order_ops.selection import (
    ticket_selected_item_ids,
    ticket_selected_item_quantities,
)
from app.services.conversation_service import transfer_ticket_to_human


def _now() -> datetime:
    return datetime.now()


def _quantities_json(quantities: dict[int, int] | None) -> dict[str, int] | None:
    if not quantities:
        return None
    return {str(int(item_id)): int(quantity) for item_id, quantity in quantities.items()}


def _execution_quantities(execution: TicketExecution) -> dict[int, int] | None:
    raw = execution.selected_item_quantities
    if not isinstance(raw, dict) or not raw:
        return None
    result: dict[int, int] = {}
    for item_id, quantity in raw.items():
        try:
            result[int(item_id)] = int(quantity)
        except (TypeError, ValueError):
            continue
    return result or None


def get_execution(db: Session, ticket_id: int) -> TicketExecution | None:
    return db.query(TicketExecution).filter(TicketExecution.ticket_id == ticket_id).one_or_none()


def _fail_execution(
    db: Session,
    ticket: Ticket,
    execution: TicketExecution,
    reason: str,
    *,
    transfer: bool = True,
) -> TicketExecution:
    execution.status = ExecutionStatus.FAILED.value
    execution.failed_reason = reason[:500]
    ticket.status = TicketStatus.HUMAN_PROCESSING.value
    ticket.escalation_reason = reason[:500]
    ticket.updated_at = _now()
    append_audit(execution, "execution_failed", "system", result="failed", note=reason)
    if transfer:
        try:
            transfer_ticket_to_human(db, ticket, reason)
        except Exception:
            pass
    db.flush()
    return execution


def _verify_plan_hash(ticket: Ticket, execution: TicketExecution) -> None:
    current_plan = extract_order_update_plan(ticket)
    current_hash = make_plan_hash(
        current_plan,
        execution.selected_item_ids or [],
        _execution_quantities(execution),
    )
    if current_hash != execution.plan_hash:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="执行计划已变化，需要人工复核",
        )


def create_execution_for_confirmation(
    db: Session,
    ticket: Ticket,
    plan: dict[str, Any] | None,
) -> TicketExecution:
    """用户确认后，为需要寄回的执行类型创建执行单。"""
    execution_type = execution_type_for_ticket(ticket.ticket_type)
    if execution_type not in RETURN_REQUIRED_TYPES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该工单不需要退货执行单")

    valid, reason = validate_plan_for_execution(ticket, plan)
    if not valid:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    existing = get_execution(db, ticket.id)
    if existing is not None:
        return existing

    order = db.get(Order, ticket.order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")

    selected_ids = ticket_selected_item_ids(ticket)
    selected_quantities = ticket_selected_item_quantities(ticket)
    planned_refund = None
    if ticket.ticket_type == "return_refund":
        planned_refund = scoped_refund_amount(
            order,
            selected_ids or None,
            plan.get("refund_amount") if plan else None,
            selected_quantities or None,
        )

    now = _now()
    execution = TicketExecution(
        ticket_id=ticket.id,
        execution_type=execution_type,
        status=ExecutionStatus.AWAITING_RETURN.value,
        plan_hash=make_plan_hash(plan, selected_ids, selected_quantities or None),
        selected_item_ids=selected_ids,
        selected_item_quantities=_quantities_json(selected_quantities),
        planned_refund_amount=planned_refund,
        return_deadline=now + timedelta(days=7),
        requested_at=now,
        audit_history=[],
    )
    append_audit(
        execution,
        "create_return_request",
        "system",
        note=f"用户已确认，创建 {execution_type} 执行单",
    )
    db.add(execution)

    ticket.status = TicketStatus.EXECUTING.value
    ticket.feedback_result = "satisfied"
    ticket.escalation_reason = None
    ticket.updated_at = now
    order.after_sale_status = "processing"
    db.flush()
    return execution


def record_return_shipment(
    db: Session,
    ticket_id: int,
    customer_id: int,
    *,
    carrier: str,
    tracking_no: str,
) -> TicketExecution:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    execution = get_execution(db, ticket_id)
    if execution is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="执行单不存在")
    if execution.status != ExecutionStatus.AWAITING_RETURN.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前状态不能填写退回物流")
    if not carrier.strip() or not tracking_no.strip():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="物流公司和单号不能为空")
    if execution.return_deadline and _now() > execution.return_deadline:
        return _fail_execution(db, ticket, execution, "退回超时，请转人工处理")

    now = _now()
    execution.status = ExecutionStatus.RETURN_IN_TRANSIT.value
    execution.return_carrier = carrier.strip()
    execution.return_tracking_no = tracking_no.strip()
    execution.shipped_at = now
    ticket.return_tracking_no = tracking_no.strip()
    ticket.status = TicketStatus.EXECUTING.value
    ticket.updated_at = now
    append_audit(
        execution,
        "record_return_tracking",
        "buyer",
        note=f"{execution.return_carrier} {execution.return_tracking_no}",
    )
    db.flush()
    return execution


def confirm_receipt(
    db: Session,
    ticket_id: int,
    operator_name: str,
    *,
    received: bool,
    note: str | None = None,
) -> TicketExecution:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    execution = get_execution(db, ticket_id)
    if execution is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="执行单不存在")
    if execution.status not in RECEIVABLE_EXECUTION_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前状态不能确认收货")

    if not received:
        return _fail_execution(
            db,
            ticket,
            execution,
            f"平台验收不通过：{note or '商品未收到或不符'}",
        )

    _verify_plan_hash(ticket, execution)
    order = db.get(Order, ticket.order_id)
    if order is None:
        return _fail_execution(db, ticket, execution, "订单不存在，无法执行退款")

    now = _now()
    execution.received_at = now
    execution.status = ExecutionStatus.REFUNDING.value
    ticket.status = TicketStatus.EXECUTING.value
    ticket.updated_at = now
    append_audit(execution, "confirm_receipt", operator_name or "platform", note=note or "验收通过")

    try:
        selected_quantities = _execution_quantities(execution)
        if ticket.ticket_type == "return_refund":
            amount = scoped_refund_amount(
                order,
                execution.selected_item_ids or None,
                execution.planned_refund_amount,
                selected_quantities,
            )
            apply_after_sale_result(
                db,
                order,
                resolution="refunded",
                refund_amount=amount,
                order_item_ids=execution.selected_item_ids or None,
                item_quantities=selected_quantities,
            )
            execution.actual_refund_amount = Decimal(str(order.refund_amount))
            execution.refunded_at = now
            execution.status = ExecutionStatus.COMPLETED.value
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolution = "refunded"
            ticket.resolved_at = now
            append_audit(execution, "refund_order", "system", note=f"退款 {amount}")
        elif ticket.ticket_type in {"exchange", "repair"}:
            resolution = "exchanged" if ticket.ticket_type == "exchange" else "repaired"
            apply_after_sale_result(
                db,
                order,
                resolution=resolution,
                order_item_ids=execution.selected_item_ids or None,
                item_quantities=selected_quantities,
            )
            execution.status = ExecutionStatus.COMPLETED.value
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolution = resolution
            ticket.resolved_at = now
            append_audit(execution, "complete_after_sale", "system", note=ticket.ticket_type)
        else:
            return _fail_execution(db, ticket, execution, "不支持的执行类型")
        ticket.updated_at = now
        order.after_sale_status = "completed"
        db.flush()
        return execution
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        return _fail_execution(db, ticket, execution, f"执行失败：{exc}")


def _normalized_plan(ticket: Ticket, plan: dict[str, Any] | None) -> dict[str, Any]:
    if plan and plan.get("action"):
        return plan
    return {
        "action": ticket.ticket_type,
        "resolution": TICKET_TYPE_RESOLUTION.get(ticket.ticket_type or ""),
        "refund_amount": None,
        "requires_human_approval": False,
    }


def create_in_transit_refund_execution(
    db: Session,
    ticket: Ticket,
    plan: dict[str, Any] | None,
) -> TicketExecution:
    """在途退货退款：等待商家拦截快递，不要求买家寄回。"""
    if ticket.ticket_type != "return_refund":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="该工单不是在途退货退款")
    order = db.get(Order, ticket.order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")
    if order.shipping_status != "shipped" or order.received_at is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="订单已签收或状态已变化，请改走普通退货流程",
        )

    normalized_plan = _normalized_plan(ticket, plan)
    valid, reason = validate_plan_for_execution(ticket, normalized_plan)
    if not valid:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=reason)

    existing = get_execution(db, ticket.id)
    if existing is not None:
        return existing

    selected_ids = ticket_selected_item_ids(ticket)
    selected_quantities = ticket_selected_item_quantities(ticket)
    planned_refund = scoped_refund_amount(
        order,
        selected_ids or None,
        normalized_plan.get("refund_amount"),
        selected_quantities or None,
    )
    now = _now()
    execution = TicketExecution(
        ticket_id=ticket.id,
        execution_type=ExecutionType.IN_TRANSIT_REFUND.value,
        status=ExecutionStatus.AWAITING_INTERCEPT.value,
        plan_hash=make_plan_hash(normalized_plan, selected_ids, selected_quantities or None),
        selected_item_ids=selected_ids,
        selected_item_quantities=_quantities_json(selected_quantities),
        planned_refund_amount=planned_refund,
        requested_at=now,
        audit_history=[],
    )
    append_audit(execution, "request_intercept", "buyer", note="买家选择拦截物流退货退款")
    db.add(execution)

    ticket.status = TicketStatus.EXECUTING.value
    ticket.feedback_result = "satisfied"
    ticket.escalation_reason = None
    ticket.updated_at = now
    order.after_sale_status = "processing"
    db.flush()
    return execution


def mark_intercept_result(
    db: Session,
    execution: TicketExecution,
    *,
    success: bool,
    actor: str,
    note: str | None = None,
) -> TicketExecution:
    """商家确认快递拦截结果。失败时提示买家拒收，不立即转人工。"""
    if execution.status != ExecutionStatus.AWAITING_INTERCEPT.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前执行单不在待拦截状态")

    ticket = db.get(Ticket, execution.ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    order = db.get(Order, ticket.order_id)
    now = _now()

    if success:
        execution.status = ExecutionStatus.RETURN_IN_TRANSIT.value
        execution.shipped_at = now
        if order is not None:
            execution.return_carrier = order.logistics_company
            execution.return_tracking_no = order.tracking_no
            ticket.return_tracking_no = order.tracking_no
        ticket.status = TicketStatus.EXECUTING.value
        append_audit(execution, "merchant_intercept_success", actor, note=note or "商家已确认拦截快递")
    else:
        execution.status = ExecutionStatus.INTERCEPT_FAILED.value
        execution.failed_reason = "物流拦截未成功，请拒收包裹；包裹退回商家后将为您退款。"
        ticket.status = TicketStatus.EXECUTING.value
        ticket.ai_reply = "物流拦截未成功，请拒收包裹；包裹退回商家后系统会自动为您退款。"
        append_audit(execution, "merchant_intercept_failure", actor, note=note or "拦截失败，提示买家拒收")

    ticket.updated_at = now
    db.flush()
    return execution


def create_direct_execution(
    db: Session,
    ticket: Ticket,
    plan: dict[str, Any] | None,
    result: dict[str, Any],
) -> TicketExecution | None:
    """记录已直接完成的退款/取消执行，便于审计。"""
    execution_type = execution_type_for_ticket(ticket.ticket_type)
    if execution_type not in {"refund_only", "cancel_order"}:
        return None
    existing = get_execution(db, ticket.id)
    if existing is not None:
        return existing
    selected_ids = ticket_selected_item_ids(ticket)
    selected_quantities = ticket_selected_item_quantities(ticket)
    now = _now()
    execution = TicketExecution(
        ticket_id=ticket.id,
        execution_type=execution_type,
        status=ExecutionStatus.COMPLETED.value,
        plan_hash=make_plan_hash(plan, selected_ids, selected_quantities or None),
        selected_item_ids=selected_ids,
        selected_item_quantities=_quantities_json(selected_quantities),
        planned_refund_amount=Decimal(str(result.get("refund_amount") or 0)),
        actual_refund_amount=Decimal(str(result.get("refund_amount") or 0)),
        requested_at=now,
        refunded_at=now,
        audit_history=[],
    )
    approval_policy = result.get("approval_policy")
    audit_note = f"{execution_type}:{approval_policy}" if approval_policy else execution_type
    append_audit(execution, "direct_execute", "system", note=audit_note)
    db.add(execution)
    db.flush()
    return execution


def cancel_execution_for_ticket(db: Session, ticket: Ticket) -> None:
    execution = get_execution(db, ticket.id)
    if execution is None:
        return
    if execution.status == ExecutionStatus.CANCELLED.value:
        return
    if execution.status not in CANCELLABLE_EXECUTION_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="商品已寄回或执行已开始，不能直接取消售后",
        )
    execution.status = ExecutionStatus.CANCELLED.value
    append_audit(execution, "cancel_execution", "buyer", note="用户取消售后")
    db.flush()


__all__ = [
    "get_execution",
    "create_execution_for_confirmation",
    "create_in_transit_refund_execution",
    "mark_intercept_result",
    "record_return_shipment",
    "confirm_receipt",
    "create_direct_execution",
    "cancel_execution_for_ticket",
]
