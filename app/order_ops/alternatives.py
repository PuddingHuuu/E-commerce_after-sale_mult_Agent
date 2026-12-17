# -*- coding: utf-8 -*-
"""不可执行诉求的替代方案。

门禁或规则判定当前操作无法办理时，不做“直接驳回”，而是给出可执行的
替代动作或操作指引，由买家选择后再执行。这里只做确定性映射，不调用模型。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.core.taxonomy import TICKET_TYPE_RESOLUTION
from app.order_ops.policy import OrderFacts, SPECIAL_CATEGORIES


@dataclass(frozen=True)
class AlternativeOption:
    key: str
    label: str
    description: str
    kind: str  # execute / guidance / human
    ticket_type: str
    resolution: str | None
    policy_ref: str
    recommended: bool = False
    execution_type: str | None = None
    payload: dict[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "label": self.label,
            "description": self.description,
            "kind": self.kind,
            "ticket_type": self.ticket_type,
            "resolution": self.resolution,
            "policy_ref": self.policy_ref,
            "recommended": self.recommended,
            "execution_type": self.execution_type,
            "payload": self.payload,
        }


@dataclass(frozen=True)
class AlternativeProposal:
    intro: str
    options: tuple[AlternativeOption, ...]
    phase: str
    source: str = "state_gate"

    @property
    def primary(self) -> AlternativeOption:
        return next((option for option in self.options if option.recommended), self.options[0])

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "source": self.source,
            "phase": self.phase,
            "intro": self.intro,
            "primary_key": self.primary.key,
            "options": [option.as_dict() for option in self.options],
        }


def _execute_option(
    *,
    key: str,
    label: str,
    description: str,
    ticket_type: str,
    policy_ref: str,
    recommended: bool = True,
    execution_type: str | None = None,
) -> AlternativeOption:
    return AlternativeOption(
        key=key,
        label=label,
        description=description,
        kind="execute",
        ticket_type=ticket_type,
        resolution=TICKET_TYPE_RESOLUTION.get(ticket_type),
        policy_ref=policy_ref,
        recommended=recommended,
        execution_type=execution_type,
    )


def _guidance_option(
    *,
    key: str,
    label: str,
    description: str,
    policy_ref: str,
    recommended: bool = False,
) -> AlternativeOption:
    return AlternativeOption(
        key=key,
        label=label,
        description=description,
        kind="guidance",
        ticket_type="other",
        resolution="closed",
        policy_ref=policy_ref,
        recommended=recommended,
    )


def _human_option() -> AlternativeOption:
    return AlternativeOption(
        key="transfer_human",
        label="转人工客服",
        description="由平台客服核实订单和物流后继续处理。",
        kind="human",
        ticket_type="other",
        resolution=None,
        policy_ref="订单状态不允许",
    )


def _is_full_selection(
    order_items: list[dict[str, Any]],
    selected_item_ids: list[int] | None,
    selected_quantities: dict[int, int] | None = None,
) -> bool:
    items = [item for item in order_items if item.get("id") is not None]
    if not items:
        return False
    qmap = {
        int(item_id): int(quantity)
        for item_id, quantity in (selected_quantities or {}).items()
        if int(quantity or 0) > 0
    }
    selected = {int(item_id) for item_id in (selected_item_ids or [])}
    if not selected and not qmap:
        return True
    selected |= set(qmap.keys())
    for item in items:
        remaining = max(
            0,
            int(item.get("quantity") or 0) - int(item.get("refund_quantity") or 0),
        )
        if remaining <= 0:
            continue
        item_id = int(item["id"])
        if item_id not in selected:
            return False
        if qmap:
            qty = qmap.get(item_id, int(item.get("quantity") or 0))
            if qty < remaining:
                return False
    return True


def build_alternative_proposal(
    *,
    phase: str,
    problem_type: str,
    action: str,
    facts: OrderFacts,
    allowed_ticket_types: list[str] | tuple[str, ...],
    order_items: list[dict[str, Any]],
    selected_item_ids: list[int] | None,
    selected_quantities: dict[int, int] | None = None,
    policy_ref: str | None = None,
) -> AlternativeProposal | None:
    """根据订单阶段与用户诉求生成替代方案；没有安全替代时返回 None。"""
    if action in {"拒绝"} or policy_ref in {"合规底线", "申请不合规"}:
        return None
    if phase in {"unknown", "refunding", "cancelled", "completed"}:
        return None

    allowed = set(allowed_ticket_types)
    options: list[AlternativeOption] = []
    intro = ""

    if phase == "in_transit":
        full_selection = _is_full_selection(
            order_items,
            selected_item_ids,
            selected_quantities,
        )
        is_quality_issue = problem_type in {"质量问题", "发错货"}
        is_return_intent = problem_type == "退换货申请" or (
            problem_type == "订单履约" and action == "取消"
        )

        if is_quality_issue:
            intro = "查询到订单已发货但还未签收，暂时无法直接判断质量/发错货。您可以选择："
            sign_policy = "15天质量问题换货" if problem_type == "质量问题" else "发错货→优先补发"
            sign_label = (
                "签收后申请质量问题售后"
                if problem_type == "质量问题"
                else "签收后核实发错货并申请补发/退货"
            )
            options.append(
                _guidance_option(
                    key="sign_and_inspect",
                    label=sign_label,
                    description="签收后按实际情况申请换货、退货或维修，平台规则继续保障。",
                    policy_ref=sign_policy,
                    recommended=True,
                )
            )
            if full_selection:
                options.append(
                    _execute_option(
                        key="intercept_return_refund",
                        label="拦截物流，退货退款",
                        description="通知商家/快递拦截包裹，退回验收后原路退款；拦截失败请拒收。",
                        ticket_type="return_refund",
                        policy_ref="在途退货退款",
                        recommended=False,
                        execution_type="in_transit_refund",
                    )
                )
            options.append(_human_option())
        elif is_return_intent or action == "换":
            intro = "查询到订单已发货但还未签收，无法直接签收后退货。您可以选择："
            if action in {"退", "取消"} and full_selection:
                options.append(
                    _execute_option(
                        key="intercept_return_refund",
                        label="拦截物流，退货退款",
                        description="通知商家/快递拦截包裹，退回验收后原路退款；拦截失败请拒收。",
                        ticket_type="return_refund",
                        policy_ref="在途退货退款",
                        execution_type="in_transit_refund",
                    )
                )
            if action != "换":
                wait_policy = "7天无理由"
                if facts.category not in SPECIAL_CATEGORIES:
                    options.append(
                        _guidance_option(
                            key="wait_until_signed",
                            label="签收后申请 7 天无理由退货",
                            description="签收后 7 天内、商品完好，可重新提交换货/退货申请。",
                            policy_ref=wait_policy,
                        )
                    )
            else:
                options.append(
                    _guidance_option(
                        key="wait_until_signed",
                        label="签收后申请换货",
                        description="签收后 7 天内可按规则提交换货申请。",
                        policy_ref="7天无理由",
                    )
                )
            options.append(_human_option())
        else:
            return None

    elif phase == "unpaid" and problem_type in {"退换货申请", "质量问题", "发错货"}:
        intro = "订单尚未付款，退款或实物售后不适用。您可以取消该订单："
        options.append(
            _execute_option(
                key="cancel_unpaid_order",
                label="取消未付款订单",
                description="订单关闭，不会产生任何扣款。",
                ticket_type="cancel_order",
                policy_ref="未付款取消",
            )
        )
        options.append(_human_option())

    elif phase == "paid_unshipped" and problem_type in {"质量问题", "发错货"}:
        intro = "商品尚未发出，暂时无法判定质量或发错货。您可以选择："
        options.append(
            _execute_option(
                key="cancel_unshipped_refund",
                label="取消订单并退款",
                description="订单尚未发货，可直接取消并原路退款。",
                ticket_type="refund_only",
                policy_ref="未发货退款",
            )
        )
        options.append(
            _guidance_option(
                key="wait_and_inspect",
                label="等待发货，签收后验收再申请",
                description="收到商品后如仍有质量问题/发错货，可按售后规则申请换货、退货或维修。",
                policy_ref="15天质量问题换货" if problem_type == "质量问题" else "发错货→优先补发",
            )
        )
        options.append(_human_option())

    elif phase == "signed" and action == "取消":
        days = facts.days_since_sign
        if (
            days is not None
            and days <= 7
            and facts.category not in SPECIAL_CATEGORIES
            and facts.product_intact is not False
        ):
            intro = "订单已签收，不能直接取消。您可以在 7 天无理由期限内申请退货退款："
            options.append(
                _execute_option(
                    key="seven_day_return",
                    label="按 7 天无理由退货退款",
                    description="提交退货申请，按页面提示寄回商品；平台收货后退款。",
                    ticket_type="return_refund",
                    policy_ref="7天无理由",
                )
            )
            options.append(_human_option())
        else:
            return None

    else:
        return None

    # 过滤掉当前订单状态不允许的票种，避免门禁再次拦截
    options = [option for option in options if option.ticket_type in allowed or option.kind == "human"]
    if not any(option.kind == "execute" for option in options) and not any(
        option.kind == "guidance" for option in options
    ):
        return None

    return AlternativeProposal(
        intro=intro,
        options=tuple(options),
        phase=phase,
    )


def proposal_reply(proposal: AlternativeProposal) -> str:
    lines = [proposal.intro]
    for index, option in enumerate(proposal.options, start=1):
        suffix = "（推荐）" if option.recommended else ""
        lines.append(f"{index}. {option.label}{suffix}：{option.description}")
    lines.append("请选择要执行的处理方式，选择后系统会按对应方案继续处理。")
    return "\n".join(lines)


__all__ = [
    "AlternativeOption",
    "AlternativeProposal",
    "build_alternative_proposal",
    "proposal_reply",
]
