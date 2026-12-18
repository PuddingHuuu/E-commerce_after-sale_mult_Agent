# -*- coding: utf-8 -*-
"""回复结果校验节点（确定性）。"""
from __future__ import annotations

import time
from typing import Any

from app.agents.graph.state import AfterSaleState
from app.agents.graph.timings import add_timing
from app.core.taxonomy import AUTO_EXECUTE_TICKET_TYPES, TICKET_TYPE_RESOLUTION

FORBIDDEN_PHRASES = (
    "保证",
    "百分百",
    "一定可以",
    "额外赔偿",
    "精神损失费",
    "私下转账",
)

# AI 阶段只是方案确认，禁止声称已经执行订单变更
PREMATURE_EXECUTION_PHRASES = (
    "已退款",
    "已为您退款",
    "已取消订单",
    "已为您取消",
    "已登记取消",
    "已换货",
    "已为您换货",
    "已安排换货",
    "已维修",
    "已为您维修",
    "已为您安排",
    "已为您登记",
    "已通知仓库",
    "已联系承运商",
)


def verify_node(state: AfterSaleState) -> dict[str, Any]:
    started = time.perf_counter()
    errors: list[str] = []
    classification = state.get("classification") or {}
    decision = state.get("decision") or {}
    ticket_result = state.get("ticket_result") or {}
    knowledge = state.get("knowledge") or {}
    reply = str(ticket_result.get("reply") or "").strip()

    if not reply:
        errors.append("回复为空")

    expected_resolution = TICKET_TYPE_RESOLUTION.get(decision.get("ticket_type"))
    actual_resolution = ticket_result.get("resolution")
    if expected_resolution and actual_resolution != expected_resolution:
        errors.append(
            f"处理结果与规则不一致：规则 {decision.get('ticket_type')} → {expected_resolution}，回复为 {actual_resolution}"
        )

    citations = ticket_result.get("citations") or knowledge.get("citations") or {}
    policy_ref = decision.get("policy_ref") or classification.get("policy_ref")
    if policy_ref and not citations.get("policy_ref"):
        errors.append(f"缺少政策引用：{policy_ref}")

    lowered_reply = reply.lower()
    for phrase in FORBIDDEN_PHRASES:
        if phrase in lowered_reply:
            errors.append(f"回复包含禁用承诺：{phrase}")

    if state.get("proposed_actions") or decision.get("ticket_type") not in (
        {"reject"} | AUTO_EXECUTE_TICKET_TYPES
    ):
        for phrase in PREMATURE_EXECUTION_PHRASES:
            if phrase in reply:
                errors.append(f"回复声称已执行，但当前仍处于方案确认阶段：{phrase}")
                break

    if decision.get("ticket_type") == "clarify":
        if "补充信息" not in reply or "提交" not in reply:
            errors.append("澄清回复未明确指引用户在补充信息中填写并提交")
        needed_info = str(decision.get("reason") or "").strip().rstrip("。；;，,？? ")
        if needed_info and needed_info not in {"需补充信息", "需补充换货规格"}:
            if needed_info not in reply:
                errors.append("澄清回复未包含具体需要补充的信息")

    retry_allowed = bool(errors) and int(state.get("retry_count") or 0) < 1
    verify_result = {
        "passed": not errors,
        "errors": errors,
        "retry_allowed": retry_allowed,
    }
    history = list(state.get("verify_history") or [])
    duration_ms = int((time.perf_counter() - started) * 1000)
    history.append(
        {
            "attempt": len(history) + 1,
            **verify_result,
            "duration_ms": duration_ms,
        }
    )
    return {
        "verify": verify_result,
        "verify_history": history,
        "timings": add_timing(state, "verify", duration_ms, accumulate=True),
    }


def retry_node(state: AfterSaleState) -> dict[str, Any]:
    return {"retry_count": int(state.get("retry_count") or 0) + 1}


def route_after_verify(state: AfterSaleState) -> str:
    verify = state.get("verify") or {}
    if verify.get("passed") or not verify.get("retry_allowed"):
        return "persist"
    return "retry_reply"


def route_after_retry(state: AfterSaleState) -> str:
    """重试时回到产生当前回复的渲染器，避免门禁方案选项丢失。"""
    return "gate_reply" if state.get("reply_mode") == "gate" else "reply"


__all__ = [
    "verify_node",
    "retry_node",
    "route_after_verify",
    "route_after_retry",
    "FORBIDDEN_PHRASES",
    "PREMATURE_EXECUTION_PHRASES",
]
