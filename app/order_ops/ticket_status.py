# -*- coding: utf-8 -*-
"""工单状态与订单售后状态的统一计算。"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import TicketStatus
from app.models import Order, Ticket

# 仍占用订单售后流程的工单状态，可用于取消校验和订单售后状态回算
ACTIVE_TICKET_STATUSES = frozenset(
    {
        TicketStatus.AI_PROCESSING.value,
        TicketStatus.AWAITING_CLARIFICATION.value,
        TicketStatus.AWAITING_FEEDBACK.value,
        TicketStatus.WAITING_HUMAN.value,
        TicketStatus.HUMAN_PROCESSING.value,
        TicketStatus.WAITING_MERCHANT.value,
        TicketStatus.EXECUTING.value,
    }
)


def refresh_order_after_sale_status(db: Session, order: Order) -> None:
    """按订单下所有工单回算售后状态。

    优先级：进行中 > 已拒绝 > 已完成 > 无售后。
    已拒绝优先于已完成，保证同订单既有已解决又有被拒工单时不会把拒绝结果覆盖成完成。
    """
    tickets = db.scalars(select(Ticket).where(Ticket.order_id == order.id)).all()
    if any(ticket.status in ACTIVE_TICKET_STATUSES for ticket in tickets):
        order.after_sale_status = "processing"
    elif any(ticket.resolution == "rejected" for ticket in tickets):
        order.after_sale_status = "rejected"
    elif any(ticket.status == TicketStatus.RESOLVED.value for ticket in tickets):
        order.after_sale_status = "completed"
    else:
        order.after_sale_status = "none"


__all__ = ["ACTIVE_TICKET_STATUSES", "refresh_order_after_sale_status"]
