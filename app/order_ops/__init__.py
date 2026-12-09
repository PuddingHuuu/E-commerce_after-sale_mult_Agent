"""订单操作模块：内部 CRUD 与售后结果回写。

本模块只供后端服务调用，不暴露 HTTP 接口。
"""

from app.order_ops.after_sale import (
    apply_after_sale_result,
    default_resolution_for_ticket_type,
    mark_after_sale_completed,
)
from app.order_ops.confirmation import (
    apply_confirmed_order_update,
    extract_order_update_plan,
)
from app.order_ops.query import (
    get_after_sale_history,
    get_order_snapshot,
    get_order_snapshot_by_no,
)
from app.order_ops.repository import (
    create_order,
    delete_order,
    get_order,
    get_order_or_404,
    list_orders,
    update_order,
)

__all__ = [
    "create_order",
    "delete_order",
    "get_order",
    "get_order_or_404",
    "get_after_sale_history",
    "get_order_snapshot",
    "get_order_snapshot_by_no",
    "list_orders",
    "update_order",
    "apply_after_sale_result",
    "default_resolution_for_ticket_type",
    "mark_after_sale_completed",
    "apply_confirmed_order_update",
    "extract_order_update_plan",
]
