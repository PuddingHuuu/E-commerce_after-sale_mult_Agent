# -*- coding: utf-8 -*-
"""工单静态上下文：建单时固化订单项与商品主数据，AI 运行时再实时合并订单状态。

只存低变化字段（商品项购买信息、勾选范围、商品主数据摘要）；
订单状态、退款数量/金额、物流与时间等易变字段始终实时查询。
"""
from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace
from typing import Any, Iterable

from sqlalchemy.orm import Session

from app.core.money import money_text
from app.models import Order
from app.order_ops.selection import scope_pay_amount
from app.product_ops import get_products_for_order_items

TICKET_CONTEXT_VERSION = 1


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _selection_map(
    order: Order,
    selections: Iterable[tuple[int, int]] | None,
) -> dict[int, int]:
    raw = {
        int(item_id): int(quantity)
        for item_id, quantity in (selections or [])
        if int(quantity or 0) > 0
    }
    if raw:
        return raw
    # 旧客户端/未勾选时按整单范围处理，与 get_order_snapshot 语义保持一致。
    return {int(item.id): int(item.quantity or 0) for item in (order.items or [])}


def _selected_quantity(item: Any, selection_map: dict[int, int]) -> int:
    total = int(item.quantity or 0)
    if total <= 0 or int(item.id) not in selection_map:
        return 0
    qty = int(selection_map.get(int(item.id), total) or 0)
    return max(1, min(qty, total))


def _compact_product(product: Any) -> dict[str, Any]:
    """只保留分类/规则/规格匹配需要的商品字段，不存品牌、描述、属性、SKU 价格。"""
    return {
        "product_id": product.product_id,
        "name": product.name,
        "category": product.category,
        "warranty_months": product.warranty_months,
        "is_special_category": bool(product.is_special_category),
        "matched_sku_id": product.matched_sku_id,
        "skus": [
            {"sku_id": sku.sku_id, "spec": sku.spec, "status": sku.status}
            for sku in product.skus
        ],
    }


def build_ticket_context(
    db: Session,
    order: Order,
    selections: Iterable[tuple[int, int]] | None = None,
) -> dict[str, Any]:
    """建单时构造静态上下文；不包含订单状态/退款/物流等易变字段。"""
    selection_map = _selection_map(order, selections)
    items: list[dict[str, Any]] = []
    selected_items: list[Any] = []
    for item in order.items or []:
        selected = int(item.id) in selection_map
        items.append(
            {
                "id": int(item.id),
                "product_id": item.product_id,
                "sku_id": item.sku_id,
                "product_name": item.product_name,
                "sku_spec": item.sku_spec,
                "quantity": int(item.quantity or 0),
                "unit_price": money_text(item.unit_price),
                "pay_amount": money_text(item.pay_amount),
                "selected": selected,
                "selected_quantity": _selected_quantity(item, selection_map),
            }
        )
        if selected:
            selected_items.append(item)
    proxies = [
        SimpleNamespace(product_id=item.product_id, sku_id=item.sku_id)
        for item in selected_items
    ]
    products = [
        _compact_product(product)
        for product in get_products_for_order_items(db, proxies)
    ]
    return {
        "schema_version": TICKET_CONTEXT_VERSION,
        "captured_at": datetime.now().isoformat(timespec="seconds"),
        "items": items,
        "products": products,
    }


def is_valid_ticket_context(context: Any) -> bool:
    if not isinstance(context, dict):
        return False
    if context.get("schema_version") != TICKET_CONTEXT_VERSION:
        return False
    items = context.get("items")
    if not isinstance(items, list):
        return False
    if not all(isinstance(entry, dict) and entry.get("id") is not None for entry in items):
        return False
    if not isinstance(context.get("products"), list):
        return False
    return True


def hydrate_ticket_context(
    context: Any,
    order: Order | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]] | None:
    """把工单静态上下文与实时订单合并成现有 order_facts / products 结构。

    订单状态、金额、时间、物流、商品项已退数量/金额全部以实时订单为准；
    商品名称、购买信息、勾选范围与商品主数据来自静态上下文。
    """
    if order is None or not is_valid_ticket_context(context):
        return None
    live_items = {int(item.id): item for item in (order.items or [])}
    static_items = [
        entry for entry in (context.get("items") or []) if isinstance(entry, dict)
    ]
    static_ids = {int(entry["id"]) for entry in static_items}
    if len(static_ids) != len(static_items) or static_ids != set(live_items):
        return None

    all_items: list[dict[str, Any]] = []
    selected_items: list[dict[str, Any]] = []
    selected_quantities: dict[int, int] = {}
    for entry in static_items:
        item_id = int(entry["id"])
        live = live_items[item_id]
        merged = {
            "id": item_id,
            "product_id": entry.get("product_id"),
            "sku_id": entry.get("sku_id"),
            "product_name": entry.get("product_name"),
            "sku_spec": entry.get("sku_spec"),
            "quantity": int(entry.get("quantity") or 0),
            "unit_price": str(entry.get("unit_price") or "0.00"),
            "pay_amount": str(entry.get("pay_amount") or "0.00"),
            "refund_quantity": int(live.refund_quantity or 0),
            "refund_amount": money_text(live.refund_amount),
            "selected": bool(entry.get("selected")),
            "selected_quantity": int(entry.get("selected_quantity") or 0),
        }
        all_items.append(merged)
        if merged["selected"]:
            selected_items.append(dict(merged))
            if merged["selected_quantity"] > 0:
                selected_quantities[item_id] = merged["selected_quantity"]

    live_selected_items = [
        live_items[item_id] for item_id in selected_quantities if item_id in live_items
    ]
    snapshot = {
        "order_id": order.id,
        "order_no": order.order_no,
        "order_status": order.order_status,
        "payment_status": order.payment_status,
        "shipping_status": order.shipping_status,
        "after_sale_status": order.after_sale_status,
        "currency": order.currency,
        "goods_amount": money_text(order.goods_amount),
        "discount_amount": money_text(order.discount_amount),
        "freight_amount": money_text(order.freight_amount),
        "payable_amount": money_text(order.payable_amount),
        "paid_amount": money_text(order.paid_amount),
        "refund_amount": money_text(order.refund_amount),
        "payment_method": order.payment_method,
        "logistics_company": order.logistics_company,
        "tracking_no": order.tracking_no,
        "item_count": order.item_count,
        "created_at": _iso(order.created_at),
        "updated_at": _iso(order.updated_at),
        "paid_at": _iso(order.paid_at),
        "shipped_at": _iso(order.shipped_at),
        "received_at": _iso(order.received_at),
        "completed_at": _iso(order.completed_at),
        "cancelled_at": _iso(order.cancelled_at),
        "items": selected_items,
        "all_items": all_items,
        "selected_item_ids": [entry["id"] for entry in selected_items],
        "selected_item_quantities": {
            str(item_id): qty for item_id, qty in selected_quantities.items()
        },
        "scope_pay_amount": money_text(
            scope_pay_amount(live_selected_items, selected_quantities)
        ),
        "after_sale_tickets": [],
    }
    products = [
        dict(entry)
        for entry in (context.get("products") or [])
        if isinstance(entry, dict)
    ]
    return snapshot, products


__all__ = [
    "TICKET_CONTEXT_VERSION",
    "build_ticket_context",
    "hydrate_ticket_context",
    "is_valid_ticket_context",
]
