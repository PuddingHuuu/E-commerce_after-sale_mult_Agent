# -*- coding: utf-8 -*-
"""测试集专用测试订单生成与 fixture_order_no 映射（编辑用例后同步复用）。"""
from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

BASE_TIME = datetime(2026, 12, 18, 12, 0, 0)


def phase_fields(phase: str) -> dict[str, Any]:
    base = BASE_TIME
    fields: dict[str, Any] = {
        "order_status": "pending_shipment",
        "payment_status": "paid",
        "shipping_status": "unshipped",
        "paid_at": None,
        "shipped_at": None,
        "received_at": None,
        "completed_at": None,
        "cancelled_at": None,
        "logistics_company": None,
        "tracking_no": None,
    }
    if phase == "未付款":
        fields.update(
            order_status="pending_payment",
            payment_status="unpaid",
            created_at=base - timedelta(hours=3),
        )
    elif phase == "未发货":
        fields.update(
            paid_at=base - timedelta(days=1, hours=2),
            created_at=base - timedelta(days=1, hours=3),
        )
    elif phase == "在途":
        fields.update(
            order_status="shipped",
            shipping_status="shipped",
            created_at=base - timedelta(days=4),
            paid_at=base - timedelta(days=3, hours=23),
            shipped_at=base - timedelta(days=2),
            logistics_company="顺丰速运",
            tracking_no="SF138000000001",
        )
    elif phase.startswith("签收"):
        match = re.match(r"签收(\d+)天", phase)
        days = int(match.group(1)) if match else 3
        received_at = base - timedelta(days=days)
        shipped_at = received_at - timedelta(days=2)
        created_at = shipped_at - timedelta(days=1)
        fields.update(
            order_status="completed" if days > 15 else "received",
            shipping_status="delivered",
            created_at=created_at,
            paid_at=created_at + timedelta(minutes=5),
            shipped_at=shipped_at,
            received_at=received_at,
            completed_at=(received_at + timedelta(days=2)) if days > 15 else None,
            logistics_company="顺丰速运",
            tracking_no="SF138000000001",
        )
    else:
        fields["created_at"] = base - timedelta(days=1)
    if "created_at" not in fields:
        fields["created_at"] = base - timedelta(days=1)
    candidates = [
        fields["created_at"],
        fields["paid_at"],
        fields["shipped_at"],
        fields["received_at"],
        fields["completed_at"],
    ]
    fields["updated_at"] = max(value for value in candidates if value is not None)
    return fields


def _fmt(value: datetime | None) -> str | None:
    return value.strftime("%Y-%m-%d %H:%M:%S") if value else None


def case_fixture_key(case: dict[str, Any]) -> tuple:
    return (
        case.get("phase", "未发货"),
        tuple(
            sorted(
                (
                    int(item["product_id"]),
                    int(item["quantity"]),
                    int(item.get("selected_quantity", item["quantity"])),
                )
                for item in case.get("items", [])
            )
        ),
    )


