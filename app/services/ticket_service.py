import logging
from datetime import datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import settings
from app.core.constants import (
    RESOLUTION_LABELS,
    TICKET_GROUP_STATUSES,
    TicketGroup,
    TicketStatus,
)
from app.core.input_gate import check_submission
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.execution.service import (
    cancel_execution_for_ticket,
    create_direct_execution,
    create_execution_for_confirmation,
)
from app.models import Order, Ticket, TicketOrderItem, User
from app.order_ops import (
    apply_after_sale_result,
    apply_confirmed_order_update,
    default_resolution_for_ticket_type,
    mark_after_sale_completed,
    ticket_selected_item_ids,
    ticket_selected_item_quantities,
)
from app.order_ops.confirmation import extract_order_update_plan
from app.order_ops.context import build_ticket_context
from app.order_ops.ticket_status import ACTIVE_TICKET_STATUSES, refresh_order_after_sale_status
from app.schemas.common import Page
from app.services.merchant_confirmation_service import (
    cancel_confirmation_for_ticket,
    expire_due_confirmations,
)
from app.schemas.ticket import (
    TicketAdminOut,
    TicketClarifyRequest,
    TicketCreateRequest,
    TicketFeedbackRequest,
    TicketOut,
)
from app.services.conversation_service import transfer_ticket_to_human
from app.services.serializers import serialize_admin_ticket, serialize_ticket

logger = logging.getLogger(__name__)

BUYER_ELIGIBLE_ORDER_STATUSES = (
    "pending_payment",
    "pending_shipment",
    "shipped",
    "received",
    "completed",
    "refunding",
)

# 消费者售后页的分类筛选（一个分类可包含多个工单状态）
BUYER_TICKET_GROUPS: dict[str, tuple[str, ...]] = {
    "ai_processing": (TicketStatus.AI_PROCESSING.value,),
    "awaiting_clarification": (TicketStatus.AWAITING_CLARIFICATION.value,),
    "awaiting_feedback": (TicketStatus.AWAITING_FEEDBACK.value,),
    "merchant": (TicketStatus.WAITING_MERCHANT.value,),
    "human": (TicketStatus.WAITING_HUMAN.value, TicketStatus.HUMAN_PROCESSING.value),
    "executing": (TicketStatus.EXECUTING.value,),
    "done": (TicketStatus.RESOLVED.value, TicketStatus.CLOSED.value),
    "cancelled": (TicketStatus.CANCELLED.value,),
}


def _new_ticket_no(ticket: Ticket, db: Session) -> str:
    db.flush()
    return f"AS{datetime.now():%Y%m%d}{ticket.id:06d}"


def create_ticket(db: Session, customer_id: int, payload: TicketCreateRequest) -> Ticket:
    order = db.get(Order, payload.order_id)
    if order is None or order.user_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")
    if order.order_status not in BUYER_ELIGIBLE_ORDER_STATUSES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="当前订单状态不可申请售后")

    items_by_id = {item.id: item for item in order.items}
    selections: list[tuple[int, int]] = []
    if payload.items:
        seen: set[int] = set()
        for selection in payload.items:
            item_id = int(selection.order_item_id)
            if item_id in seen:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品重复",
                )
            seen.add(item_id)
            item = items_by_id.get(item_id)
            if item is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品不属于该订单",
                )
            remaining = max(0, int(item.quantity or 0) - int(item.refund_quantity or 0))
            if remaining <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品已退款",
                )
            if int(selection.quantity) > remaining:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"退款数量超过可退数量（最多 {remaining} 件）",
                )
            selections.append((item_id, int(selection.quantity)))
    else:
        requested_items = list(dict.fromkeys(payload.order_item_ids or []))
        for item_id in requested_items:
            item = items_by_id.get(item_id)
            if item is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品不属于该订单",
                )
            remaining = max(0, int(item.quantity or 0) - int(item.refund_quantity or 0))
            if remaining <= 0:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="所选商品已退款",
                )
            selections.append((item_id, remaining))

    submission = check_submission(payload.description, payload.expected_resolution)
    if not submission.allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=submission.message or "提交内容无效，请重新填写",
        )

    input_context = build_ticket_context(db, order, selections)

    ticket = Ticket(
        ticket_no=f"TMP-{uuid4().hex[:12]}",
        customer_id=customer_id,
        order_id=order.id,
        subject=payload.description.strip()[:60],
        description=payload.description.strip(),
        expected_resolution=payload.expected_resolution.strip() if payload.expected_resolution else None,
        status=TicketStatus.AI_PROCESSING.value,
        priority="normal",
        input_context_json=input_context,
    )
    db.add(ticket)
    db.flush()
    ticket.ticket_no = _new_ticket_no(ticket, db)
    if selections:
        ticket.item_selections = [
            TicketOrderItem(order_item_id=item_id, quantity=quantity)
            for item_id, quantity in selections
        ]
    order.after_sale_status = "processing"
    db.commit()
    db.refresh(ticket)
    return ticket


