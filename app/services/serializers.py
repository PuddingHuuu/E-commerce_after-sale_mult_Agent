from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Conversation,
    ConversationMessage,
    Merchant,
    Order,
    Ticket,
    User,
)
from app.schemas.conversation import (
    ConversationSummaryOut,
    MerchantOptionOut,
    MessageOut,
)
from app.schemas.order import OrderAdminOut, OrderOut, OrderItemOut
from app.core.constants import workflow_step_kinds, workflow_steps
from app.order_ops.selection import ticket_effective_items_with_quantities
from app.schemas.ticket import (
    AgentRunOut,
    ExecutionOut,
    MerchantConfirmationOut,
    TicketAdminOut,
    TicketOrderOut,
    TicketOut,
    TicketSelectedItemOut,
)


def order_product_text(order: Order) -> tuple[str, str | None]:
    if not order.items:
        return "商品订单", None
    first = order.items[0]
    return first.product_name, first.sku_spec


def order_product_summary(order: Order) -> tuple[str, str | None, int]:
    """订单级商品摘要：多商品时用「首个商品 等N件商品」避免只显示第一个商品。"""
    items = order.items or []
    if not items:
        return "商品订单", None, 0
    if len(items) == 1:
        first = items[0]
        return first.product_name, first.sku_spec, 1
    return f"{items[0].product_name} 等{len(items)}件商品", None, len(items)


def _after_sale_summary(order: Order) -> tuple[str | None, str | None, str | None]:
    tickets = list(getattr(order, "tickets", None) or [])
    resolved = [ticket for ticket in tickets if ticket.resolution]
    if resolved:
        latest = max(resolved, key=lambda ticket: ticket.updated_at or ticket.created_at)
        return latest.resolution, latest.ticket_type, latest.ticket_no
    if order.payment_status == "refunded" or Decimal(order.refund_amount or 0) > 0:
        return "refunded", None, None
    if order.after_sale_status == "rejected":
        return "rejected", None, None
    return None, None, None


def serialize_order(order: Order) -> OrderOut:
    after_sale_result, after_sale_ticket_type, after_sale_ticket_no = _after_sale_summary(order)
    return OrderOut(
        id=order.id,
        order_no=order.order_no,
        user_id=order.user_id,
        shop_id=order.shop_id,
        order_status=order.order_status,
        payment_status=order.payment_status,
        shipping_status=order.shipping_status,
        after_sale_status=order.after_sale_status,
        after_sale_result=after_sale_result,
        after_sale_ticket_type=after_sale_ticket_type,
        after_sale_ticket_no=after_sale_ticket_no,
        currency=order.currency,
        goods_amount=order.goods_amount,
        discount_amount=order.discount_amount,
        freight_amount=order.freight_amount,
        payable_amount=order.payable_amount,
        paid_amount=order.paid_amount,
        refund_amount=order.refund_amount,
        payment_method=order.payment_method,
        order_source=order.order_source,
        buyer_note=order.buyer_note,
        cancel_reason=order.cancel_reason,
        receiver_name=order.receiver_name,
        receiver_phone=order.receiver_phone,
        receiver_city=order.receiver_city,
        receiver_address=order.receiver_address,
        logistics_company=order.logistics_company,
        tracking_no=order.tracking_no,
        item_count=order.item_count,
        paid_at=order.paid_at,
        shipped_at=order.shipped_at,
        received_at=order.received_at,
        completed_at=order.completed_at,
        cancelled_at=order.cancelled_at,
        created_at=order.created_at,
        updated_at=order.updated_at,
        items=[OrderItemOut.model_validate(item) for item in order.items],
    )


def serialize_admin_order(db: Session, order: Order) -> OrderAdminOut:
    base = serialize_order(order)
    customer = db.get(User, order.user_id)
    tickets = db.scalars(
        select(Ticket).where(Ticket.order_id == order.id).order_by(Ticket.updated_at.desc())
    ).all()
    latest = tickets[0] if tickets else None
    return OrderAdminOut(
        **base.model_dump(),
        customer_name=customer.display_name if customer else None,
        customer_phone=customer.phone if customer else None,
        ticket_count=len(tickets),
        latest_ticket_no=latest.ticket_no if latest else None,
        latest_ticket_status=latest.status if latest else None,
    )


def _ticket_order(order: Order | None) -> TicketOrderOut | None:
    if order is None:
        return None
    name, spec, item_count = order_product_summary(order)
    return TicketOrderOut(
        id=order.id,
        order_no=order.order_no,
        order_status=order.order_status,
        product_name=name,
        product_spec=spec,
        item_count=item_count,
        amount=f"{Decimal(order.payable_amount):.2f}",
    )


def _token_usage(ticket: Ticket) -> dict[str, Any]:
    prompt = 0
    completion = 0
    by_agent: dict[str, dict[str, int]] = {}
    for run in ticket.agent_runs:
        run_prompt = int(run.prompt_tokens or 0)
        run_completion = int(run.completion_tokens or 0)
        prompt += run_prompt
        completion += run_completion
        if run_prompt or run_completion:
            entry = by_agent.setdefault(
                run.agent_name,
                {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            )
            entry["prompt_tokens"] += run_prompt
            entry["completion_tokens"] += run_completion
            entry["total_tokens"] += run_prompt + run_completion
    usage = (ticket.ai_result_json or {}).get("llm_usage") or {}
    llm_calls = int(usage.get("llm_calls") or 0)
    if not llm_calls:
        llm_calls = sum(1 for run in ticket.agent_runs if (run.prompt_tokens or run.completion_tokens))
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": prompt + completion,
        "llm_calls": llm_calls,
        "by_agent": by_agent,
    }


