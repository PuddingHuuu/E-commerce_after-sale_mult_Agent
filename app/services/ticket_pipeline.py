# -*- coding: utf-8 -*-
"""工单处理流水线。

没有调度器，就是一条顺序执行的函数：
    分类 Agent → 订单事实 → 规则表 → 回复 Agent → 落库 / 转人工

设计要点：
  1. 幂等：只有 ai_processing 状态的工单会被处理
  2. 失败必转人工，绝不让工单卡在"处理中"
  3. 每一步都写 ticket_agent_runs，前端可展示执行轨迹
  4. 规则判定与模型判定分开存放，冲突时可解释
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from app.agents.classification.signals import detect_emotion, detect_wants
from app.agents.problem_classifier import classify_problem
from app.agents.reply_writer import write_reply
from app.core.constants import TicketStatus
from app.db.session import SessionLocal
from sqlalchemy import select

from app.models import Order, ProductSKU, Ticket, TicketAgentRun
from app.order_ops import (
    apply_after_sale_result,
    resolve_target_items,
    ticket_selected_item_ids,
)
from app.services.conversation_service import transfer_ticket_to_human
from app.core.taxonomy import AUTO_EXECUTE_TICKET_TYPES, TICKET_TYPE_RESOLUTION
from app.services.ticket_type_decider import build_facts, decide

logger = logging.getLogger(__name__)


def _available_specs(db: Any, items: list[Any]) -> list[str]:
    """查商品主数据，拿到该商品所有可换规格。"""
    product_ids = {getattr(item, 'product_id', None) for item in items}
    product_ids.discard(None)
    if not product_ids:
        return []
    try:
        rows = db.scalars(
            select(ProductSKU.spec).where(ProductSKU.product_id.in_(product_ids))
        ).all()
        return sorted({str(row) for row in rows if row})
    except Exception:
        logger.exception("查询商品规格失败，按无规格数据处理")
        return []


def _add_run(
    db,
    ticket: Ticket,
    sequence: int,
    agent_name: str,
    input_json: dict[str, Any] | None,
    output_json: dict[str, Any] | None,
    *,
    status: str = "success",
    model: str | None = None,
    duration_ms: int | None = None,
) -> None:
    db.add(
        TicketAgentRun(
            ticket_id=ticket.id,
            agent_name=agent_name,
            sequence=sequence,
            status=status,
            model_name=model,
            input_json=input_json,
            output_json=output_json,
            duration_ms=duration_ms,
        )
    )


def _facts_payload(facts: Any) -> dict[str, Any]:
    return {
        "shipping_status": facts.shipping_status,
        "order_status": facts.order_status,
        "payment_status": facts.payment_status,
        "days_since_sign": facts.days_since_sign,
        "in_warranty": facts.in_warranty,
        "category": facts.category,
        "paid_amount": facts.paid_amount,
        "logistics_stale_days": facts.logistics_stale_days,
        "human_damage": facts.human_damage,
        "damage_severity": facts.damage_severity,
        "has_shipping_insurance": facts.has_shipping_insurance,
        "product_names": facts.product_names,
    }


def _handoff(db, ticket: Ticket, reason: str) -> None:
    ticket.status = TicketStatus.WAITING_HUMAN.value
    ticket.escalation_reason = reason[:500]
    ticket.updated_at = datetime.now()
    # 转人工也要给用户一句交代，不能留空白
    if not ticket.ai_reply:
        ticket.ai_reply = (
            "亲，您反馈的情况需要人工客服进一步核实处理，"
            "这边已经为您转接，请稍等片刻，客服会尽快与您联系～"
        )
    try:
        transfer_ticket_to_human(db, ticket, reason)
    except Exception:
        logger.exception("转人工失败，仅更新工单状态 ticket=%s", ticket.id)
    db.commit()


def process_ticket(ticket_id: int) -> None:
    """处理一张工单。由创建工单的接口在后台调用。"""
    db = SessionLocal()
    ticket: Ticket | None = None
    try:
        ticket = db.get(Ticket, ticket_id)
        if ticket is None:
            return
        if ticket.status != TicketStatus.AI_PROCESSING.value:
            return  # 幂等：已处理或已转人工的直接跳过

        order = db.get(Order, ticket.order_id)
        if order is None:
            _add_run(db, ticket, 0, "pipeline", {"ticket_id": ticket_id}, None, status="failed")
            _handoff(db, ticket, "关联订单不存在")
            return

        selected_ids = ticket_selected_item_ids(ticket)
        scope_items = resolve_target_items(order, selected_ids)

        text = f"{ticket.description} {ticket.expected_resolution or ''}"
        emotion = detect_emotion(text)

        # ① 分类 Agent：只判问题类型
        problem = classify_problem(ticket.description, ticket.expected_resolution)
        # 优先用模型判断出的动作；模型没给（或走规则兜底）再用关键词
        wants = problem.get("action") or detect_wants(text)
        ticket.problem_type = problem["problem_type"]
        ticket.confidence = problem["confidence"]
        _add_run(
            db,
            ticket,
            1,
            "classifier",
            {"description": ticket.description, "expected_resolution": ticket.expected_resolution},
            problem,
            model=problem.get("model"),
            duration_ms=problem.get("duration_ms"),
        )

        # ② 订单事实：确定性查询，不是模型
        specs = _available_specs(db, scope_items)
        facts = build_facts(
            order,
            items=scope_items,
            available_specs=specs,
            human_damage=problem.get("human_damage"),
            damage_severity=problem.get("damage_severity"),
        )
        facts_payload = _facts_payload(facts)
        _add_run(db, ticket, 2, "order_query", {"order_id": order.id, "order_no": order.order_no}, facts_payload)

        # ③ 规则表：问题类型 + 订单事实 → 工单类型
        #    即使分类把握不足也先算一个，转人工时人工有个参考建议
        decision = decide(problem["problem_type"], facts, wants)
        ticket.ticket_type = decision.ticket_type
        _add_run(
            db,
            ticket,
            3,
            "policy",
            {"problem_type": problem["problem_type"], "wants": wants, "facts": facts_payload},
            decision.as_dict(),
        )

        # 规则要求人工（事实缺失、需核实）→ 转人工
        if decision.need_human:
            _handoff(db, ticket, f"{decision.policy_ref}：{decision.reason}")
            return

        # 分类把握不足 → 转人工；但「打回」不需要高置信度，规则已定性
        if problem.get("need_human") and decision.ticket_type != "reject":
            _handoff(
                db,
                ticket,
                f"分类置信度不足（{problem['confidence']:.2f}）：{problem.get('reason') or '多个类型接近或信息不足'}"
                f"；建议处置：{decision.ticket_type}",
            )
            return

        # ④ 回复生成：只负责把结论写成话术
        reply = write_reply(problem, facts_payload, decision.as_dict(), emotion)
        ticket.ai_reply = reply["reply"]
        ticket.ai_result_json = {
            "problem_type": problem["problem_type"],
            "confidence": problem["confidence"],
            "facts": facts_payload,
            "decision": decision.as_dict(),
            "emotion": emotion,
            "reply_source": reply["source"],
        }
        _add_run(
            db,
            ticket,
            4,
            "reply",
            {"decision": decision.as_dict(), "emotion": emotion},
            {"reply": reply["reply"], "source": reply["source"]},
            model=reply.get("model"),
        )

        # 打回：直接置为已解决，不进入待反馈
        if decision.ticket_type == "reject":
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolved_at = datetime.now()
            ticket.resolution = "rejected"
            try:
                apply_after_sale_result(
                    db,
                    order,
                    resolution="rejected",
                    order_item_ids=selected_ids or None,
                )
            except Exception:
                logger.exception("打回后回写订单失败 ticket=%s", ticket.id)
        elif decision.ticket_type in AUTO_EXECUTE_TICKET_TYPES:
            # 平台没有即时对话窗口，可安全执行的处置判完即落地，不要求用户确认
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolution = TICKET_TYPE_RESOLUTION.get(decision.ticket_type) or "closed"
            ticket.resolved_at = datetime.now()
            try:
                if decision.ticket_type == "cancel_order":
                    order.order_status = "cancelled"
                    order.payment_status = "closed"
                    order.after_sale_status = "completed"
                    if hasattr(order, "cancelled_at"):
                        order.cancelled_at = datetime.now()
                else:
                    apply_after_sale_result(
                        db,
                        order,
                        resolution=ticket.resolution,
                        order_item_ids=selected_ids or None,
                    )
            except Exception:
                logger.exception("自动执行处置失败 ticket=%s", ticket.id)
        else:
            ticket.status = TicketStatus.AWAITING_FEEDBACK.value
            order.after_sale_status = "processing"
        ticket.updated_at = datetime.now()
        db.commit()

    except Exception as exc:
        db.rollback()
        logger.exception("工单处理异常 ticket=%s", ticket_id)
        if ticket is not None:
            try:
                _handoff(db, ticket, f"AI 处理异常：{exc}")
            except Exception:
                logger.exception("兜底转人工也失败 ticket=%s", ticket_id)
    finally:
        db.close()


__all__ = ["process_ticket"]