def _buyer_hide_internal_runs(ticket_out: TicketOut) -> TicketOut:
    return ticket_out.model_copy(update={"agent_runs": []})


def _parse_proposal_time(value: object) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return None
    return parsed.replace(tzinfo=None) if parsed.tzinfo else parsed


def expire_due_action_proposals(
    db: Session,
    *,
    customer_id: int | None = None,
    ticket_id: int | None = None,
) -> int:
    """买家超过选择时限仍未选择时，自动关闭工单。"""
    now = datetime.now()
    stmt = select(Ticket).where(Ticket.status == TicketStatus.AWAITING_FEEDBACK.value)
    if customer_id is not None:
        stmt = stmt.where(Ticket.customer_id == customer_id)
    if ticket_id is not None:
        stmt = stmt.where(Ticket.id == ticket_id)

    changed = 0
    for ticket in db.scalars(stmt).all():
        data = dict(ticket.ai_result_json or {})
        proposal = dict(data.get("proposed_actions") or {})
        if not proposal.get("options"):
            continue

        selected = dict(data.get("selected_action") or {})
        if selected.get("status") == "confirmed":
            continue
        if selected and selected.get("status") not in {None, "pending_confirmation"}:
            continue

        if selected:
            # 已选中方案但尚未确认：确认时限从选择时重新计算
            expires_at = _parse_proposal_time(selected.get("expires_at"))
            if expires_at is None:
                base = ticket.updated_at or ticket.created_at or now
                expires_at = base + timedelta(minutes=settings.action_proposal_timeout_minutes)
                selected["expires_at"] = expires_at.isoformat(timespec="seconds")
                data["selected_action"] = selected
                ticket.ai_result_json = data
                changed += 1
            if now <= expires_at:
                continue
            message = (
                "您未在约定时间内确认执行所选方案，本次售后申请已自动关闭。"
                "如需继续处理，请重新提交售后申请。"
            )
            selected["status"] = "expired"
            data["selected_action"] = selected
        else:
            expires_at = _parse_proposal_time(proposal.get("expires_at"))
            if expires_at is None:
                base = ticket.updated_at or ticket.created_at or now
                expires_at = base + timedelta(minutes=settings.action_proposal_timeout_minutes)
                proposal["expires_at"] = expires_at.isoformat(timespec="seconds")
                data["proposed_actions"] = proposal
                ticket.ai_result_json = data
                changed += 1
            if now <= expires_at:
                continue
            message = (
                "您未在约定时间内选择处理方式，本次售后申请已自动关闭。"
                "如需继续处理，请重新提交售后申请。"
            )

        proposal["status"] = "expired"
        data["proposed_actions"] = proposal
        data["proposal_expired_at"] = now.isoformat(timespec="seconds")
        ticket.ai_result_json = data
        ticket.status = TicketStatus.CLOSED.value
        ticket.resolution = "closed"
        ticket.resolved_at = now
        ticket.updated_at = now
        ticket.escalation_reason = None
        ticket.ai_reply = message
        if ticket.order is not None:
            refresh_order_after_sale_status(db, ticket.order)
        changed += 1

    if changed:
        db.commit()
    return changed


