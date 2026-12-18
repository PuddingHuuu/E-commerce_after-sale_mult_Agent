# -*- coding: utf-8 -*-
"""LangGraph 工单运行器，负责后台处理工单并做异常兜底转人工。"""
from __future__ import annotations

import logging
from functools import lru_cache
from typing import Any

from app.agents.graph.builder import build_after_sale_graph
from app.agents.graph.state import GRAPH_VERSION
from app.agents.graph.tracing import configure_langsmith
from app.core.constants import TicketStatus
from app.db.session import open_session
from app.models import Order, Ticket
from app.order_ops.context import hydrate_ticket_context, is_valid_ticket_context
from app.order_ops.selection import ticket_requested_scope
from app.services.conversation_service import transfer_ticket_to_human

logger = logging.getLogger(__name__)

HANDOFF_REPLY = (
    "亲，您反馈的情况需要人工客服进一步核实处理，"
    "这边已经为您转接，请稍等片刻，客服会尽快与您联系～"
)


@lru_cache(maxsize=1)
def get_graph():
    return build_after_sale_graph()


def fallback_handoff(ticket_id: int, reason: str) -> None:
    db = open_session()
    try:
        ticket = db.get(Ticket, ticket_id)
        if ticket is None or ticket.status in {
            TicketStatus.RESOLVED.value,
            TicketStatus.CLOSED.value,
            TicketStatus.CANCELLED.value,
            TicketStatus.WAITING_MERCHANT.value,
        }:
            return
        ticket.status = TicketStatus.WAITING_HUMAN.value
        ticket.escalation_reason = reason[:500]
        if not ticket.ai_reply:
            ticket.ai_reply = HANDOFF_REPLY
        try:
            transfer_ticket_to_human(db, ticket, reason)
        except Exception:
            logger.exception("LangGraph 兜底转人工失败 ticket=%s", ticket_id)
        db.commit()
    finally:
        db.close()


def process_ticket(ticket_id: int) -> None:
    configure_langsmith()
    db = open_session()
    try:
        ticket = db.get(Ticket, ticket_id)
        if ticket is None or ticket.status != TicketStatus.AI_PROCESSING.value:
            return
        requested_scope = ticket_requested_scope(ticket)
        state: dict[str, Any] = {
            "ticket_id": ticket.id,
            "ticket_no": ticket.ticket_no,
            "order_id": ticket.order_id,
            "order_item_ids": [item_id for item_id, _ in requested_scope],
            "order_item_quantities": {
                item_id: qty for item_id, qty in requested_scope
            },
            "customer_id": ticket.customer_id,
            "description": ticket.description,
            "expected_resolution": ticket.expected_resolution,
            "graph_version": GRAPH_VERSION,
            "errors": [],
            "retry_count": 0,
            "timings": {},
        }
        ticket_context = ticket.input_context_json
        if is_valid_ticket_context(ticket_context):
            order = db.get(Order, ticket.order_id)
            hydrated = hydrate_ticket_context(ticket_context, order)
            if hydrated is not None:
                order_facts, products = hydrated
                state["order_facts"] = order_facts
                state["products"] = products
    finally:
        db.close()

    config = {
        "run_name": f"after-sale-ticket-{ticket_id}",
        "tags": ["after-sale", "langgraph"],
        "metadata": {
            "ticket_id": ticket_id,
            "order_id": state.get("order_id"),
            "graph_version": GRAPH_VERSION,
        },
        "recursion_limit": 50,
    }

    try:
        logger.info(
            "LangGraph 开始处理 ticket=%s order=%s static_context=%s",
            ticket_id,
            state.get("order_id"),
            bool(state.get("order_facts") and state.get("products") is not None),
        )
        get_graph().invoke(state, config=config)
        logger.info("LangGraph 处理结束 ticket=%s", ticket_id)
    except Exception as exc:
        logger.exception("LangGraph 处理异常 ticket=%s", ticket_id)
        fallback_handoff(ticket_id, f"LangGraph 处理异常：{exc}")


__all__ = ["process_ticket", "get_graph", "fallback_handoff"]
