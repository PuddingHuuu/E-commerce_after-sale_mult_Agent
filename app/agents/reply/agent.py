# -*- coding: utf-8 -*-
"""回复 Agent 节点。

输入：ClassificationResult + RetrievalResult + emotion
输出：TicketResult（reply / resolution / citations / order_update_plan）
"""
from __future__ import annotations

from typing import Any

from app.agents.graph.state import AfterSaleState
from app.agents.graph.timings import timed_node
from app.agents.reply_writer import write_reply
from app.core.config import settings
from app.core.taxonomy import TICKET_TYPE_RESOLUTION, Resolution


def _build_update_plan(
    decision: dict[str, Any],
    resolution: str | None,
) -> dict[str, Any] | None:
    if resolution not in {
        Resolution.REFUNDED.value,
        Resolution.EXCHANGED.value,
        Resolution.REPAIRED.value,
        Resolution.CANCELLED.value,
    }:
        return None
    return {
        "action": decision.get("ticket_type"),
        "resolution": resolution,
        "refund_amount": None,
        "requires_human_approval": bool(decision.get("need_human")),
        "reason": decision.get("reason") or "",
    }


@timed_node("reply", accumulate=True)
def reply_node(state: AfterSaleState) -> dict[str, Any]:
    classification = state.get("classification") or {}
    decision = state.get("decision") or {
        "ticket_type": classification.get("ticket_type", "other"),
        "freight_payer": "none",
        "sla_hours": 0,
        "need_human": True,
        "policy_ref": classification.get("policy_ref"),
        "reason": "规则未覆盖",
    }
    facts = state.get("facts_payload") or {}
    knowledge = state.get("knowledge") or {}
    emotion = state.get("emotion") or "calm"

    result = write_reply(
        classification,
        facts,
        decision,
        emotion,
        knowledge,
        description=state.get("description"),
    )
    resolution = TICKET_TYPE_RESOLUTION.get(decision.get("ticket_type"))
    confidence = classification.get("confidence")
    review_required = bool(
        classification.get("review_required")
        or (
            isinstance(confidence, (int, float))
            and confidence < settings.ai_confidence_threshold
        )
    )
    ticket_result = {
        "reply": result["reply"],
        "resolution": resolution,
        # 分类不确定不再直接转人工；先让用户确认方案
        "need_human": bool(decision.get("need_human")),
        "review_required": review_required,
        "review_reason": classification.get("reason") if review_required else None,
        "classifier_confidence": confidence,
        "reason": decision.get("reason") or "",
        "citations": knowledge.get("citations") or {},
        "order_update_plan": _build_update_plan(decision, resolution),
        "reply_source": result.get("source"),
        "model": result.get("model"),
        "prompt_tokens": int(result.get("prompt_tokens") or 0),
        "completion_tokens": int(result.get("completion_tokens") or 0),
        "llm_calls": int(result.get("llm_calls") or 0),
        "llm_error": result.get("llm_error"),
    }
    return {
        "ticket_result": ticket_result,
        "llm_usage": [*(state.get("llm_usage") or []), *(result.get("llm_usage") or [])],
    }


__all__ = ["reply_node"]