def get_buyer_ticket(db: Session, customer_id: int, ticket_id: int) -> TicketOut:
    expire_due_action_proposals(db, customer_id=customer_id, ticket_id=ticket_id)
    expire_due_confirmations(db, customer_id=customer_id, ticket_id=ticket_id)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    return _buyer_hide_internal_runs(serialize_ticket(ticket))


def list_buyer_tickets(
    db: Session,
    customer_id: int,
    *,
    page: int,
    page_size: int,
    group: str | None = None,
    keyword: str | None = None,
) -> Page[TicketOut]:
    expire_due_action_proposals(db, customer_id=customer_id)
    expire_due_confirmations(db, customer_id=customer_id)

    term = (keyword or "").strip()
    conditions = [Ticket.customer_id == customer_id]
    joins_order = bool(term)

    if term:
        pattern = f"%{term}%"
        conditions.append(
            or_(
                Ticket.ticket_no.ilike(pattern),
                Ticket.subject.ilike(pattern),
                Ticket.description.ilike(pattern),
                Order.order_no.ilike(pattern),
            )
        )

    # 分类计数不受当前分类筛选影响，但跟随搜索关键词，便于在筛选后仍看到各分类数量。
    count_query = select(Ticket.status, func.count()).select_from(Ticket)
    if joins_order:
        count_query = count_query.join(Order, Order.id == Ticket.order_id)
    count_query = count_query.where(*conditions).group_by(Ticket.status)
    status_counts: dict[str, int] = {item.value: 0 for item in TicketStatus}
    for status_value, count in db.execute(count_query).all():
        status_counts[str(status_value)] = int(count)

    counts: dict[str, int] = dict(status_counts)
    for key, statuses in BUYER_TICKET_GROUPS.items():
        counts[key] = sum(status_counts.get(status, 0) for status in statuses)
    counts["all"] = sum(status_counts.values())

    base = select(Ticket)
    if joins_order:
        base = base.join(Order, Order.id == Ticket.order_id)
    base = base.where(*conditions)

    if group and group != "all":
        statuses = BUYER_TICKET_GROUPS.get(group)
        if statuses is None:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法工单分类")
        base = base.where(Ticket.status.in_(statuses))

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    tickets = db.scalars(
        base.options(selectinload(Ticket.order).selectinload(Order.items))
        .order_by(Ticket.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page[TicketOut](
        items=[_buyer_hide_internal_runs(serialize_ticket(ticket)) for ticket in tickets],
        total=total,
        page=page,
        page_size=page_size,
        counts=counts,
    )


def apply_confirmed_satisfied_plan(db: Session, ticket: Ticket) -> int | None:
    """买家确认后执行当前工单方案；返回需要跳转的会话 id。"""
    ticket.feedback_result = "satisfied"
    ticket.updated_at = datetime.now()
    conversation_id: int | None = None

    # 退货/换货/维修：用户确认后只创建执行单，不立即退款
    if ticket.ticket_type in {"return_refund", "exchange", "repair"}:
        plan = extract_order_update_plan(ticket)
        try:
            create_execution_for_confirmation(db, ticket, plan)
        except Exception as exc:  # noqa: BLE001
            logger.exception("创建售后执行单失败 ticket=%s", ticket.id)
            reason = f"售后执行单创建失败：{exc}"
            ticket.escalation_reason = reason[:500]
            conversation = transfer_ticket_to_human(db, ticket, reason)
            conversation_id = conversation.id
    else:
        update_result: dict = {"applied": False, "needs_human": True, "reason": "缺少关联订单"}
        if ticket.order is not None:
            try:
                update_result = apply_confirmed_order_update(db, ticket, ticket.order)
            except Exception as exc:  # noqa: BLE001
                logger.exception("用户确认后回写订单失败 ticket=%s", ticket.id)
                update_result = {
                    "applied": False,
                    "needs_human": True,
                    "reason": f"订单回写失败：{exc}",
                }

        if update_result.get("applied"):
            if not update_result.get("already_refunded"):
                try:
                    create_direct_execution(
                        db,
                        ticket,
                        extract_order_update_plan(ticket),
                        update_result,
                    )
                except Exception:
                    logger.exception("记录直接执行失败 ticket=%s", ticket.id)
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolved_at = datetime.now()
            ticket.resolution = TICKET_TYPE_RESOLUTION.get(ticket.ticket_type or "")
            if ticket.order is not None:
                mark_after_sale_completed(db, ticket.order)
        elif update_result.get("reason") == "no_plan":
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolution = "closed"
            ticket.resolved_at = datetime.now()
            if ticket.order is not None:
                mark_after_sale_completed(db, ticket.order)
        else:
            reason = str(update_result.get("reason") or "用户已确认，订单变更需要人工审核")
            ticket.escalation_reason = reason[:500]
            conversation = transfer_ticket_to_human(db, ticket, reason)
            conversation_id = conversation.id
    return conversation_id


def feedback_ticket(
    db: Session,
    customer_id: int,
    ticket_id: int,
    payload: TicketFeedbackRequest,
) -> tuple[TicketOut, int | None]:
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    if ticket.status != TicketStatus.AWAITING_FEEDBACK.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前售后单不处于待反馈状态")
    proposed_actions = (ticket.ai_result_json or {}).get("proposed_actions") or {}
    if proposed_actions.get("options"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="请先选择具体处理方案",
        )

    ticket.feedback_reason = payload.reason.strip() if payload.reason else None
    conversation_id: int | None = None
    if payload.satisfied:
        conversation_id = apply_confirmed_satisfied_plan(db, ticket)
    else:
        ticket.feedback_result = "dissatisfied"
        conversation = transfer_ticket_to_human(
            db,
            ticket,
            payload.reason.strip() if payload.reason else "用户对 AI 处理结果不满意",
        )
        conversation_id = conversation.id
    db.commit()
    db.refresh(ticket)
    return _buyer_hide_internal_runs(serialize_ticket(ticket)), conversation_id


MAX_CLARIFICATION_ROUNDS = 2

CANCELLABLE_TICKET_STATUSES = set(ACTIVE_TICKET_STATUSES)


def cancel_ticket(
    db: Session,
    ticket_id: int,
    *,
    customer_id: int | None = None,
) -> TicketOut:
    """取消未完成售后工单。消费者取消时校验归属。"""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    if customer_id is not None and ticket.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    if ticket.status not in CANCELLABLE_TICKET_STATUSES:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前售后单不能取消")

    cancel_execution_for_ticket(db, ticket)
    cancel_confirmation_for_ticket(db, ticket)

    now = datetime.now()
    data = dict(ticket.ai_result_json or {})
    data["cancelled_by"] = "buyer" if customer_id is not None else "system"
    data["cancelled_at"] = now.isoformat(timespec="seconds")
    ticket.ai_result_json = data
    ticket.status = TicketStatus.CANCELLED.value
    ticket.resolution = None
    ticket.feedback_result = None
    ticket.escalation_reason = None
    ticket.resolved_at = now
    ticket.updated_at = now

    order = db.get(Order, ticket.order_id)
    if order is not None:
        refresh_order_after_sale_status(db, order)

    db.commit()
    db.refresh(ticket)
    return _buyer_hide_internal_runs(serialize_ticket(ticket))


def clarify_ticket(
    db: Session,
    customer_id: int,
    ticket_id: int,
    payload: TicketClarifyRequest,
) -> TicketOut:
    """买家补充信息后重新进入 AI 处理；超过轮次则转人工。"""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None or ticket.customer_id != customer_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    if ticket.status != TicketStatus.AWAITING_CLARIFICATION.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="当前售后单不需要补充信息")

    submission = check_submission(payload.message)
    if not submission.allowed:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=submission.message or "提交内容无效，请重新填写",
        )

    data = dict(ticket.ai_result_json or {})
    clarifications = list(data.get("clarifications") or [])
    if len(clarifications) >= MAX_CLARIFICATION_ROUNDS:
        reason = "澄清轮次已用完，仍需人工核实"
        ticket.escalation_reason = reason
        transfer_ticket_to_human(db, ticket, reason)
        db.commit()
        db.refresh(ticket)
        return _buyer_hide_internal_runs(serialize_ticket(ticket))

    original = data.get("original_description") or ticket.description
    message = payload.message.strip()
    clarifications.append(
        {"message": message, "at": datetime.now().isoformat(timespec="seconds")}
    )
    data["original_description"] = original
    data["clarifications"] = clarifications
    ticket.ai_result_json = data
    ticket.description = f"{original}\n用户补充（{len(clarifications)}）：{message}"
    ticket.status = TicketStatus.AI_PROCESSING.value
    ticket.escalation_reason = None
    ticket.feedback_result = None
    ticket.updated_at = datetime.now()
    db.commit()
    db.refresh(ticket)
    return _buyer_hide_internal_runs(serialize_ticket(ticket))


