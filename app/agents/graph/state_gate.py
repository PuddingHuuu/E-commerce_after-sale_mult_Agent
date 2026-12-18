# -*- coding: utf-8 -*-
"""订单状态门禁、统一检索分流与门禁回复节点。"""
from __future__ import annotations

from typing import Any

from app.agents.clarify import build_clarify_reply
from app.agents.comfort import build_comfort_reply
from app.agents.graph.state import AfterSaleState
from app.agents.graph.timings import timed_node
from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.order_ops.alternatives import build_alternative_proposal
from app.order_ops.policy import build_facts_from_snapshot
from app.order_ops.state import GateResult, evaluate_state_gate


def _apply_gate_outcome(
    classification: dict[str, Any],
    decision: dict[str, Any],
    gate: GateResult,
    proposed_actions: dict[str, Any] | None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """把门禁结论落成检索和回复都能使用的“有效决策”。

    allow 分支保留规则层已经生成的 decision；非 allow 分支在这里统一
    算出 ticket_type / policy_ref / resolution，供后续知识检索使用。
    """
    if gate.verdict == "allow" and not proposed_actions:
        return classification, decision

    if proposed_actions:
        options = list(proposed_actions.get("options") or [])
        primary = next(
            (
                option
                for option in options
                if option.get("key") == proposed_actions.get("primary_key")
            ),
            None,
        )
        if primary is None:
            primary = next(
                (option for option in options if option.get("recommended")),
                options[0] if options else {},
            )
        ticket_type = str(primary.get("ticket_type") or "other")
        policy_ref = str(primary.get("policy_ref") or gate.policy_ref)
        reason = str(proposed_actions.get("intro") or gate.reason or "")
        need_human = False
        source = "alternatives"
    elif gate.verdict == "reject":
        ticket_type = "reject"
        policy_ref = str(gate.policy_ref or "订单状态不允许")
        reason = gate.reason or "当前订单状态不支持该售后申请"
        need_human = False
        source = "state_gate"
    elif gate.verdict == "clarify":
        ticket_type = "clarify"
        policy_ref = str(gate.policy_ref or "需补充信息")
        reason = gate.reason or "当前信息不足，需要补充具体诉求"
        need_human = False
        source = "state_gate"
    elif gate.verdict == "comfort":
        ticket_type = "comfort"
        policy_ref = str(gate.policy_ref or "情绪安抚")
        reason = gate.reason or "用户表达不满或投诉，先安抚情绪并提供可选处理方式"
        need_human = False
        source = "state_gate"
    else:
        ticket_type = "other"
        policy_ref = str(gate.policy_ref or "规则未覆盖")
        reason = gate.reason or "需要人工核实"
        need_human = True
        source = "state_gate"

    updated_classification = dict(classification)
    updated_classification.update(
        {
            "ticket_type": ticket_type,
            "policy_ref": policy_ref,
            "need_human": need_human,
            "ticket_type_source": source,
            "resolution": TICKET_TYPE_RESOLUTION.get(ticket_type),
        }
    )
    updated_decision = {
        "ticket_type": ticket_type,
        "freight_payer": "none",
        "sla_hours": 0,
        "need_human": need_human,
        "policy_ref": policy_ref,
        "reason": reason,
    }
    return updated_classification, updated_decision


@timed_node("gate")
def state_gate_node(state: AfterSaleState) -> dict[str, Any]:
    classification = dict(state.get("classification") or {})
    decision = dict(state.get("decision") or {})
    intent = str(classification.get("intent") or "")
    snapshot = state.get("order_facts")
    gate = evaluate_state_gate(
        snapshot,
        classification.get("problem_type", "其他"),
        classification.get("action"),
    )
    product_mismatch = bool(
        classification.get("scope_conflict_kind") == "product"
        and decision.get("ticket_type") == "reject"
    )
    if product_mismatch:
        # 商品不匹配是本次工单本身的范围错误，优先于订单阶段矩阵，走普通回复。
        gate = GateResult(
            verdict="allow",
            phase=gate.phase,
            policy_ref="商品不匹配",
            reason=str(
                decision.get("reason")
                or classification.get("scope_conflict_reason")
                or "描述中的商品与本次勾选商品不一致"
            ),
            allowed_ticket_types=tuple(
                sorted(set(gate.allowed_ticket_types) | {"reject"})
            ),
            allowed_resolutions=gate.allowed_resolutions,
        )

    # 分类器识别出的特殊意图优先于订单阶段矩阵：
    # 乱码/不明确 → 澄清；无关/恶意 → 直接驳回；纯情绪/投诉 → 安抚；明确要求人工 → 转人工。
    if intent == "human_request":
        gate = GateResult(
            verdict="human",
            phase=gate.phase,
            policy_ref="用户主动要求转人工",
            reason="用户明确要求转人工",
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )
    elif snapshot is not None and intent == "complaint":
        gate = GateResult(
            verdict="comfort",
            phase=gate.phase,
            policy_ref="情绪安抚",
            reason="用户表达不满或投诉，未有明确售后动作，先安抚情绪并提供可选处理方式",
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )
    elif snapshot is not None and intent == "gibberish":
        gate = GateResult(
            verdict="clarify",
            phase=gate.phase,
            policy_ref="需补充信息",
            reason=(
                "您刚才提交的内容似乎无法识别，可能是误输入或乱码。"
                "请写明商品/订单遇到的问题、发生时间，以及期望的处理方式"
                "（如退货、换货或维修）"
            ),
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )
    elif snapshot is not None and intent == "unclear":
        gate = GateResult(
            verdict="clarify",
            phase=gate.phase,
            policy_ref="需补充信息",
            reason=(
                "请写明商品/订单遇到的问题、发生时间，以及期望的处理方式"
                "（如退货、换货、维修或修改订单）"
            ),
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )
    elif snapshot is not None and intent == "unrelated":
        gate = GateResult(
            verdict="reject",
            phase=gate.phase,
            policy_ref="申请不合规",
            reason="提交内容与售后无关",
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )
    elif snapshot is not None and intent == "abuse":
        gate = GateResult(
            verdict="reject",
            phase=gate.phase,
            policy_ref="申请不合规",
            reason="提交内容不符合平台规则",
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )

    if (
        classification.get("scope_conflict")
        and decision.get("ticket_type") != "reject"
        and intent not in {"human_request", "unrelated", "abuse", "complaint"}
    ):
        gate = GateResult(
            verdict="clarify",
            phase=gate.phase,
            policy_ref="需补充信息",
            reason=str(
                classification.get("scope_conflict_reason")
                or "请确认本次要处理的商品和数量"
            ),
            allowed_ticket_types=gate.allowed_ticket_types,
            allowed_resolutions=gate.allowed_resolutions,
        )

    if gate.verdict == "allow" and not product_mismatch:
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
    special_intent = intent in {
        "gibberish",
        "unclear",
        "unrelated",
        "abuse",
        "complaint",
        "human_request",
    } or bool(classification.get("scope_conflict"))
    if gate.verdict != "allow" and snapshot and not special_intent:
        facts = build_facts_from_snapshot(snapshot, products=state.get("products") or [])
        effective_scope = classification.get("effective_scope") or []
        if isinstance(effective_scope, list) and effective_scope:
            selected_ids = [int(entry["order_item_id"]) for entry in effective_scope]
            selected_quantities = {
                int(entry["order_item_id"]): int(entry["quantity"])
                for entry in effective_scope
            }
        else:
            selected_ids = list(state.get("order_item_ids") or [])
            selected_quantities = {
                int(item_id): int(quantity)
                for item_id, quantity in (state.get("order_item_quantities") or {}).items()
            }
        proposal = build_alternative_proposal(
            phase=gate.phase.value,
            problem_type=classification.get("problem_type", "其他"),
            action=classification.get("action") or "无",
            facts=facts,
            allowed_ticket_types=gate.allowed_ticket_types,
            order_items=snapshot.get("all_items") or snapshot.get("items") or [],
            selected_item_ids=selected_ids,
            selected_quantities=selected_quantities or None,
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

    classification, decision = _apply_gate_outcome(
        classification,
        decision,
        gate,
        proposed_actions,
    )
    reply_mode = "gate" if (proposed_actions or gate.verdict != "allow") else "agent"
    return {
        "order_phase": gate.phase.value,
        "gate": gate.as_dict(),
        "allowed_ticket_types": list(gate.allowed_ticket_types),
        "proposed_actions": proposed_actions,
        "classification": classification,
        "decision": decision,
        "reply_mode": reply_mode,
    }


def route_after_retrieval(state: AfterSaleState) -> str:
    """所有分支统一检索后，按门禁结果选择回复渲染方式。"""
    if state.get("proposed_actions"):
        return "gate_reply"
    gate = state.get("gate") or {}
    return "reply" if gate.get("verdict") == "allow" else "gate_reply"


def _render_template(template: str, variables: dict[str, Any]) -> str:
    rendered = template
    for key, value in variables.items():
        rendered = rendered.replace("{" + key + "}", str(value))
    return rendered.strip()


def _options_text(proposal: dict[str, Any]) -> str:
    lines: list[str] = []
    for index, option in enumerate(proposal.get("options") or [], start=1):
        suffix = "（推荐）" if option.get("recommended") else ""
        lines.append(
            f"{index}. {option.get('label') or ''}{suffix}：{option.get('description') or ''}"
        )
    return "\n".join(lines)


def _proposal_reply(proposal: dict[str, Any]) -> str:
    lines = [str(proposal.get("intro") or "当前操作无法直接办理，您可以选择：")]
    for index, option in enumerate(proposal.get("options") or [], start=1):
        suffix = "（推荐）" if option.get("recommended") else ""
        lines.append(
            f"{index}. {option.get('label') or ''}{suffix}：{option.get('description') or ''}"
        )
    lines.append("请选择要执行的处理方式，选择后系统会按对应方案继续处理。")
    return "\n".join(lines)


@timed_node("gate_reply", accumulate=True)
def gate_reply_node(state: AfterSaleState) -> dict[str, Any]:
    gate = state.get("gate") or {}
    verdict = gate.get("verdict") or "human"
    gate_reason = gate.get("reason") or "当前订单状态需要进一步确认"
    classification = dict(state.get("classification") or {})
    decision = dict(state.get("decision") or {})
    knowledge = state.get("knowledge") or {}
    proposal = state.get("proposed_actions") or {}
    options = list(proposal.get("options") or [])
    scripts = knowledge.get("scripts") or []
    template = str((scripts[0] if scripts else {}).get("template") or "").strip()
    citations = knowledge.get("citations") or {
        "policy_ref": gate.get("policy_ref") or "订单状态不允许"
    }
    policy_ref = str(
        decision.get("policy_ref")
        or classification.get("policy_ref")
        or gate.get("policy_ref")
        or "订单状态不允许"
    )
    comfort_options: list[str] | None = None
    comfort_target: str | None = None

    if options:
        primary = next(
            (
                option
                for option in options
                if option.get("key") == proposal.get("primary_key")
            ),
            None,
        )
        if primary is None:
            primary = next(
                (option for option in options if option.get("recommended")),
                options[0],
            )
        ticket_type = str(decision.get("ticket_type") or primary.get("ticket_type") or "other")
        policy_ref = str(primary.get("policy_ref") or policy_ref)
        need_human = False
        resolution = TICKET_TYPE_RESOLUTION.get(ticket_type)
        reason = str(proposal.get("intro") or decision.get("reason") or gate_reason)
        if template and "{options}" in template:
            reply = _render_template(
                template,
                {
                    "intro": reason,
                    "options": _options_text(proposal),
                    "reason": gate_reason,
                },
            )
        else:
            reply = _proposal_reply(proposal)
    elif verdict == "reject":
        ticket_type = "reject"
        need_human = False
        resolution = "rejected"
        reason = gate_reason
        if template:
            reply = _render_template(
                template,
                {"reason": gate_reason, "policy_ref": policy_ref},
            )
        else:
            reply = (
                f"当前订单状态不支持该售后申请：{gate_reason}。"
                "如仍有疑问，可以联系人工客服。"
            )
    elif verdict == "clarify":
        ticket_type = "clarify"
        need_human = False
        resolution = None
        reason = gate_reason
        reply = build_clarify_reply(gate_reason, template)
    elif verdict == "comfort":
        ticket_type = "comfort"
        need_human = False
        resolution = TICKET_TYPE_RESOLUTION.get("comfort")
        reason = gate_reason
        comfort = build_comfort_reply(
            description=str(state.get("description") or ""),
            snapshot=state.get("order_facts") or {},
            products=state.get("products") or [],
            emotion=str(state.get("emotion") or "calm"),
            knowledge=knowledge,
        )
        reply = comfort["reply"]
        comfort_options = comfort["options"]
        comfort_target = comfort["target"]
    else:
        ticket_type = "other"
        need_human = True
        resolution = TICKET_TYPE_RESOLUTION.get("other")
        reason = gate_reason
        if template:
            reply = _render_template(template, {"reason": gate_reason})
        else:
            reply = f"该情况需要人工核实：{gate_reason}。这边已为您转接人工客服。"

    classification.update(
        {
            "ticket_type": ticket_type,
            "policy_ref": policy_ref,
            "need_human": need_human,
            "ticket_type_source": "alternatives" if options else "state_gate",
            "resolution": resolution,
        }
    )
    decision = {
        "ticket_type": ticket_type,
        "freight_payer": "none",
        "sla_hours": 0,
        "need_human": need_human,
        "policy_ref": policy_ref,
        "reason": reason,
    }
    ticket_result = {
        "reply": reply,
        "resolution": resolution,
        "need_human": need_human,
        "reason": reason,
        "citations": citations,
        "order_update_plan": None,
        "reply_source": "template",
        "model": "comfort-template" if verdict == "comfort" else "state-gate",
    }
    if comfort_options is not None:
        ticket_result["comfort_options"] = comfort_options
        ticket_result["comfort_target"] = comfort_target
    return {
        "classification": classification,
        "decision": decision,
        "ticket_result": ticket_result,
    }


__all__ = [
    "gate_reply_node",
    "route_after_retrieval",
    "state_gate_node",
]
