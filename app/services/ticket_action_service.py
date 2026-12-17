# -*- coding: utf-8 -*-
"""买家替代方案的选择、确认预览与执行入口。"""
from __future__ import annotations

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.constants import TicketStatus
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.execution.safety import scoped_refund_amount
from app.execution.service import (
    create_execution_for_confirmation,
    create_in_transit_refund_execution,
)
from app.models import Order, Ticket
from app.order_ops.selection import (
    is_full_item_selection,
    ticket_effective_items_with_quantities,
    ticket_selected_item_ids,
    ticket_selected_item_quantities,
)
from app.order_ops.ticket_status import refresh_order_after_sale_status
from app.schemas.ticket import TicketOut
from app.services import ticket_service
from app.services.conversation_service import transfer_ticket_to_human


def _parse_time(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def _plan_for(option: dict[str, Any]) -> dict[str, Any]:
    ticket_type = str(option.get("ticket_type") or "other")
    return {
        "action": ticket_type,
        "resolution": TICKET_TYPE_RESOLUTION.get(ticket_type),
        "refund_amount": None,
        "requires_human_approval": False,
    }


def _money_text(value: Any) -> str:
    return f"{Decimal(str(value or 0)):.2f}"


def _preview_steps(
    option: dict[str, Any],
    *,
    unshipped: bool = False,
    full_selection: bool = True,
) -> tuple[list[str], list[str]]:
    kind = option.get("kind")
    ticket_type = option.get("ticket_type")
    execution_type = option.get("execution_type")

    if kind == "guidance":
        return (
            ["关闭本次售后申请", "按指引重新提交或等待后续处理"],
            ["本次选择不会修改订单，也不会产生退款。"],
        )
    if kind == "human":
        return (
            ["转接平台人工客服", "客服核实订单和物流后继续处理"],
            ["转人工后由平台客服跟进，可能需要等待接入。"],
        )
    if execution_type == "in_transit_refund":
        return (
            [
                "提交拦截申请",
                "商家/快递尝试拦截包裹",
                "拦截失败时请拒收包裹",
                "商家确认收到退回商品",
                "系统自动原路退款",
            ],
            [
                "拦截不保证成功；若拦截失败，请拒收包裹。",
                "退款金额以实际选中商品为准。",
                "确认前不会修改订单，也不会发起退款。",
            ],
        )
    if ticket_type == "return_refund":
        return (
            ["创建退货执行单", "按页面提示寄回商品", "平台确认收货", "系统自动退款"],
            [
                "需在退货时限内寄回，退回运费按售后规则承担。",
                "确认前不会修改订单。",
            ],
        )
    if ticket_type == "refund_only":
        if unshipped and full_selection:
            return (
                ["取消订单", "原路退款", "订单售后完成"],
                ["确认后系统将直接取消订单并原路退款，无需人工审核。"],
            )
        if unshipped:
            return (
                ["退还所选商品", "原路退款", "其余商品继续发货"],
                ["确认后系统将直接退还所选商品金额，其他商品不受影响。"],
            )
        return (
            ["取消订单", "原路退款", "订单售后完成"],
            ["退款超过自动审核额度时会转人工审核。"],
        )
    if ticket_type == "cancel_order":
        return (
            ["关闭订单", "不会产生任何扣款"],
            ["仅适用于未付款订单。"],
        )
    return (
        ["按所选方案处理"],
        ["确认前不会执行任何订单变更。"],
    )


def _preview_for(
    ticket: Ticket,
    order: Order | None,
    option: dict[str, Any],
    *,
    expires_at: datetime,
) -> dict[str, Any]:
    effective_pairs = ticket_effective_items_with_quantities(ticket)
    if effective_pairs:
        items = [item for item, _ in effective_pairs]
    else:
        items = list(ticket.selected_items or (order.items if order else []) or [])
    selected_ids = ticket_selected_item_ids(ticket)
    item_quantities = ticket_selected_item_quantities(ticket)
    unshipped = bool(order is not None and order.shipping_status == "unshipped")
    full_selection = (
        is_full_item_selection(order, selected_ids, item_quantities or None)
        if order is not None
        else True
    )
    planned_refund: str | None = None
    if order is not None and option.get("kind") == "execute":
        ticket_type = option.get("ticket_type")
        if ticket_type == "refund_only":
            planned_refund = _money_text(
                order.paid_amount
                if full_selection
                else scoped_refund_amount(
                    order,
                    selected_ids or None,
                    None,
                    item_quantities or None,
                )
            )
        elif ticket_type == "return_refund":
            planned_refund = _money_text(
                scoped_refund_amount(
                    order,
                    selected_ids or None,
                    None,
                    item_quantities or None,
                )
            )
        elif ticket_type == "cancel_order":
            planned_refund = _money_text(0)
    steps, warnings = _preview_steps(
        option,
        unshipped=unshipped,
        full_selection=full_selection,
    )
    return {
        "title": option.get("label") or "处理方案",
        "summary": option.get("description") or "",
        "order_no": order.order_no if order else None,
        "items": [
            {
                "product_name": item.product_name,
                "sku_spec": item.sku_spec,
                "quantity": item_quantities.get(item.id, item.quantity),
            }
            for item in items
        ],
        "planned_refund_amount": planned_refund,
        "steps": steps,
        "warnings": warnings,
        "expires_at": expires_at.isoformat(timespec="seconds"),
    }


def _load_ticket(db: Session, customer_id: int, ticket_id: int) -> Ticket:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    return ticket


def _options(ticket: Ticket) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    data = dict(ticket.ai_result_json or {})
    proposal = data.get("proposed_actions") or {}
    return data, list(proposal.get("options") or [])


def select_ticket_action(
    db: Session,
    customer_id: int,
    ticket_id: int,
    option_key: str,
) -> TicketOut:
    """记录买家选择并生成确认预览，不执行任何订单动作。"""
    ticket_service.expire_due_action_proposals(
        db, customer_id=customer_id, ticket_id=ticket_id
    )
    ticket = _load_ticket(db, customer_id, ticket_id)
    data, options = _options(ticket)
    proposal = data.get("proposed_actions") or {}
    if not options:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前工单没有可选方案")
    if proposal.get("status") == "expired":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="方案已超时关闭，请重新提交售后")
    if ticket.status != TicketStatus.AWAITING_FEEDBACK.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前工单不处于待选择方案状态")

    selected = data.get("selected_action") or {}
    if selected.get("status") == "confirmed":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="方案已确认执行，不能重新选择")

    option = next((item for item in options if item.get("key") == option_key), None)
    if option is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="未知的处理方案")

    now = datetime.now()
    expires_at = now + timedelta(minutes=settings.action_proposal_timeout_minutes)
    data["selected_action"] = {
        "key": option.get("key"),
        "status": "pending_confirmation",
        "kind": option.get("kind"),
        "ticket_type": option.get("ticket_type"),
        "resolution": option.get("resolution"),
        "label": option.get("label"),
        "selected_at": now.isoformat(timespec="seconds"),
        "expires_at": expires_at.isoformat(timespec="seconds"),
        "preview": _preview_for(
            ticket,
            db.get(Order, ticket.order_id),
            option,
            expires_at=expires_at,
        ),
    }
    ticket.ai_result_json = dict(data)
    ticket.updated_at = now
    db.commit()
    db.refresh(ticket)
    return ticket_service.get_buyer_ticket(db, customer_id, ticket_id)


