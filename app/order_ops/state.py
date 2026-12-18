# -*- coding: utf-8 -*-
"""订单阶段与状态策略。

这里只做确定性判断：
  - 当前订单处于哪个阶段
  - 该阶段允许哪些问题类型 / 动作 / 工单类型 / 处理结果
  - 哪些诉求直接驳回、澄清或转人工

不调用 LLM，不修改数据库。
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from app.core.taxonomy import TICKET_TYPE_RESOLUTION


class OrderPhase(StrEnum):
    UNPAID = "unpaid"
    PAID_UNSHIPPED = "paid_unshipped"
    IN_TRANSIT = "in_transit"
    SIGNED = "signed"
    COMPLETED = "completed"
    REFUNDING = "refunding"
    CANCELLED = "cancelled"
    UNKNOWN = "unknown"


Verification = str  # allow / reject / clarify / human / alternative / comfort


@dataclass(frozen=True)
class HardReject:
    problem_types: frozenset[str]  # {"*"} 表示全部
    actions: frozenset[str]        # {"*"} 表示全部
    reason: str

    def matches(self, problem_type: str, action: str) -> bool:
        problem_ok = "*" in self.problem_types or problem_type in self.problem_types
        action_ok = "*" in self.actions or action in self.actions
        return problem_ok and action_ok


@dataclass(frozen=True)
class StateRule:
    allowed_problem_types: frozenset[str]
    allowed_actions: frozenset[str]
    allowed_ticket_types: frozenset[str]
    allowed_resolutions: frozenset[str]
    hard_rejects: tuple[HardReject, ...] = ()

    def hard_reject_reason(self, problem_type: str, action: str) -> str | None:
        for rule in self.hard_rejects:
            if rule.matches(problem_type, action):
                return rule.reason
        return None


@dataclass(frozen=True)
class GateResult:
    verdict: Verification
    phase: OrderPhase
    policy_ref: str
    reason: str
    allowed_ticket_types: tuple[str, ...] = ()
    allowed_resolutions: tuple[str, ...] = ()

    def as_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "phase": self.phase.value,
            "policy_ref": self.policy_ref,
            "reason": self.reason,
            "allowed_ticket_types": list(self.allowed_ticket_types),
            "allowed_resolutions": list(self.allowed_resolutions),
        }


def _s(*values: str) -> frozenset[str]:
    return frozenset(values)


STATE_POLICY: dict[OrderPhase, StateRule] = {
    OrderPhase.UNPAID: StateRule(
        allowed_problem_types=_s("订单履约", "其他"),
        allowed_actions=_s("取消", "退", "改", "换", "澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s("cancel_order", "order_modify", "clarify", "reject", "other"),
        allowed_resolutions=_s("cancelled", "rejected", "closed"),
        hard_rejects=(
            HardReject(_s("质量问题", "发错货", "物流未收到", "发票与凭证"), _s("*"), "订单未付款，当前诉求不适用"),
            HardReject(_s("退换货申请"), _s("*"), "订单未付款，无需退款；如不需要可以取消订单"),
            HardReject(_s("*"), _s("催"), "订单未付款，无法发货"),
            HardReject(_s("*"), _s("开票"), "订单付款后才能开票"),
            HardReject(_s("*"), _s("修"), "订单未付款，无法进入维修流程"),
        ),
    ),
    OrderPhase.PAID_UNSHIPPED: StateRule(
        allowed_problem_types=_s("订单履约", "退换货申请", "发票与凭证", "其他"),
        allowed_actions=_s("催", "改", "取消", "退", "换", "开票", "澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s(
            "urge_shipment", "order_modify", "refund_only", "invoice", "clarify", "reject", "other",
        ),
        allowed_resolutions=_s("refunded", "rejected", "closed"),
        hard_rejects=(
            HardReject(_s("质量问题"), _s("*"), "商品尚未发出，无法判定质量"),
            HardReject(_s("发错货"), _s("*"), "商品尚未发出，无法确认发错货"),
            HardReject(_s("物流未收到"), _s("*"), "订单尚未发货，不存在物流未收到"),
        ),
    ),
    OrderPhase.IN_TRANSIT: StateRule(
        allowed_problem_types=_s("物流未收到", "订单履约", "发票与凭证", "其他"),
        allowed_actions=_s("退", "改", "换", "开票", "澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s(
            "logistics", "return_refund", "order_modify", "invoice", "clarify", "reject", "other",
        ),
        allowed_resolutions=_s("refunded", "rejected", "closed"),
        hard_rejects=(
            HardReject(_s("质量问题"), _s("*"), "订单尚未签收，请签收后再申请质量问题"),
            HardReject(_s("发错货"), _s("*"), "订单尚未签收，请签收后再确认发错货"),
            HardReject(_s("退换货申请"), _s("*"), "订单尚未签收，签收后按 7 天无理由处理"),
            HardReject(_s("*"), _s("取消"), "已发货订单不能直接取消，可拒收或联系物流处理"),
            HardReject(_s("*"), _s("修"), "订单尚未签收，无法进入维修流程"),
        ),
    ),
    OrderPhase.SIGNED: StateRule(
        allowed_problem_types=_s("质量问题", "发错货", "退换货申请", "发票与凭证", "其他"),
        allowed_actions=_s("换", "退", "修", "开票", "澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s(
            "exchange", "return_refund", "repair", "invoice", "reject", "clarify", "other",
        ),
        allowed_resolutions=_s("refunded", "exchanged", "repaired", "rejected", "closed"),
        hard_rejects=(
            HardReject(_s("订单履约"), _s("*"), "订单已签收，不能直接取消或修改"),
            HardReject(_s("物流未收到"), _s("*"), "订单已签收，物流状态矛盾，请核实"),
            HardReject(_s("*"), _s("取消"), "订单已签收，不能直接取消"),
            HardReject(_s("*"), _s("催"), "订单已签收，不存在催发货"),
        ),
    ),
    OrderPhase.COMPLETED: StateRule(
        allowed_problem_types=_s("质量问题", "发票与凭证", "其他"),
        allowed_actions=_s("换", "退", "修", "开票", "澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s(
            "exchange", "return_refund", "repair", "invoice", "reject", "clarify", "other",
        ),
        allowed_resolutions=_s("refunded", "exchanged", "repaired", "rejected", "closed"),
        hard_rejects=(
            HardReject(_s("订单履约"), _s("*"), "订单已完成，不能取消或修改"),
            HardReject(_s("物流未收到"), _s("*"), "订单已完成，不存在物流未收到"),
            HardReject(_s("发错货"), _s("*"), "订单已完成，发错货需在签收后 15 天内申请"),
            HardReject(_s("退换货申请"), _s("*"), "已完成订单超过 7 天无理由期限，如质量问题请按质量问题申请"),
            HardReject(_s("*"), _s("取消"), "订单已完成，不能直接取消"),
            HardReject(_s("*"), _s("催"), "订单已完成，不存在催发货"),
        ),
    ),
    OrderPhase.REFUNDING: StateRule(
        allowed_problem_types=_s("其他"),
        allowed_actions=_s("澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s("clarify", "reject", "other"),
        allowed_resolutions=_s("rejected", "closed"),
        hard_rejects=(
            HardReject(
                _s("质量问题", "发错货", "退换货申请", "订单履约", "物流未收到", "发票与凭证"),
                _s("*"),
                "退款处理中，请勿重复申请，可咨询退款进度",
            ),
        ),
    ),
    OrderPhase.CANCELLED: StateRule(
        allowed_problem_types=_s("其他"),
        allowed_actions=_s("澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s("reject",),
        allowed_resolutions=_s("rejected"),
        hard_rejects=(HardReject(_s("*"), _s("*"), "订单已取消，不能再次申请售后"),),
    ),
    OrderPhase.UNKNOWN: StateRule(
        allowed_problem_types=_s("其他"),
        allowed_actions=_s("澄清", "无", "拒绝", "咨询"),
        allowed_ticket_types=_s("clarify", "reject"),
        allowed_resolutions=_s("rejected", "closed"),
    ),
}


def derive_phase(
    order_status: str,
    payment_status: str,
    shipping_status: str,
) -> OrderPhase:
    if order_status == "cancelled":
        return OrderPhase.CANCELLED
    if order_status == "refunding" or payment_status == "refunding":
        return OrderPhase.REFUNDING
    if payment_status == "unpaid" or order_status == "pending_payment":
        return OrderPhase.UNPAID
    if order_status == "pending_shipment":
        return OrderPhase.PAID_UNSHIPPED
    if order_status == "shipped" or shipping_status == "shipped":
        return OrderPhase.IN_TRANSIT
    if order_status == "received":
        return OrderPhase.SIGNED
    if order_status == "completed" or shipping_status == "delivered":
        return OrderPhase.COMPLETED
    if shipping_status == "unshipped":
        return OrderPhase.PAID_UNSHIPPED
    return OrderPhase.UNKNOWN


def phase_from_snapshot(snapshot: dict[str, Any] | None) -> OrderPhase:
    if not snapshot:
        return OrderPhase.UNKNOWN
    return derive_phase(
        str(snapshot.get("order_status") or ""),
        str(snapshot.get("payment_status") or ""),
        str(snapshot.get("shipping_status") or ""),
    )


def _normalize_action(action: str | None) -> str:
    value = (action or "").strip()
    if value in {"", "未表态", "无"}:
        return "无"
    return value


def evaluate_state_gate(
    snapshot: dict[str, Any] | None,
    problem_type: str,
    action: str | None,
) -> GateResult:
    phase = phase_from_snapshot(snapshot)
    rule = STATE_POLICY[phase]
    normalized_action = _normalize_action(action)
    problem_type = problem_type or "其他"

    hard_reason = rule.hard_reject_reason(problem_type, normalized_action)
    if hard_reason:
        return GateResult(
            "reject", phase, "订单状态不允许", hard_reason,
            tuple(sorted(rule.allowed_ticket_types)),
            tuple(sorted(rule.allowed_resolutions)),
        )

    if phase == OrderPhase.UNKNOWN:
        return GateResult("human", phase, "规则未覆盖", "无法确定订单状态，需要人工核实")

    if problem_type == "其他" and normalized_action != "拒绝":
        return GateResult(
            "clarify", phase, "需补充信息",
            "请写明商品/订单遇到的问题、发生时间，以及期望的处理方式（如退货、换货或维修）",
            tuple(sorted(rule.allowed_ticket_types)),
            tuple(sorted(rule.allowed_resolutions)),
        )
    if normalized_action == "拒绝":
        return GateResult(
            "reject", phase, "申请不合规", "用户诉求不符合平台售后规则",
            tuple(sorted(rule.allowed_ticket_types)),
            tuple(sorted(rule.allowed_resolutions)),
        )

    if problem_type not in rule.allowed_problem_types:
        return GateResult(
            "reject", phase, "订单状态不允许",
            f"当前订单状态不支持「{problem_type}」售后",
            tuple(sorted(rule.allowed_ticket_types)),
            tuple(sorted(rule.allowed_resolutions)),
        )
    if normalized_action not in rule.allowed_actions:
        return GateResult(
            "reject", phase, "订单状态不允许",
            f"当前订单状态不支持「{normalized_action}」动作",
            tuple(sorted(rule.allowed_ticket_types)),
            tuple(sorted(rule.allowed_resolutions)),
        )

    return GateResult(
        "allow", phase, "订单状态允许", "",
        tuple(sorted(rule.allowed_ticket_types)),
        tuple(sorted(rule.allowed_resolutions)),
    )


def validate_transition(
    order_status: str,
    payment_status: str,
    shipping_status: str,
    resolution: str,
) -> tuple[bool, str]:
    phase = derive_phase(order_status, payment_status, shipping_status)
    rule = STATE_POLICY[phase]
    if resolution not in rule.allowed_resolutions:
        return False, f"订单阶段 {phase.value} 不允许处理结果 {resolution}"
    if resolution == "cancelled" and phase != OrderPhase.UNPAID:
        return False, "只有未付款订单可以直接取消"
    if resolution == "refunded" and phase in {
        OrderPhase.UNPAID, OrderPhase.REFUNDING, OrderPhase.CANCELLED, OrderPhase.UNKNOWN,
    }:
        return False, "当前订单阶段不允许退款"
    if resolution in {"exchanged", "repaired"} and phase not in {
        OrderPhase.SIGNED, OrderPhase.COMPLETED,
    }:
        return False, "只有已签收/已完成订单可以换货或维修"
    return True, ""


def validate_ticket_resolution(ticket_type: str, resolution: str) -> tuple[bool, str]:
    expected = TICKET_TYPE_RESOLUTION.get(ticket_type)
    if expected is None:
        return False, f"工单类型 {ticket_type} 没有对应的处理结果"
    if resolution != expected:
        return False, f"工单类型 {ticket_type} 应使用 {expected}，实际为 {resolution}"
    return True, ""


__all__ = [
    "OrderPhase",
    "GateResult",
    "StateRule",
    "HardReject",
    "STATE_POLICY",
    "derive_phase",
    "phase_from_snapshot",
    "evaluate_state_gate",
    "validate_transition",
    "validate_ticket_resolution",
]
