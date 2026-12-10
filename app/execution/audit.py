# -*- coding: utf-8 -*-
"""售后执行单审计记录。"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.execution.safety import make_plan_hash
from app.execution.state import ExecutionStatus, ExecutionType
from app.models import Ticket, TicketExecution


def append_audit(
    execution: TicketExecution,
    action: str,
    actor: str,
    *,
    result: str = "success",
    note: str | None = None,
    at: datetime | None = None,
) -> None:
    history = list(execution.audit_history or [])
    history.append(
        {
            "action": action,
            "actor": actor,
            "result": result,
            "note": note,
            "at": (at or datetime.now()).isoformat(timespec="seconds"),
        }
    )
    execution.audit_history = history


def create_order_modify_execution(
    db: Session,
    ticket: Ticket,
    *,
    plan: dict[str, Any],
    item_ids: list[int],
    actor: str,
    accept_note: str,
    apply_note: str,
    now: datetime,
) -> TicketExecution:
    """为商家确认后的订单修改记录一条已完成的执行审计。"""
    existing = db.scalar(select(TicketExecution).where(TicketExecution.ticket_id == ticket.id))
    if existing is not None:
        return existing

    execution = TicketExecution(
        ticket_id=ticket.id,
        execution_type=ExecutionType.ORDER_MODIFY.value,
        status=ExecutionStatus.COMPLETED.value,
        plan_hash=make_plan_hash(plan, item_ids),
        selected_item_ids=item_ids or None,
        requested_at=now,
        audit_history=[],
    )
    append_audit(execution, "merchant_accept", actor, note=accept_note, at=now)
    append_audit(execution, "apply_order_modify", "system", note=apply_note, at=now)
    db.add(execution)
    return execution


__all__ = ["append_audit", "create_order_modify_execution"]
