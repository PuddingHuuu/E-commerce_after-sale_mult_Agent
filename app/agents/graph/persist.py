# -*- coding: utf-8 -*-
"""LangGraph 落库节点：写工单结果、Agent 轨迹，并处理转人工/打回。"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from app.agents.clarify import build_clarification_payload
from app.agents.graph.state import GRAPH_VERSION, AfterSaleState
from app.agents.graph.tracing import add_run_metadata, current_run_id
from app.core.config import settings
from app.core.constants import TicketStatus
from app.db.session import open_session
from app.models import Order, Ticket, TicketAgentRun
from app.core.taxonomy import (
    AUTO_EXECUTE_TICKET_TYPES,
    INFORMATIONAL_AUTO_CLOSE_TICKET_TYPES,
    TICKET_TYPE_RESOLUTION,
)
from app.order_ops import (
    apply_after_sale_result,
    apply_confirmed_order_update,
    mark_after_sale_completed,
    ticket_effective_items,
    ticket_selected_item_ids,
    ticket_selected_item_quantities,
)
from app.order_ops.ticket_status import refresh_order_after_sale_status
from app.services.conversation_service import transfer_ticket_to_human
from app.services.merchant_confirmation_service import (
    create_address_confirmation_for_ticket,
    create_confirmation_for_ticket,
)

logger = logging.getLogger(__name__)


HANDOFF_REPLY = (
    "亲，您反馈的情况需要人工客服进一步核实处理，"
    "这边已经为您转接，请稍等片刻，客服会尽快与您联系～"
)

CLASSIFIER_PROMPT_VERSION = "classifier-v3"
REPLY_PROMPT_VERSION = "reply-v1"
RETRIEVAL_TIMING_KEYS = (
    "retrieve_policy",
    "retrieve_scripts",
    "retrieve_compensation",
    "retrieve_product_docs",
    "finalize_retrieval",
)
FLOW_TIMING_KEYS = (
    "classifier",
    "order_query",
    "product_query",
    "policy",
    "gate",
    "knowledge",
    "reply",
    "gate_reply",
    "verify",
)


def _add_run(
    db,
    ticket_id: int,
    sequence: int,
    agent_name: str,
    input_json: dict[str, Any] | None,
    output_json: dict[str, Any] | None,
    *,
    status: str = "success",
    model: str | None = None,
    duration_ms: int | None = None,
    prompt_version: str | None = None,
    error_message: str | None = None,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    run_round: int = 1,
) -> None:
    db.add(
        TicketAgentRun(
            ticket_id=ticket_id,
            agent_name=agent_name,
            sequence=sequence,
            run_round=run_round,
            status=status,
            model_name=model,
            prompt_version=prompt_version,
            input_json=input_json,
            output_json=output_json,
            error_message=error_message[:1000] if error_message else None,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            duration_ms=duration_ms,
        )
    )


def _knowledge_summary(knowledge: dict[str, Any]) -> dict[str, Any]:
    policy = knowledge.get("policy") or {}
    scripts = knowledge.get("scripts") or []
    compensation = knowledge.get("compensation") or {}
    return {
        "policy": {
            "policy_ref": policy.get("policy_ref"),
            "path": policy.get("path"),
        } if policy else None,
        "script_id": scripts[0].get("script_id") if scripts else None,
        "compensation_rule_id": compensation.get("rule_id"),
        "citations": knowledge.get("citations"),
        "warnings": knowledge.get("warnings") or [],
    }


def _handoff_reason(state: AfterSaleState) -> str:
    classification = state.get("classification") or {}
    decision = state.get("decision") or {}
    verify = state.get("verify") or {}
    errors = list(state.get("errors") or [])
    if verify.get("errors"):
        return "AI 结果校验失败：" + "；".join(verify["errors"])
    if errors:
        return "AI 处理异常：" + "；".join(errors)
    if decision.get("need_human"):
        return f"{decision.get('policy_ref') or '规则要求'}: {decision.get('reason') or '需要人工核实'}"
    if classification.get("need_human"):
        return (
            f"分类置信度不足（{classification.get('confidence')}）："
            f"{classification.get('reason') or '信息不足'}"
        )
    return "需要人工核实"


def persist_node(state: AfterSaleState) -> dict[str, Any]:
    db = open_session()
    ticket: Ticket | None = None
    try:
        ticket = db.get(Ticket, int(state.get("ticket_id") or 0))
        if ticket is None:
            return {}
        if ticket.status != TicketStatus.AI_PROCESSING.value:
            return {}  # 幂等

        order = db.get(Order, ticket.order_id)
        classification = state.get("classification") or {}
        decision = state.get("decision") or {}
        knowledge = state.get("knowledge") or {}
        ticket_result = state.get("ticket_result") or {}
        verify = state.get("verify") or {}
        proposed_actions = state.get("proposed_actions")
        if proposed_actions:
            proposed_actions = dict(proposed_actions)
            proposed_actions.setdefault("status", "pending")
            if not proposed_actions.get("expires_at"):
                proposed_actions["expires_at"] = (
                    datetime.now()
                    + timedelta(minutes=settings.action_proposal_timeout_minutes)
                ).isoformat(timespec="seconds")
        ticket_type = decision.get("ticket_type") or classification.get("ticket_type") or "other"

        old_data = ticket.ai_result_json or {}
        clarifications = list(old_data.get("clarifications") or [])
        original_description = old_data.get("original_description")
        intent = str(classification.get("intent") or "")
        clarify_limit = 1 if intent == "gibberish" else 2
        clarify_exhausted = ticket_type == "clarify" and len(clarifications) >= clarify_limit
        clarification = (
            build_clarification_payload(decision, classification)
            if ticket_type == "clarify" and not clarify_exhausted
            else None
        )
        if clarification is not None:
            clarification["round"] = len(clarifications)
        run_round = len(clarifications) + 1
        llm_usage_log = list(state.get("llm_usage") or [])
        if not llm_usage_log and classification.get("llm_usage"):
            llm_usage_log = list(classification.get("llm_usage") or [])
        verify_history = list(state.get("verify_history") or [])
        if not verify_history and verify:
            verify_history = [{"attempt": 1, **verify}]
        classifier_calls = [u for u in llm_usage_log if u.get("agent") == "classifier"]
        reply_calls = [u for u in llm_usage_log if u.get("agent") == "reply"]
        classifier_prompt_tokens = sum(int(u.get("prompt_tokens") or 0) for u in classifier_calls)
        classifier_completion_tokens = sum(
            int(u.get("completion_tokens") or 0) for u in classifier_calls
        )
        reply_prompt_tokens = sum(int(u.get("prompt_tokens") or 0) for u in reply_calls)
        reply_completion_tokens = sum(int(u.get("completion_tokens") or 0) for u in reply_calls)
        reply_duration_ms = sum(int(u.get("duration_ms") or 0) for u in reply_calls) or None
        total_prompt_tokens = classifier_prompt_tokens + reply_prompt_tokens
        total_completion_tokens = classifier_completion_tokens + reply_completion_tokens
        llm_summary = {
            "prompt_tokens": total_prompt_tokens,
            "completion_tokens": total_completion_tokens,
            "total_tokens": total_prompt_tokens + total_completion_tokens,
            "llm_calls": len(llm_usage_log),
            "calls": llm_usage_log,
        }
        timings = {
            str(key): int(value or 0)
            for key, value in (state.get("timings") or {}).items()
        }
        knowledge_duration_ms = sum(
            int(timings.get(key) or 0) for key in RETRIEVAL_TIMING_KEYS
        )
        timings["knowledge"] = knowledge_duration_ms
        timings["flow_total"] = sum(
            int(timings.get(key) or 0) for key in FLOW_TIMING_KEYS
        )
        confidence = classification.get("confidence")
        review_required = bool(
            isinstance(confidence, (int, float))
            and confidence < settings.ai_confidence_threshold
            and not decision.get("need_human")
            and intent in {"after_sale", ""}
        )
        review_reason = classification.get("reason") if review_required else None

        add_run_metadata(
            {
                "ticket_id": ticket.id,
                "ticket_no": ticket.ticket_no,
                "order_id": ticket.order_id,
                "problem_type": classification.get("problem_type"),
                "order_phase": state.get("order_phase"),
                "gate_verdict": (state.get("gate") or {}).get("verdict"),
                "ticket_type": ticket_type,
                "policy_ref": decision.get("policy_ref") or classification.get("policy_ref"),
                "need_human": bool(
                    classification.get("need_human")
                    or decision.get("need_human")
                    or (verify and not verify.get("passed"))
                    or clarify_exhausted
                ),
                "verify_passed": verify.get("passed"),
                "graph_version": GRAPH_VERSION,
                "langsmith_run_id": current_run_id(),
            }
        )

        ticket.problem_type = classification.get("problem_type")
        ticket.ticket_type = ticket_type
        ticket.confidence = classification.get("confidence")
        ticket.ai_reply = ticket_result.get("reply") or None
        ticket.ai_result_json = {
            "orchestrator": "langgraph",
            "graph_version": GRAPH_VERSION,
            "langsmith_run_id": current_run_id(),
            "classification": classification,
            "facts": state.get("facts_payload") or {},
            "order_snapshot": {
                key: (state.get("order_facts") or {}).get(key)
                for key in (
                    "order_no",
                    "order_status",
                    "payment_status",
                    "shipping_status",
                    "after_sale_status",
                    "paid_amount",
                    "refund_amount",
                    "logistics_company",
                    "tracking_no",
                    "received_at",
                )
            },
            "products": [
                {
                    "product_id": product.get("product_id"),
                    "name": product.get("name"),
                    "category": product.get("category"),
                    "warranty_months": product.get("warranty_months"),
                    "is_special_category": product.get("is_special_category"),
                }
                for product in (state.get("products") or [])
            ],
            "effective_scope": classification.get("effective_scope") or [],
            "decision": decision,
            "knowledge": _knowledge_summary(knowledge),
            "order_phase": state.get("order_phase"),
            "gate": state.get("gate"),
            "allowed_ticket_types": state.get("allowed_ticket_types"),
            "proposed_actions": proposed_actions,
            "review_required": review_required,
            "review_reason": review_reason,
            "ticket_result": ticket_result,
            "verify": verify,
            "verify_history": verify_history,
            "llm_usage": llm_summary,
            "timings": timings,
            "run_round": run_round,
            "errors": state.get("errors") or [],
            "emotion": state.get("emotion"),
            "clarification": clarification,
            "clarifications": clarifications,
            "clarification_round": len(clarifications),
            "original_description": original_description,
        }

        # 目标规格/地址由分类 Agent 从表单描述中提取，并经商品或订单数据核实
        extracted_target_spec = str(classification.get("target_spec") or "").strip()
        extracted_target_address = str(classification.get("target_address") or "").strip()
        if extracted_target_spec:
            ticket.target_spec = extracted_target_spec[:200]
        change_type = str(classification.get("change_type") or "spec")

        verify_passed = bool(verify.get("passed"))
        paid_unshipped = (
            order is not None
            and order.order_status == "pending_shipment"
            and order.payment_status == "paid"
            and order.shipping_status == "unshipped"
        )
        # 买家未勾选商品时，仅单商品订单可以无歧义地定位要修改的商品项
        selected_items = ticket_effective_items(ticket)
        if not selected_items and order is not None and len(order.items) == 1:
            selected_items = list(order.items)
        merchant_spec_eligible = (
            ticket_type == "order_modify"
            and change_type == "spec"
            and paid_unshipped
            and bool((ticket.target_spec or "").strip())
            and len(selected_items) == 1
            and verify_passed
            and not state.get("errors")
            and not decision.get("need_human")
            and (state.get("gate") or {}).get("verdict") == "allow"
        )
        merchant_address_eligible = (
            ticket_type == "order_modify"
            and change_type == "address"
            and paid_unshipped
            and bool(extracted_target_address)
            and verify_passed
            and not state.get("errors")
            and not decision.get("need_human")
            and (state.get("gate") or {}).get("verdict") == "allow"
        )
        merchant_modify_eligible = merchant_spec_eligible or merchant_address_eligible
        # 已付款未发货的修改申请若信息不完整，交给人工而不是静默进入待反馈
        manual_modify_reason: str | None = None
        if (
            ticket_type == "order_modify"
            and paid_unshipped
            and not merchant_modify_eligible
            and verify_passed
            and not state.get("errors")
            and not decision.get("need_human")
        ):
            manual_modify_reason = "未发货订单修改缺少明确目标规格/地址或仅支持单件商品修改，需人工确认"

        informational_auto_close = bool(
            ticket_type in INFORMATIONAL_AUTO_CLOSE_TICKET_TYPES
            and order is not None
            and verify_passed
            and not state.get("errors")
            and not decision.get("need_human")
            and (state.get("gate") or {}).get("verdict") == "allow"
            and not proposed_actions
        )

        if decision.get("ticket_type") == "reject":
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolution = "rejected"
            ticket.resolved_at = datetime.now()
            if order is not None:
                try:
                    apply_after_sale_result(
                        db,
                        order,
                        resolution="rejected",
                        order_item_ids=ticket_selected_item_ids(ticket) or None,
                        item_quantities=ticket_selected_item_quantities(ticket) or None,
                    )
                except Exception:
                    logger.exception("打回后回写订单失败 ticket=%s", ticket.id)
        elif ticket_type == "clarify" and not clarify_exhausted:
            ticket.status = TicketStatus.AWAITING_CLARIFICATION.value
            ticket.resolution = None
            if order is not None:
                order.after_sale_status = "processing"
        elif ticket_type == "clarify" and clarify_exhausted and intent == "gibberish":
            # 乱码/误输入给一次澄清机会；仍无法识别则驳回，不再转人工。
            now = datetime.now()
            ticket.status = TicketStatus.RESOLVED.value
            ticket.ticket_type = "reject"
            ticket.resolution = "rejected"
            ticket.resolved_at = now
            ticket.updated_at = now
            ticket.escalation_reason = None
            ticket.ai_reply = (
                "您补充的内容仍无法识别为有效售后申请，本次申请已驳回。"
                "如确有售后问题，请重新提交并描述商品问题、发生时间或期望处理方式。"
            )
            classification.update(
                {
                    "ticket_type": "reject",
                    "policy_ref": "申请不合规",
                    "need_human": False,
                }
            )
            decision.update(
                {
                    "ticket_type": "reject",
                    "policy_ref": "申请不合规",
                    "need_human": False,
                    "reason": "多次补充后仍无法识别有效售后申请",
                }
            )
            ticket_result.update(
                {
                    "reply": ticket.ai_reply,
                    "resolution": "rejected",
                    "need_human": False,
                    "reason": decision["reason"],
                }
            )
            data = dict(ticket.ai_result_json or {})
            data["classification"] = classification
            data["decision"] = decision
            data["ticket_result"] = ticket_result
            data["clarify_exhausted"] = {
                "intent": intent,
                "rounds": len(clarifications),
                "result": "rejected",
            }
            ticket.ai_result_json = data
            if order is not None:
                try:
                    apply_after_sale_result(
                        db,
                        order,
                        resolution="rejected",
                        order_item_ids=ticket_selected_item_ids(ticket) or None,
                        item_quantities=ticket_selected_item_quantities(ticket) or None,
                    )
                    refresh_order_after_sale_status(db, order)
                except Exception:
                    logger.exception("乱码澄清耗尽后回写订单失败 ticket=%s", ticket.id)
        elif merchant_modify_eligible and order is not None:
            # 已付款未发货换货/改地址：发给商家确认，商家确认后再改订单
            if merchant_address_eligible:
                confirmation = create_address_confirmation_for_ticket(
                    db, ticket, order, extracted_target_address
                )
                ticket.ai_reply = (
                    "已收到您的收货地址修改请求，已发送商家确认。"
                    "商家确认后，系统会更新订单收货地址，请留意处理结果。"
                )
            else:
                confirmation = create_confirmation_for_ticket(db, ticket, order)
                ticket.ai_reply = (
                    "已收到您的换货/改规格请求，已发送商家确认。"
                    "商家确认可换规格后，系统会更新订单，请留意处理结果。"
                )
            ticket_result["reply"] = ticket.ai_reply
            ticket_result["need_human"] = False
            ticket.ai_result_json["ticket_result"] = ticket_result
            ticket.ai_result_json["merchant_confirmation"] = {
                "id": confirmation.id,
                "status": confirmation.status,
                "change_type": confirmation.change_type,
                "requested_spec": confirmation.requested_spec,
                "current_spec": confirmation.current_spec,
                "requested_address": confirmation.requested_address,
                "current_address": confirmation.current_address,
            }
            ticket.status = TicketStatus.WAITING_MERCHANT.value
            ticket.escalation_reason = None
            order.after_sale_status = "processing"
        elif informational_auto_close:
            # 开票/催发货等信息型工单不涉及订单变更，校验通过后直接结案。
            now = datetime.now()
            ticket.status = TicketStatus.RESOLVED.value
            ticket.resolution = "closed"
            ticket.resolved_at = now
            ticket.updated_at = now
            ticket.escalation_reason = None
            data = dict(ticket.ai_result_json or {})
            data["informational_auto_close"] = {
                "closed_at": now.isoformat(timespec="seconds"),
                "policy": "verified_informational_result",
            }
            ticket.ai_result_json = data
            refresh_order_after_sale_status(db, order)
        elif proposed_actions and verify_passed and not state.get("errors"):
            # 不可直接执行的诉求：等待买家选择替代方案，不自动执行
            ticket.status = TicketStatus.AWAITING_FEEDBACK.value
            ticket.resolution = None
            ticket.escalation_reason = None
            if order is not None:
                order.after_sale_status = "processing"
        else:
            need_human = bool(
                decision.get("need_human")
                or (verify and not verify.get("passed"))
                or state.get("errors")
                or clarify_exhausted
                or manual_modify_reason
            )
            if need_human:
                reason = (
                    "澄清轮次已用完，仍需人工核实"
                    if clarify_exhausted
                    else manual_modify_reason or _handoff_reason(state)
                )
                ticket.status = TicketStatus.WAITING_HUMAN.value
                ticket.escalation_reason = reason[:500]
                # 保留 AI 已生成的结果，再追加转接提示；不要用通用文案覆盖
                ai_reply = str(ticket_result.get("reply") or "").strip()
                if classification.get("intent") == "human_request" and ai_reply:
                    ticket.ai_reply = ai_reply
                elif ai_reply and verify.get("passed") and not clarify_exhausted:
                    ticket.ai_reply = ai_reply + "\n\n如仍有疑问，这边可以为您转接人工客服进一步处理。"
                else:
                    ticket.ai_reply = HANDOFF_REPLY
                try:
                    transfer_ticket_to_human(db, ticket, reason)
                except Exception:
                    logger.exception("转人工失败，仅更新工单状态 ticket=%s", ticket.id)
            else:
                # 平台没有即时对话窗口，用户无法“回复确认”。
                # 对可安全执行的处置，直接落地，回复里说明已处理。
                auto_result: dict[str, Any] | None = None
                if ticket_type in AUTO_EXECUTE_TICKET_TYPES and order is not None:
                    try:
                        db.flush()
                        auto_result = apply_confirmed_order_update(db, ticket, order)
                    except Exception:
                        logger.exception("自动执行订单计划失败 ticket=%s", ticket.id)
                if auto_result and auto_result.get("applied"):
                    ticket.status = TicketStatus.RESOLVED.value
                    ticket.resolution = str(
                        auto_result.get("resolution")
                        or TICKET_TYPE_RESOLUTION.get(ticket_type)
                        or "closed"
                    )
                    ticket.resolved_at = datetime.now()
                    try:
                        mark_after_sale_completed(db, order)
                    except Exception:
                        logger.exception("结案回写失败 ticket=%s", ticket.id)
                else:
                    ticket.status = TicketStatus.AWAITING_FEEDBACK.value
                    if order is not None:
                        order.after_sale_status = "processing"

        ticket.updated_at = datetime.now()

        classifier_error = classification.get("llm_error")
        reply_error = ticket_result.get("llm_error")
        gate = state.get("gate") or {}
        reply_run_name = "gate_reply" if state.get("reply_mode") == "gate" else "reply"
        verify_errors = list(verify.get("errors") or [])
        classifier_duration_ms = (
            timings["classifier"]
            if "classifier" in timings
            else classification.get("duration_ms")
        )
        reply_duration = (
            timings.get(reply_run_name)
            if reply_run_name in timings
            else reply_duration_ms
        )
        verify_duration_ms = timings.get("verify")
        if verify_duration_ms is None and verify_history:
            verify_duration_ms = sum(
                int(entry.get("duration_ms") or 0) for entry in verify_history
            )
        _add_run(
            db, ticket.id, 1, "classifier",
            {"description": state.get("description"), "expected_resolution": state.get("expected_resolution")},
            classification,
            status="fallback" if classifier_error else "success",
            model=classification.get("model"),
            duration_ms=classifier_duration_ms,
            prompt_version=CLASSIFIER_PROMPT_VERSION,
            error_message=classifier_error,
            prompt_tokens=classifier_prompt_tokens,
            completion_tokens=classifier_completion_tokens,
            run_round=run_round,
        )
        order_error = None if state.get("order_facts") else "关联订单不存在或缺少订单事实"
        _add_run(
            db, ticket.id, 2, "order_query",
            {"order_id": state.get("order_id")},
            state.get("facts_payload") or {},
            status="success" if state.get("order_facts") else "failed",
            duration_ms=timings.get("order_query"),
            error_message=order_error,
            run_round=run_round,
        )
        _add_run(
            db, ticket.id, 3, "product_query",
            {"product_ids": [product.get("product_id") for product in (state.get("products") or [])]},
            {"products": state.get("products") or []},
            duration_ms=timings.get("product_query"),
            run_round=run_round,
        )
        _add_run(
            db, ticket.id, 4, "policy",
            {"classification": classification, "facts": state.get("facts_payload") or {}},
            decision,
            duration_ms=timings.get("policy"),
            run_round=run_round,
        )
        _add_run(
            db, ticket.id, 5, "gate",
            {
                "order_phase": state.get("order_phase"),
                "problem_type": classification.get("problem_type"),
                "action": classification.get("action"),
            },
            {
                "gate": gate,
                "allowed_ticket_types": state.get("allowed_ticket_types") or [],
                "reply_mode": state.get("reply_mode"),
                "has_alternatives": bool(proposed_actions),
            },
            duration_ms=timings.get("gate"),
            run_round=run_round,
        )
        _add_run(
            db, ticket.id, 6, "knowledge",
            {"policy_ref": classification.get("policy_ref"), "ticket_type": ticket_type},
            _knowledge_summary(knowledge),
            duration_ms=knowledge_duration_ms,
            run_round=run_round,
        )
        _add_run(
            db, ticket.id, 7, reply_run_name,
            {"decision": decision, "emotion": state.get("emotion")},
            ticket_result,
            status="fallback" if reply_error else "success",
            model=ticket_result.get("model"),
            duration_ms=reply_duration,
            prompt_version=REPLY_PROMPT_VERSION,
            error_message=reply_error,
            prompt_tokens=reply_prompt_tokens,
            completion_tokens=reply_completion_tokens,
            run_round=run_round,
        )
        _add_run(
            db, ticket.id, 8, "verify",
            {"ticket_result": ticket_result},
            {**verify, "history": verify_history},
            status="success" if verify.get("passed") else "failed",
            duration_ms=verify_duration_ms,
            error_message="；".join(verify_errors) if verify_errors else None,
            run_round=run_round,
        )

        db.commit()
        logger.info(
            "工单落库完成 ticket=%s round=%s ticket_type=%s status=%s need_human=%s "
            "tokens=%s/%s llm_calls=%s flow_total_ms=%s",
            ticket.id,
            run_round,
            ticket.ticket_type,
            ticket.status,
            bool(
                decision.get("need_human")
                or ticket.status in {TicketStatus.WAITING_HUMAN.value, TicketStatus.HUMAN_PROCESSING.value}
            ),
            total_prompt_tokens,
            total_completion_tokens,
            len(llm_usage_log),
            timings.get("flow_total"),
        )
    except Exception:
        db.rollback()
        logger.exception("LangGraph 落库失败 ticket_id=%s", state.get("ticket_id"))
        if ticket is not None:
            try:
                ticket.status = TicketStatus.WAITING_HUMAN.value
                ticket.escalation_reason = "LangGraph 落库异常"
                ticket.updated_at = datetime.now()
                if not ticket.ai_reply:
                    ticket.ai_reply = HANDOFF_REPLY
                db.commit()
            except Exception:
                logger.exception("落库失败后兜底也失败 ticket=%s", ticket.id)
    finally:
        db.close()
    return {}


__all__ = ["persist_node"]
