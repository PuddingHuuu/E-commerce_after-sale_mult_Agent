# -*- coding: utf-8 -*-
"""订单状态门禁与门禁回复节点。"""
from __future__ import annotations

from typing import Any

from app.agents.graph.state import AfterSaleState
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.order_ops.state import GateResult, evaluate_state_gate


def state_gate_node(state: AfterSaleState) -> dict[str, Any]:
    classification = dict(state.get("classification") or {})
    decision = dict(state.get("decision") or {})
    gate = evaluate_state_gate(
        state.get("order_facts"),
        classification.get("problem_type", "其他"),
        classification.get("action"),
    )

    if gate.verdict == "allow":
        ticket_type = decision.get("ticket_type")
        if not ticket_type or ticket_type not in gate.allowed_ticket_types:
            gate = GateResult(
                verdict="reject",
                phase=gate.phase,
                policy_ref="订单状态不允许",
                reason=f"规则结果 {ticket_type or '空'} 不在当前订单状态的允许范围",
                allowed_ticket_types=gate.allowed_ticket_types,
                allowed_resolutions=gate.allowed_resolutions,
            )

    return {
        "order_phase": gate.phase.value,
        "gate": gate.as_dict(),
        "allowed_ticket_types": list(gate.allowed_ticket_types),
    }


def route_after_gate(state: AfterSaleState) -> str:
    gate = state.get("gate") or {}
    return "knowledge_retrieval" if gate.get("verdict") == "allow" else "gate_reply"


def gate_reply_node(state: AfterSaleState) -> dict[str, Any]:
    gate = state.get("gate") or {}
    verdict = gate.get("verdict") or "human"
    reason = gate.get("reason") or "当前订单状态需要进一步确认"
    policy_ref = gate.get("policy_ref") or "订单状态不允许"
    classification = dict(state.get("classification") or {})

    if verdict == "reject":
        ticket_type = "reject"
        need_human = False
        resolution = "rejected"
        reply = f"当前订单状态不支持该售后申请：{reason}。如仍有疑问，可以联系人工客服。"
    elif verdict == "clarify":
        ticket_type = "clarify"
        need_human = False
        resolution = None
        reply = f"还需要先确认一下：{reason}。请补充信息后我们再继续处理。"
    else:
        ticket_type = "other"
        need_human = True
        resolution = TICKET_TYPE_RESOLUTION.get("other")
        reply = f"该情况需要人工核实：{reason}。这边已为您转接人工客服。"

    decision = {
        "ticket_type": ticket_type,
        "freight_payer": "none",
        "sla_hours": 0,
        "need_human": need_human,
        "policy_ref": policy_ref,
        "reason": reason,
    }
    classification.update(
        {
            "ticket_type": ticket_type,
            "policy_ref": policy_ref,
            "need_human": need_human,
            "ticket_type_source": "state_gate",
        }
    )
    knowledge = {
        "citations": {"policy_ref": policy_ref},
        "warnings": [],
    }
    ticket_result = {
        "reply": reply,
        "resolution": resolution,
        "need_human": need_human,
        "reason": reason,
        "citations": knowledge["citations"],
        "order_update_plan": None,
        "reply_source": "template",
        "model": "state-gate",
    }
    return {
        "classification": classification,
        "decision": decision,
        "knowledge": knowledge,
        "ticket_result": ticket_result,
    }


__all__ = ["state_gate_node", "route_after_gate", "gate_reply_node"]
