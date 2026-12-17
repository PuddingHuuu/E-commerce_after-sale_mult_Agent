# -*- coding: utf-8 -*-
"""商家退货处理：在途退货的拦截与收货确认。"""
from __future__ import annotations

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.privacy import mask_phone
from app.execution.service import confirm_receipt, mark_intercept_result
from app.execution.state import ExecutionStatus
from app.models import Merchant, Order, Ticket, TicketExecution
from app.order_ops.selection import ticket_effective_items_with_quantities


def _load_execution(
    db: Session, execution_id: int, merchant: Merchant
) -> tuple[TicketExecution, Ticket, Order]:
    execution = db.get(TicketExecution, execution_id)
    if execution is None or execution.execution_type != "in_transit_refund":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="退货执行单不存在")
    ticket = db.get(Ticket, execution.ticket_id)
    order = db.get(Order, ticket.order_id) if ticket else None
    if ticket is None or order is None or order.shop_id != merchant.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="退货执行单不存在")
    return execution, ticket, order


def return_execution_to_dict(
    execution: TicketExecution,
    ticket: Ticket,
    order: Order,
) -> dict[str, Any]:
    pairs = ticket_effective_items_with_quantities(ticket)
    if execution.selected_item_ids:
        selected_ids = {int(item_id) for item_id in execution.selected_item_ids}
        filtered = [(item, qty) for item, qty in pairs if item.id in selected_ids]
        if filtered:
            pairs = filtered
    if not pairs:
        pairs = [(item, int(item.quantity or 0)) for item in (order.items or [])]
    quantity_map: dict[int, int] = {}
    raw_quantities = execution.selected_item_quantities
    if isinstance(raw_quantities, dict):
        for item_id, quantity in raw_quantities.items():
            try:
                quantity_map[int(item_id)] = int(quantity)
            except (TypeError, ValueError):
                continue
    return {
        "id": execution.id,
        "ticket_id": ticket.id,
        "ticket_no": ticket.ticket_no,
        "order_no": order.order_no,
        "order_status": order.order_status,
        "status": execution.status,
        "items": [
            {
                "product_name": item.product_name,
                "sku_spec": item.sku_spec,
                "quantity": quantity_map.get(item.id, qty),
            }
            for item, qty in pairs
        ],
        "planned_refund_amount": execution.planned_refund_amount,
        "logistics_company": order.logistics_company,
        "tracking_no": order.tracking_no,
        "return_tracking_no": execution.return_tracking_no,
        "buyer_note": mask_phone(ticket.description[:500]),
        "failed_reason": execution.failed_reason,
        "requested_at": execution.requested_at,
        "received_at": execution.received_at,
        "refunded_at": execution.refunded_at,
        "audit_history": execution.audit_history or [],
    }


def list_merchant_return_executions(
    db: Session,
    merchant: Merchant,
    *,
    status_filter: str | None = None,
) -> list[dict[str, Any]]:
    value = (status_filter or "").strip()
    allowed = {item.value for item in ExecutionStatus}
    if value and value not in allowed:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法的执行状态")

    stmt = (
        select(TicketExecution)
        .join(Ticket, Ticket.id == TicketExecution.ticket_id)
        .join(Order, Order.id == Ticket.order_id)
        .where(
            Order.shop_id == merchant.id,
            TicketExecution.execution_type == "in_transit_refund",
        )
    )
    if value:
        stmt = stmt.where(TicketExecution.status == value)
    executions = db.scalars(
        stmt.order_by(TicketExecution.requested_at.desc()).limit(100)
    ).all()
    result = []
    for execution in executions:
        ticket = db.get(Ticket, execution.ticket_id)
        order = db.get(Order, ticket.order_id) if ticket else None
        if ticket is not None and order is not None:
            result.append(return_execution_to_dict(execution, ticket, order))
    return result


def intercept_return_execution(
    db: Session,
    execution_id: int,
    merchant: Merchant,
    *,
    success: bool,
    note: str | None = None,
) -> dict[str, Any]:
    execution, ticket, order = _load_execution(db, execution_id, merchant)
    mark_intercept_result(
        db,
        execution,
        success=success,
        actor=f"merchant:{merchant.store_name}",
        note=note,
    )
    db.commit()
    db.refresh(execution)
    return return_execution_to_dict(execution, ticket, order)


def confirm_return_execution_receipt(
    db: Session,
    execution_id: int,
    merchant: Merchant,
    *,
    received: bool,
    note: str | None = None,
) -> dict[str, Any]:
    execution, ticket, order = _load_execution(db, execution_id, merchant)
    receivable = {
        ExecutionStatus.RETURN_IN_TRANSIT.value,
        ExecutionStatus.INTERCEPT_FAILED.value,
        ExecutionStatus.PENDING_RECEIPT.value,
    }
    if execution.status not in receivable:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前状态不能确认收货")
    confirm_receipt(
        db,
        ticket.id,
        f"merchant:{merchant.store_name}",
        received=received,
        note=note,
    )
    db.commit()
    db.refresh(execution)
    db.refresh(ticket)
    return return_execution_to_dict(execution, ticket, order)


__all__ = [
    "confirm_return_execution_receipt",
    "intercept_return_execution",
    "list_merchant_return_executions",
]
