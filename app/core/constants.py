from enum import StrEnum


class Role(StrEnum):
    CONSUMER = "consumer"
    PLATFORM = "platform"
    MERCHANT = "merchant"


class TicketStatus(StrEnum):
    AI_PROCESSING = "ai_processing"
    AWAITING_CLARIFICATION = "awaiting_clarification"
    AWAITING_FEEDBACK = "awaiting_feedback"
    WAITING_HUMAN = "waiting_human"
    HUMAN_PROCESSING = "human_processing"
    WAITING_MERCHANT = "waiting_merchant"
    EXECUTING = "executing"
    RESOLVED = "resolved"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class ConversationStatus(StrEnum):
    WAITING = "waiting"
    HUMAN = "human"
    CLOSED = "closed"


class MessageSender(StrEnum):
    CUSTOMER = "customer"
    PLATFORM = "platform"
    MERCHANT = "merchant"
    SYSTEM = "system"


class TicketGroup(StrEnum):
    AI = "ai"
    MERCHANT = "merchant"
    HUMAN = "human"
    ENDED = "ended"


TICKET_GROUP_STATUSES: dict[TicketGroup, tuple[str, ...]] = {
    TicketGroup.AI: (
        TicketStatus.AI_PROCESSING,
        TicketStatus.AWAITING_CLARIFICATION,
        TicketStatus.AWAITING_FEEDBACK,
    ),
    TicketGroup.MERCHANT: (TicketStatus.WAITING_MERCHANT,),
    TicketGroup.HUMAN: (
        TicketStatus.WAITING_HUMAN,
        TicketStatus.HUMAN_PROCESSING,
        TicketStatus.EXECUTING,
    ),
    TicketGroup.ENDED: (TicketStatus.RESOLVED, TicketStatus.CLOSED, TicketStatus.CANCELLED),
}

TICKET_STATUS_GROUP: dict[str, TicketGroup] = {
    status: group
    for group, statuses in TICKET_GROUP_STATUSES.items()
    for status in statuses
}

ORDER_TABS: dict[str, tuple[str, ...]] = {
    "pending_payment": ("pending_payment",),
    "pending_shipment": ("pending_shipment",),
    "shipped": ("shipped",),
    "received": ("received",),
    "completed": ("completed",),
    "after_sale": ("refunding",),
    "cancelled": ("cancelled",),
}

# 问题类型：由分类 Agent 判定，回答"用户遇到什么"
PROBLEM_TYPE_LABELS: dict[str, str] = {
    "质量问题": "质量问题",
    "发错货": "发错货",
    "退换货申请": "退换货申请",
    "物流未收到": "物流未收到",
    "订单履约": "订单履约",
    "发票与凭证": "发票与凭证",
    "其他": "其他",
}

# 工单类型：由规则表判定，回答"我们该怎么办"
TICKET_TYPE_LABELS: dict[str, str] = {
    "refund_only": "仅退款",
    "return_refund": "退货退款",
    "exchange": "换货",
    "repair": "维修",
    "logistics": "物流跟进",
    "urge_shipment": "催发货",
    "order_modify": "订单修改",
    "cancel_order": "取消订单",
    "invoice": "开票",
    "reject": "不予受理",
    "clarify": "需澄清",
    "other": "其他处理",
}


# 人工结案处理结果
RESOLUTION_LABELS: dict[str, str] = {
    "refunded": "已退款",
    "exchanged": "已换货",
    "repaired": "已维修",
    "rejected": "售后已驳回",
    "cancelled": "订单已取消",
    "closed": "售后已关闭",
}

# 流程走完但没有人工选择结果时，按工单类型推断默认结案结果
WORKFLOW_DEFAULT_RESOLUTION: dict[str, str] = {
    "refund_only": "refunded",
    "return_refund": "refunded",
    "exchange": "exchanged",
    "repair": "repaired",
    "reject": "rejected",
    "logistics": "closed",
    "urge_shipment": "closed",
    "order_modify": "closed",
    "cancel_order": "cancelled",
    "invoice": "closed",
    "other": "closed",
}


# 每种工单类型的处理步骤（流程编排）
WORKFLOW_STEPS: dict[str, list[str]] = {
    "refund_only": ["核实退款条件", "确认退款金额", "执行退款"],
    "return_refund": ["通知用户寄回", "登记退回单号", "收货验收", "执行退款"],
    "exchange": ["确认换货规格", "生成换货单", "仓库出库", "发货并通知"],
    "repair": ["引导寄修", "检测与报价", "维修处理", "寄回用户"],
    "logistics": ["联系承运商", "核实包裹状态", "补发或退款"],
    "urge_shipment": ["通知仓库加急", "回复预计发货时间", "跟踪是否发出"],
    "order_modify": ["拦截订单", "修改收货信息或规格", "确认修改结果"],
    "cancel_order": ["核实未付款状态", "取消订单"],
    "invoice": ["收集开票信息", "开具发票", "发送给用户"],
    "reject": ["记录驳回原因"],
    "other": ["人工研判", "给出处理结论"],
}


def workflow_steps(ticket_type: str | None) -> list[str]:
    if not ticket_type:
        return WORKFLOW_STEPS["other"]
    return WORKFLOW_STEPS.get(ticket_type, WORKFLOW_STEPS["other"])


# 每个步骤的执行方式：auto 代码自动 / manual 必须人工 / external 外部系统（模拟）
WORKFLOW_STEP_KINDS: dict[str, list[str]] = {
    "refund_only": ["auto", "manual", "external"],
    "return_refund": ["auto", "manual", "manual", "external"],
    "exchange": ["manual", "auto", "external", "external"],
    "repair": ["auto", "manual", "external", "external"],
    "logistics": ["external", "manual", "auto"],
    "urge_shipment": ["auto", "manual", "auto"],
    "order_modify": ["manual", "manual", "auto"],
    "cancel_order": ["auto", "auto"],
    "invoice": ["manual", "auto", "external"],
    "reject": ["manual"],
    "other": ["manual", "manual"],
}


def workflow_step_kinds(ticket_type: str | None) -> list[str]:
    if not ticket_type:
        return WORKFLOW_STEP_KINDS["other"]
    return WORKFLOW_STEP_KINDS.get(ticket_type, WORKFLOW_STEP_KINDS["other"])