def build_order(
    case: dict[str, Any],
    products: dict[int, dict[str, Any]],
    *,
    order_id: int,
    order_no: str,
) -> dict[str, Any]:
    quantities: dict[int, int] = {}
    for spec in case.get("items", []):
        pid = int(spec["product_id"])
        quantities[pid] = quantities.get(pid, 0) + int(spec.get("quantity", 1))
    fields = phase_fields(case.get("phase", "未发货"))
    order_items: list[dict[str, Any]] = []
    goods_amount = 0.0
    for idx, pid in enumerate(sorted(quantities), start=1):
        product = products[pid]
        sku = product["skus"][0]
        quantity = quantities[pid]
        unit_price = float(sku["price"])
        amount = round(unit_price * quantity, 2)
        goods_amount += amount
        order_items.append(
            {
                "id": order_id * 10 + idx,
                "product_id": pid,
                "sku_id": sku["sku_id"],
                "product_name": product["name"],
                "sku_spec": sku.get("spec"),
                "unit_price": f"{unit_price:.2f}",
                "quantity": quantity,
                "item_amount": f"{amount:.2f}",
                "discount_amount": "0.00",
                "pay_amount": f"{amount:.2f}",
                "refund_quantity": 0,
                "refund_amount": "0.00",
                "created_at": _fmt(fields["created_at"]),
            }
        )
    goods_amount = round(goods_amount, 2)
    freight = 0.0 if goods_amount >= 99 else 8.0
    payable = round(goods_amount + freight, 2)
    paid = 0.0 if fields["payment_status"] == "unpaid" else payable
    return {
        "id": order_id,
        "order_no": order_no,
        "user_id": 10001,
        "shop_id": 1,
        "order_status": fields["order_status"],
        "payment_status": fields["payment_status"],
        "shipping_status": fields["shipping_status"],
        "after_sale_status": "none",
        "currency": "CNY",
        "goods_amount": f"{goods_amount:.2f}",
        "discount_amount": "0.00",
        "freight_amount": f"{freight:.2f}",
        "payable_amount": f"{payable:.2f}",
        "paid_amount": f"{paid:.2f}",
        "refund_amount": "0.00",
        "payment_method": None if fields["payment_status"] == "unpaid" else "wechat",
        "order_source": "testset",
        "buyer_note": "testset fixture",
        "cancel_reason": None,
        "receiver_name": "林晓",
        "receiver_phone": "13812345678",
        "receiver_province": "浙江省",
        "receiver_city": "杭州市",
        "receiver_district": "西湖区",
        "receiver_address": "文三路 90 号 2 幢 502 室",
        "logistics_company": fields["logistics_company"],
        "tracking_no": fields["tracking_no"],
        "item_count": sum(item["quantity"] for item in order_items),
        "paid_at": _fmt(fields["paid_at"]),
        "shipped_at": _fmt(fields["shipped_at"]),
        "received_at": _fmt(fields["received_at"]),
        "completed_at": _fmt(fields["completed_at"]),
        "cancelled_at": None,
        "created_at": _fmt(fields["created_at"]),
        "updated_at": _fmt(fields["updated_at"]),
        "version": 0,
        "items": order_items,
    }


def _next_order_number(existing_orders: list[dict[str, Any]]) -> int:
    max_num = 0
    for order in existing_orders:
        order_no = str(order.get("order_no") or "")
        match = re.match(r"TSO(\d+)$", order_no)
        if match:
            max_num = max(max_num, int(match.group(1)))
    return max_num + 1


def ensure_fixture_orders(
    cases: list[dict[str, Any]],
    products: dict[int, dict[str, Any]],
    *,
    old_cases: list[dict[str, Any]] | None = None,
    existing_orders: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """为 cases 生成/复用 fixture_order_no，返回需要保存的订单列表（保留已有订单内容）。"""
    existing_orders = list(existing_orders or [])
    orders_by_no = {str(order["order_no"]): order for order in existing_orders}
    old_key_to_no: dict[tuple, str] = {}
    for case in old_cases or []:
        order_no = case.get("fixture_order_no")
        if order_no:
            old_key_to_no[case_fixture_key(case)] = str(order_no)
    key_to_no: dict[tuple, str] = {}
    next_num = _next_order_number(existing_orders)
    next_id = max((int(order.get("id") or 0) for order in existing_orders), default=900000) + 1
    referenced: set[str] = set()
    for case in cases:
        key = case_fixture_key(case)
        order_no = key_to_no.get(key) or old_key_to_no.get(key)
        if order_no is None or order_no not in orders_by_no:
            order_no = f"TSO{next_num:04d}"
            next_num += 1
            orders_by_no[order_no] = build_order(
                case,
                products,
                order_id=next_id,
                order_no=order_no,
            )
            next_id += 1
        key_to_no[key] = order_no
        case["fixture_order_no"] = order_no
        referenced.add(order_no)
    return [orders_by_no[order_no] for order_no in sorted(referenced)]


__all__ = [
    "BASE_TIME",
    "phase_fields",
    "case_fixture_key",
    "build_order",
    "ensure_fixture_orders",
]