def confirm_ticket_action(
    db: Session,
    customer_id: int,
    ticket_id: int,
) -> tuple[TicketOut, int | None]:
    """确认执行当前待确认方案。"""
    ticket_service.expire_due_action_proposals(
        db, customer_id=customer_id, ticket_id=ticket_id
    )
    ticket = _load_ticket(db, customer_id, ticket_id)
    data, options = _options(ticket)
    selected = data.get("selected_action") or {}

    if selected.get("status") == "confirmed":
        return (
            ticket_service.get_buyer_ticket(db, customer_id, ticket_id),
            selected.get("conversation_id"),
        )
    if selected.get("status") == "expired":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="方案已超时关闭，请重新提交售后")
    if selected.get("status") != "pending_confirmation":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="请先选择处理方案")
    if ticket.status != TicketStatus.AWAITING_FEEDBACK.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前工单不处于待确认方案状态")

    expires_at = _parse_time(selected.get("expires_at"))
    if expires_at is not None and datetime.now() > expires_at:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="方案已超时关闭，请重新提交售后")

    option = next((item for item in options if item.get("key") == selected.get("key")), None)
    if option is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="所选方案已失效")

    order = db.get(Order, ticket.order_id)
    kind = option.get("kind")
    conversation_id: int | None = None
    execution_id: int | None = None

    if kind == "human":
        ticket.feedback_result = "dissatisfied"
        conversation = transfer_ticket_to_human(
            db, ticket, f"用户选择转人工：{option.get('label') or '替代方案'}"
        )
        conversation_id = conversation.id
    elif kind == "guidance":
        ticket.feedback_result = "satisfied"
        ticket.ticket_type = str(option.get("ticket_type") or "other")
        ticket.status = TicketStatus.RESOLVED.value
        ticket.resolution = option.get("resolution") or "closed"
        ticket.resolved_at = datetime.now()
        ticket.updated_at = datetime.now()
        ticket.escalation_reason = None
        ticket.ai_reply = (
            f"已记录您的选择：{option.get('label') or '操作指引'}。"
            f"{option.get('description') or ''}"
        )
        if order is not None:
            refresh_order_after_sale_status(db, order)
    elif kind == "execute":
        ticket.ticket_type = str(option.get("ticket_type") or "other")
        plan = _plan_for(option)
        ticket_result = dict(data.get("ticket_result") or {})
        ticket_result["order_update_plan"] = plan
        ticket_result["resolution"] = plan.get("resolution")
        data["ticket_result"] = ticket_result
        ticket.ai_result_json = data

        if option.get("execution_type") == "in_transit_refund":
            try:
                execution = create_in_transit_refund_execution(db, ticket, plan)
            except HTTPException as exc:
                if exc.status_code != status.HTTP_409_CONFLICT:
                    raise
                # 选择期间订单已签收：退化为普通退货执行
                execution = create_execution_for_confirmation(db, ticket, plan)
            execution_id = execution.id
        elif ticket.ticket_type == "return_refund":
            execution = create_execution_for_confirmation(db, ticket, plan)
            execution_id = execution.id
        elif ticket.ticket_type in {"refund_only", "cancel_order"}:
            conversation_id = ticket_service.apply_confirmed_satisfied_plan(db, ticket)
        else:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="暂不支持该处理方案")
    else:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="未知的处理方案")

    current = dict(ticket.ai_result_json or {})
    selected_payload = dict(current.get("selected_action") or selected)
    selected_payload["status"] = "confirmed"
    selected_payload["confirmed_at"] = datetime.now().isoformat(timespec="seconds")
    if execution_id is not None:
        selected_payload["execution_id"] = execution_id
    if conversation_id is not None:
        selected_payload["conversation_id"] = conversation_id
    current["selected_action"] = selected_payload
    ticket.ai_result_json = current
    db.commit()
    db.refresh(ticket)
    return ticket_service.get_buyer_ticket(db, customer_id, ticket_id), conversation_id


__all__ = ["confirm_ticket_action", "select_ticket_action"]
