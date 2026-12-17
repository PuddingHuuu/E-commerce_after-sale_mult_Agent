"""订单操作模块：内部 CRUD 与售后结果回写。

本模块只供后端服务调用，不暴露 HTTP 接口。
"""

from app.order_ops.after_sale import (
    apply_after_sale_result,
    default_resolution_for_ticket_type,
    mark_after_sale_completed,
)
from app.order_ops.alternatives import (
    build_alternative_proposal,
    proposal_reply,
)
from app.order_ops.confirmation import (
    apply_confirmed_order_update,
    extract_order_update_plan,
)
from app.order_ops.query import get_order_snapshot
from app.order_ops.refund_policy import (
    evaluate_unshipped_refund_approval,
    is_paid_unshipped,
    validate_refund_scope,
)
from app.order_ops.selection import (
    is_full_item_selection,
    quantity_refund_amount,
    resolve_scoped_items,
    resolve_target_items,
    scope_pay_amount,
    ticket_effective_items,
    ticket_effective_items_with_quantities,
    ticket_effective_scope,
    ticket_requested_scope,
    ticket_selected_item_ids,
    ticket_selected_item_quantities,
)
from app.order_ops.repository import (
    create_order,
    delete_order,
    get_order,
    get_order_or_404,
    list_orders,
    update_order,
)
from app.order_ops.state import (
    OrderPhase,
    evaluate_state_gate,
    phase_from_snapshot,
    validate_ticket_resolution,
    validate_transition,
)

__all__ = [
    "create_order",
    "delete_order",
    "get_order",
    "get_order_or_404",
    "get_order_snapshot",
    "is_full_item_selection",
    "quantity_refund_amount",
    "resolve_scoped_items",
    "resolve_target_items",
    "scope_pay_amount",
    "ticket_effective_items",
    "ticket_effective_items_with_quantities",
    "ticket_effective_scope",
    "ticket_requested_scope",
    "ticket_selected_item_ids",
    "ticket_selected_item_quantities",
    "list_orders",
    "update_order",
    "apply_after_sale_result",
    "default_resolution_for_ticket_type",
    "mark_after_sale_completed",
    "build_alternative_proposal",
    "proposal_reply",
    "apply_confirmed_order_update",
    "extract_order_update_plan",
    "evaluate_unshipped_refund_approval",
    "is_paid_unshipped",
    "validate_refund_scope",
    "OrderPhase",
    "evaluate_state_gate",
    "phase_from_snapshot",
    "validate_ticket_resolution",
    "validate_transition",
]
