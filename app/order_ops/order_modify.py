# -*- coding: utf-8 -*-
"""未发货订单的规格/收货信息修改。

商家确认流程和规则层共用这里的校验与写回逻辑，避免两套规格匹配规则。
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.money import money
from app.models import Order, OrderItem, ProductSKU
from app.order_ops.spec_matching import normalize_spec


def order_is_modifiable(order: Order) -> bool:
    return (
        order.order_status == "pending_shipment"
        and order.payment_status == "paid"
        and order.shipping_status == "unshipped"
    )


def current_receiver_text(order: Order) -> str:
    address = "".join(
        part
        for part in (
            order.receiver_province,
            order.receiver_city,
            order.receiver_district,
            order.receiver_address,
        )
        if part
    )
    return f"{order.receiver_name} {order.receiver_phone} {address}".strip()


def list_active_skus(db: Session, item: OrderItem) -> list[ProductSKU]:
    if item.product_id is None:
        return []
    return list(
        db.scalars(
            select(ProductSKU)
            .where(ProductSKU.product_id == item.product_id, ProductSKU.status == "active")
            .order_by(ProductSKU.id)
        ).all()
    )


def _match_product_sku(db: Session, item: OrderItem, spec: str) -> ProductSKU | None:
    target = normalize_spec(spec)
    if not target:
        return None
    for sku in list_active_skus(db, item):
        if normalize_spec(sku.spec) == target:
            return sku
    return None


def apply_spec_change(
    db: Session,
    item: OrderItem,
    spec: str,
    *,
    now: datetime,
) -> tuple[str | None, str]:
    """把订单商品改成目标规格，返回 (旧规格, 新规格)。"""
    value = (spec or "").strip()
    if not value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写可换的商品规格")

    old_spec = item.sku_spec
    matched_sku = _match_product_sku(db, item, value)
    if matched_sku is not None:
        if normalize_spec(matched_sku.spec) == normalize_spec(item.sku_spec):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="目标规格与当前规格相同，请选择其他规格",
            )
        if money(matched_sku.price) != money(item.unit_price):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="仅支持同价规格互换，如有差价请联系平台客服",
            )
        item.sku_id = matched_sku.sku_id
        item.sku_spec = (matched_sku.spec or value)[:200]
    elif item.product_id is None:
        # 历史订单没有商品主数据时无法校验，保留自由文本兼容
        item.sku_spec = value[:200]
    else:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="该规格不在商品可选规格中，请选择目录中的规格",
        )
    return old_spec, item.sku_spec or value


def apply_address_change(order: Order, address: str, *, now: datetime) -> tuple[str, str]:
    """更新订单收货地址，返回 (旧收货信息, 新地址)。"""
    value = (address or "").strip()
    if not value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请填写新的收货地址")
    old_address = current_receiver_text(order)
    order.receiver_address = value[:255]
    order.updated_at = now
    return old_address, value


__all__ = [
    "apply_address_change",
    "apply_spec_change",
    "current_receiver_text",
    "list_active_skus",
    "order_is_modifiable",
]
