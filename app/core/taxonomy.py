# -*- coding: utf-8 -*-
"""售后分类枚举。

四套类型不要混用：
  - ProblemType：用户遇到什么
  - UserAction：用户想让我们做什么
  - TicketType：我们该怎么处理
  - Resolution：最终处理结果
"""
from __future__ import annotations

from enum import StrEnum

TAXONOMY_VERSION = "2026-12-08"


class ProblemType(StrEnum):
    QUALITY = "质量问题"
    WRONG_ITEM = "发错货"
    RETURN_EXCHANGE = "退换货申请"
    LOGISTICS = "物流未收到"
    ORDER_FULFILLMENT = "订单履约"
    INVOICE = "发票与凭证"
    OTHER = "其他"


class UserAction(StrEnum):
    """内部沿用短值，兼容现有规则表。"""

    URGE_SHIPMENT = "催"
    MODIFY = "改"
    CANCEL = "取消"
    EXCHANGE = "换"
    RETURN = "退"
    REPAIR = "修"
    INVOICE = "开票"
    CONSULT = "咨询"
    CLARIFY = "澄清"
    REJECT = "拒绝"
    NONE = "无"


class TicketType(StrEnum):
    REFUND_ONLY = "refund_only"
    RETURN_REFUND = "return_refund"
    EXCHANGE = "exchange"
    REPAIR = "repair"
    LOGISTICS = "logistics"
    URGE_SHIPMENT = "urge_shipment"
    ORDER_MODIFY = "order_modify"
    CANCEL_ORDER = "cancel_order"
    INVOICE = "invoice"
    REJECT = "reject"
    CLARIFY = "clarify"
    COMFORT = "comfort"
    OTHER = "other"


class Resolution(StrEnum):
    REFUNDED = "refunded"
    EXCHANGED = "exchanged"
    REPAIRED = "repaired"
    REJECTED = "rejected"
    CANCELLED = "cancelled"
    CLOSED = "closed"


# 工单类型 → 建议处理结果。clarify/other 不直接产生资金结果。
TICKET_TYPE_RESOLUTION: dict[str, str | None] = {
    TicketType.REFUND_ONLY.value: Resolution.REFUNDED.value,
    TicketType.RETURN_REFUND.value: Resolution.REFUNDED.value,
    TicketType.EXCHANGE.value: Resolution.EXCHANGED.value,
    TicketType.REPAIR.value: Resolution.REPAIRED.value,
    TicketType.REJECT.value: Resolution.REJECTED.value,
    TicketType.LOGISTICS.value: Resolution.CLOSED.value,
    TicketType.URGE_SHIPMENT.value: Resolution.CLOSED.value,
    TicketType.ORDER_MODIFY.value: Resolution.CLOSED.value,
    TicketType.INVOICE.value: Resolution.CLOSED.value,
    TicketType.CANCEL_ORDER.value: Resolution.CANCELLED.value,
    TicketType.CLARIFY.value: None,
    TicketType.COMFORT.value: Resolution.CLOSED.value,
    TicketType.OTHER.value: Resolution.CLOSED.value,
}

# 判完即执行、不需要用户确认的工单类型（平台没有即时对话窗口）。
AUTO_EXECUTE_TICKET_TYPES = {TicketType.CANCEL_ORDER.value}

# 不涉及订单金额/状态变更、校验通过后可直接结案的信息型工单。
# 物流跟进暂不纳入：需要持续跟踪，保留买家确认更稳妥。
INFORMATIONAL_AUTO_CLOSE_TICKET_TYPES = {
    TicketType.INVOICE.value,
    TicketType.URGE_SHIPMENT.value,
}

PROBLEM_TYPE_VALUES = {item.value for item in ProblemType}
USER_ACTION_VALUES = {item.value for item in UserAction}
TICKET_TYPE_VALUES = {item.value for item in TicketType}
RESOLUTION_VALUES = {item.value for item in Resolution}


def normalize_action(value: str | None) -> str:
    """把模型返回动作规范到 UserAction；未知值回落到“无”。"""
    if not value:
        return UserAction.NONE.value
    return value if value in USER_ACTION_VALUES else UserAction.NONE.value


def normalize_problem_type(value: str | None) -> str:
    if value in PROBLEM_TYPE_VALUES:
        return value  # type: ignore[return-value]
    return ProblemType.OTHER.value


__all__ = [
    "TAXONOMY_VERSION",
    "ProblemType",
    "UserAction",
    "TicketType",
    "Resolution",
    "TICKET_TYPE_RESOLUTION",
    "AUTO_EXECUTE_TICKET_TYPES",
    "INFORMATIONAL_AUTO_CLOSE_TICKET_TYPES",
    "PROBLEM_TYPE_VALUES",
    "USER_ACTION_VALUES",
    "TICKET_TYPE_VALUES",
    "RESOLUTION_VALUES",
    "normalize_action",
    "normalize_problem_type",
]