def _ticket_counts(tickets: list[Ticket]) -> dict[str, int]:
    counts = {item.value: 0 for item in TicketStatus}
    for ticket in tickets:
        counts[ticket.status] = counts.get(ticket.status, 0) + 1
    for group, statuses in TICKET_GROUP_STATUSES.items():
        counts[group.value] = sum(1 for ticket in tickets if ticket.status in statuses)
    counts["all"] = len(tickets)
    return counts


def platform_tickets_page(
    db: Session,
    *,
    group: str | None,
    status_filter: str | None,
    keyword: str | None,
    page: int,
    page_size: int,
) -> Page[TicketAdminOut]:
    expire_due_action_proposals(db)
    expire_due_confirmations(db)
    base = (
        select(Ticket)
        .options(
            selectinload(Ticket.order).selectinload(Order.items),
            selectinload(Ticket.customer),
            selectinload(Ticket.assignee),
            selectinload(Ticket.conversation),
            selectinload(Ticket.agent_runs),
        )
        .join(Order, Order.id == Ticket.order_id)
        .join(User, User.id == Ticket.customer_id)
    )
    if keyword:
        term = f"%{keyword.strip()}%"
        base = base.where(
            or_(
                Ticket.ticket_no.ilike(term),
                Ticket.subject.ilike(term),
                Ticket.description.ilike(term),
                Order.order_no.ilike(term),
                User.display_name.ilike(term),
                User.phone.ilike(term),
            )
        )

    matched = list(db.scalars(base.order_by(Ticket.updated_at.desc())).all())
    counts = _ticket_counts(matched)

    if status_filter:
        filtered = [ticket for ticket in matched if ticket.status == status_filter]
    elif group and group != "all":
        try:
            allowed_statuses = set(TICKET_GROUP_STATUSES[TicketGroup(group)])
        except ValueError as exc:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="非法工单分组") from exc
        filtered = [ticket for ticket in matched if ticket.status in allowed_statuses]
    else:
        filtered = matched

    total = len(filtered)
    page_items = filtered[(page - 1) * page_size : page * page_size]
    return Page[TicketAdminOut](
        items=[serialize_admin_ticket(db, ticket) for ticket in page_items],
        total=total,
        page=page,
        page_size=page_size,
        counts=counts,
    )


