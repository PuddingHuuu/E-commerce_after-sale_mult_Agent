# -*- coding: utf-8 -*-
"""订单状态门禁与门禁回复节点。"""
from __future__ import annotations

from typing import Any

from app.agents.graph.state import AfterSaleState
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.order_ops.alternatives import build_alternative_proposal
from app.order_ops.policy import build_facts_from_snapshot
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

    proposed_actions = None
    snapshot = state.get("order_facts")
    if gate.verdict != "allow" and snapshot:
        facts = build_facts_from_snapshot(snapshot, products=state.get("products") or [])
        proposal = build_alternative_proposal(
            phase=gate.phase.value,
            problem_type=classification.get("problem_type", "其他"),
            action=classification.get("action") or "无",
            facts=facts,
            allowed_ticket_types=gate.allowed_ticket_types,
            order_items=snapshot.get("items") or [],
            selected_item_ids=state.get("order_item_ids") or [],
            policy_ref=gate.policy_ref,
        )
        if proposal and proposal.primary.ticket_type in gate.allowed_ticket_types:
            proposed_actions = proposal.as_dict()
            gate = GateResult(
                verdict="alternative",
                phase=gate.phase,
                policy_ref=proposal.primary.policy_ref,
                reason=proposal.intro,
                allowed_ticket_types=gate.allowed_ticket_types,
                allowed_resolutions=gate.allowed_resolutions,
            )

    return {
        "order_phase": gate.phase.value,
        "gate": gate.as_dict(),
        "allowed_ticket_types": list(gate.allowed_ticket_types),
        "proposed_actions": proposed_actions,
    }


def route_after_gate(state: AfterSaleState) -> str:
    if state.get("proposed_actions"):
        return "gate_reply"
    gate = state.get("gate") or {}
    return "knowledge_retrieval" if gate.get("verdict") == "allow" else "gate_reply"


def _proposal_reply(proposal: dict[str, Any]) -> str:
    lines = [str(proposal.get("intro") or "当前操作无法直接办理，您可以选择：")]
    for index, option in enumerate(proposal.get("options") or [], start=1):
        suffix = "（推荐）" if option.get("recommended") else ""
        lines.append(
            f"{index}. {option.get('label') or ''}{suffix}：{option.get('description') or ''}"
        )
    lines.append("请选择要执行的处理方式，选择后系统会按对应方案继续处理。")
    return "\n".join(lines)


def gate_reply_node(state: AfterSaleState) -> dict[str, Any]:
    gate = state.get("gate") or {}
    verdict = gate.get("verdict") or "human"
    reason = gate.get("reason") or "当前订单状态需要进一步确认"
    policy_ref = gate.get("policy_ref") or "订单状态不允许"
    classification = dict(state.get("classification") or {})
    proposal = state.get("proposed_actions") or {}
    options = proposal.get("options") or []

    if options:
        primary = next(
            (option for option in options if option.get("recommended")),
            options[0],
        )
        ticket_type = str(primary.get("ticket_type") or "other")
        need_human = False
        resolution = TICKET_TYPE_RESOLUTION.get(ticket_type)
        policy_ref = str(primary.get("policy_ref") or policy_ref)
        reason = str(proposal.get("intro") or reason)
        reply = _proposal_reply(proposal)
    elif verdict == "reject":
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
            "ticket_type_source": "alternatives" if options else "state_gate",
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