def serialize_ticket(ticket: Ticket, order: Order | None = None) -> TicketOut:
    target_order = order or ticket.order
    return TicketOut(
        id=ticket.id,
        ticket_no=ticket.ticket_no,
        subject=ticket.subject,
        description=ticket.description,
        expected_resolution=ticket.expected_resolution,
        target_spec=ticket.target_spec,
        category=ticket.category,
        problem_type=ticket.problem_type,
        ticket_type=ticket.ticket_type,
        resolution=ticket.resolution,
        return_tracking_no=ticket.return_tracking_no,
        operator_note=ticket.operator_note,
        workflow_step=ticket.workflow_step or 0,
        workflow_steps=workflow_steps(ticket.ticket_type),
        workflow_step_kinds=workflow_step_kinds(ticket.ticket_type),
        workflow_history=ticket.workflow_history or [],
        confidence=ticket.confidence,
        status=ticket.status,
        priority=ticket.priority,
        ai_reply=ticket.ai_reply,
        ai_result_json=ticket.ai_result_json,
        escalation_reason=ticket.escalation_reason,
        feedback_result=ticket.feedback_result,
        feedback_reason=ticket.feedback_reason,
        conversation_id=ticket.conversation_id,
        created_at=ticket.created_at,
        updated_at=ticket.updated_at,
        resolved_at=ticket.resolved_at,
        order=_ticket_order(target_order),
        selected_order_items=[
            TicketSelectedItemOut(
                id=item.id,
                product_name=item.product_name,
                sku_spec=item.sku_spec,
                quantity=item.quantity,
                selected_quantity=qty,
                pay_amount=item.pay_amount,
                refund_quantity=item.refund_quantity,
                refund_amount=item.refund_amount,
            )
            for item, qty in ticket_effective_items_with_quantities(ticket)
        ],
        execution=ExecutionOut.model_validate(ticket.execution) if ticket.execution else None,
        merchant_confirmation=(
            MerchantConfirmationOut.model_validate(ticket.merchant_confirmation)
            if ticket.merchant_confirmation
            else None
        ),
        agent_runs=[AgentRunOut.model_validate(run) for run in ticket.agent_runs],
        token_usage=_token_usage(ticket),
    )


def serialize_admin_ticket(db: Session, ticket: Ticket) -> TicketAdminOut:
    base = serialize_ticket(ticket)
    customer = db.get(User, ticket.customer_id)
    assignee = db.get(User, ticket.assignee_id) if ticket.assignee_id else None
    conversation = db.get(Conversation, ticket.conversation_id) if ticket.conversation_id else None
    return TicketAdminOut(
        **base.model_dump(),
        customer_id=ticket.customer_id,
        customer_name=customer.display_name if customer else "—",
        customer_phone=customer.phone if customer else None,
        assignee_id=ticket.assignee_id,
        assignee_name=assignee.display_name if assignee else None,
        linked_conversation_status=conversation.status if conversation else None,
    )


def _sender_name(db: Session, message: ConversationMessage, conversation: Conversation) -> str | None:
    if message.sender_type == "customer":
        customer = db.get(User, message.sender_id or conversation.customer_id)
        return customer.display_name if customer else None
    if message.sender_type == "platform":
        platform_user = db.get(User, message.sender_id) if message.sender_id else None
        return platform_user.display_name if platform_user else "平台客服"
    if message.sender_type == "merchant":
        merchant_user = db.get(User, message.sender_id) if message.sender_id else None
        if merchant_user:
            merchant = db.scalar(select(Merchant).where(Merchant.user_id == merchant_user.id))
            return merchant.store_name if merchant else merchant_user.display_name
        return "商家客服"
    return None


def serialize_message(
    db: Session,
    message: ConversationMessage,
    conversation: Conversation,
) -> MessageOut:
    return MessageOut(
        id=message.id,
        conversation_id=message.conversation_id,
        sender_type=message.sender_type,
        sender_id=message.sender_id,
        sender_name=_sender_name(db, message, conversation),
        content=message.content,
        created_at=message.created_at,
    )


def serialize_conversation(
    db: Session,
    conversation: Conversation,
    *,
    for_merchant: bool = False,
    include_tickets: bool = True,
) -> ConversationSummaryOut:
    customer = db.get(User, conversation.customer_id)
    order = db.get(Order, conversation.order_id) if conversation.order_id else None
    product_name, _ = order_product_text(order) if order else (None, None)
    agent = db.get(User, conversation.assigned_agent_id) if conversation.assigned_agent_id else None
    merchant = db.scalar(select(Merchant).where(Merchant.id == conversation.merchant_id)) if conversation.merchant_id else None
    tickets = db.scalars(
        select(Ticket)
        .where(Ticket.conversation_id == conversation.id)
        .order_by(Ticket.id)
    ).all()

    ticket_numbers = [
        ticket.ticket_no for ticket in tickets
    ] if include_tickets and not for_merchant else []

    return ConversationSummaryOut(
        id=conversation.id,
        status=conversation.status,
        customer_id=conversation.customer_id,
        customer_name=customer.display_name if customer else "消费者",
        order_id=None if for_merchant else conversation.order_id,
        order_no=None if for_merchant else (order.order_no if order else None),
        order_product=None if for_merchant else product_name,
        assigned_agent_name=agent.display_name if agent else None,
        merchant_id=conversation.merchant_id,
        merchant_name=merchant.store_name if merchant else None,
        last_message=conversation.last_message,
        ticket_numbers=ticket_numbers,
        created_at=conversation.created_at,
        updated_at=conversation.updated_at,
    )


def serialize_merchant(merchant: Merchant) -> MerchantOptionOut:
    return MerchantOptionOut(
        id=merchant.id,
        store_name=merchant.store_name,
        contact_name=merchant.contact_name,
        phone=merchant.phone,
    )