def get_platform_ticket(db: Session, ticket_id: int) -> TicketAdminOut:
    expire_due_action_proposals(db, ticket_id=ticket_id)
    expire_due_confirmations(db, ticket_id=ticket_id)
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="工单不存在")
    return serialize_admin_ticket(db, ticket)


def update_platform_ticket(
    db: Session,
    ticket_id: int,
    new_status: str,
    platform_user: User,
) -> TicketAdminOut:
    if new_status not in {TicketStatus.RESOLVED.value, TicketStatus.CLOSED.value}:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="仅支持标记已解决或关闭工单",
        )
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="工单不存在")
    if ticket.status in {
        TicketStatus.RESOLVED.value,
        TicketStatus.CLOSED.value,
        TicketStatus.CANCELLED.value,
    }:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="工单已结束")

    cancel_confirmation_for_ticket(db, ticket)

    ticket.status = new_status
    ticket.assignee_id = ticket.assignee_id or platform_user.id
    ticket.updated_at = datetime.now()
    if new_status == TicketStatus.RESOLVED.value:
        ticket.resolution = ticket.resolution or default_resolution_for_ticket_type(ticket.ticket_type)
        ticket.resolved_at = datetime.now()
    else:
        ticket.resolution = ticket.resolution or "closed"
    if ticket.order is not None:
        apply_after_sale_result(
            db,
            ticket.order,
            resolution=ticket.resolution,
            order_item_ids=ticket_selected_item_ids(ticket) or None,
            item_quantities=ticket_selected_item_quantities(ticket) or None,
        )
    db.commit()
    db.refresh(ticket)
    return serialize_admin_ticket(db, ticket)


