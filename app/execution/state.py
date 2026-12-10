from enum import StrEnum


class ExecutionType(StrEnum):
    RETURN_REFUND = "return_refund"
    EXCHANGE = "exchange"
    REPAIR = "repair"
    REFUND_ONLY = "refund_only"
    CANCEL_ORDER = "cancel_order"
    ORDER_MODIFY = "order_modify"
    IN_TRANSIT_REFUND = "in_transit_refund"


class ExecutionStatus(StrEnum):
    AWAITING_RETURN = "awaiting_return"
    AWAITING_INTERCEPT = "awaiting_intercept"
    INTERCEPT_FAILED = "intercept_failed"
    RETURN_IN_TRANSIT = "return_in_transit"
    PENDING_RECEIPT = "pending_receipt"
    REFUNDING = "refunding"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


# 用户确认后需要先寄回商品再完成的执行类型
RETURN_REQUIRED_TYPES = {
    ExecutionType.RETURN_REFUND.value,
    ExecutionType.EXCHANGE.value,
    ExecutionType.REPAIR.value,
}

# 用户尚未寄回前可以取消执行
CANCELLABLE_EXECUTION_STATUSES = {
    ExecutionStatus.AWAITING_RETURN.value,
}

# 平台/商家可以确认收货的状态
RECEIVABLE_EXECUTION_STATUSES = {
    ExecutionStatus.RETURN_IN_TRANSIT.value,
    ExecutionStatus.PENDING_RECEIPT.value,
    ExecutionStatus.INTERCEPT_FAILED.value,
}

def execution_type_for_ticket(ticket_type: str | None) -> str | None:
    if ticket_type in RETURN_REQUIRED_TYPES:
        return ticket_type
    if ticket_type in {ExecutionType.REFUND_ONLY.value, ExecutionType.CANCEL_ORDER.value}:
        return ticket_type
    return None


__all__ = [
    "ExecutionType",
    "ExecutionStatus",
    "RETURN_REQUIRED_TYPES",
    "CANCELLABLE_EXECUTION_STATUSES",
    "RECEIVABLE_EXECUTION_STATUSES",
    "execution_type_for_ticket",
]