def resolve_ticket(db: Session, ticket_id: int, payload, operator: User) -> TicketAdminOut:
    """平台客服提交人工处理结果，工单结案。"""
    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    if ticket.status == TicketStatus.CANCELLED.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="工单已取消")
    if payload.resolution not in RESOLUTION_LABELS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="处理结果不合法")

    cancel_confirmation_for_ticket(db, ticket)

    ticket.resolution = payload.resolution
    ticket.return_tracking_no = payload.return_tracking_no
    ticket.operator_note = payload.note
    ticket.assignee_id = operator.id
    ticket.status = TicketStatus.RESOLVED.value
    ticket.resolved_at = datetime.now()
    ticket.updated_at = datetime.now()

    order = db.get(Order, ticket.order_id)
    if order is not None:
        apply_after_sale_result(
            db,
            order,
            resolution=payload.resolution,
            refund_amount=payload.refund_amount,
            order_item_ids=ticket_selected_item_ids(ticket) or None,
            item_quantities=ticket_selected_item_quantities(ticket) or None,
        )

    db.commit()
    db.refresh(ticket)
    return serialize_admin_ticket(db, ticket)


def advance_workflow(db: Session, ticket_id: int, note: str | None, operator: User) -> TicketAdminOut:
    """完成当前步骤，推进到下一步；走完最后一步则工单结案。"""
    from app.core.constants import workflow_steps

    ticket = db.get(Ticket, ticket_id)
    if ticket is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="售后单不存在")
    if ticket.status == TicketStatus.AI_PROCESSING.value:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="AI 处理中，暂不可推进流程")
    if ticket.status in (
        TicketStatus.RESOLVED.value,
        TicketStatus.CLOSED.value,
        TicketStatus.CANCELLED.value,
    ):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="工单已结束")

    # 客服点「完成本步」即视为接手：待反馈 / 待接入 / 待商家确认的工单转入人工处理
    if ticket.status in (
        TicketStatus.AWAITING_FEEDBACK.value,
        TicketStatus.WAITING_HUMAN.value,
        TicketStatus.WAITING_MERCHANT.value,
    ):
        ticket.status = TicketStatus.HUMAN_PROCESSING.value

    cancel_confirmation_for_ticket(db, ticket)

    steps = workflow_steps(ticket.ticket_type)
    current = ticket.workflow_step or 0
    if current >= len(steps):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="流程已全部完成")

    history = list(ticket.workflow_history or [])
    history.append({
        "step": steps[current],
        "index": current,
        "note": note or "",
        "operator": operator.display_name,
        "at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    })

    ticket.workflow_history = history
    ticket.workflow_step = current + 1
    ticket.assignee_id = operator.id
    ticket.updated_at = datetime.now()

    if ticket.workflow_step >= len(steps):
        ticket.status = TicketStatus.RESOLVED.value
        ticket.resolved_at = datetime.now()
        ticket.resolution = ticket.resolution or default_resolution_for_ticket_type(ticket.ticket_type)
        order = db.get(Order, ticket.order_id)
        if order is not None and ticket.resolution:
            apply_after_sale_result(
                db,
                order,
                resolution=ticket.resolution,
                order_item_ids=ticket_selected_item_ids(ticket) or None,
                item_quantities=ticket_selected_item_quantities(ticket) or None,
            )

    db.commit()
    db.refresh(ticket)
    return serialize_admin_ticket(db, ticket)
