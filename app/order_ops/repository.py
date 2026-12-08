# -*- coding: utf-8 -*-
"""订单 CRUD（内部使用，不暴露 HTTP 接口）。

约定：
  - 所有函数只 flush，不 commit，事务边界由调用方控制
  - 订单状态取值与演示数据保持一致：
      order_status     pending_payment / pending_shipment / shipped / received
                       / completed / refunding / cancelled
      payment_status   unpaid / paid / refunding / refunded / closed
      shipping_status  unshipped / shipped / delivered
"""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Order, OrderItem, Ticket

MONEY = Decimal("0.01")

ORDER_STATUSES = {
    "pending_payment",
    "pending_shipment",
    "shipped",
    "received",
    "completed",
    "refunding",
    "cancelled",
}
PAYMENT_STATUSES = {"unpaid", "paid", "refunding", "refunded", "closed"}
SHIPPING_STATUSES = {"unshipped", "shipped", "delivered"}
AFTER_SALE_STATUSES = {"none", "processing", "completed", "rejected"}

_ALLOWED_UPDATE_FIELDS = {
    "order_status",
    "payment_status",
    "shipping_status",
    "after_sale_status",
    "receiver_name",
    "receiver_phone",
    "receiver_province",
    "receiver_city",
    "receiver_district",
    "receiver_address",
    "logistics_company",
    "tracking_no",
    "buyer_note",
    "cancel_reason",
    "refund_amount",
    "paid_amount",
    "freight_amount",
    "discount_amount",
    "completed_at",
    "cancelled_at",
}


def _money(value: Any) -> Decimal:
    return Decimal(str(value or 0)).quantize(MONEY, rounding=ROUND_HALF_UP)


def _check_status(value: str, allowed: set[str], field: str) -> None:
    if value not in allowed:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"{field} 取值不合法：{value}",
        )


def get_order(db: Session, order_id: int) -> Order | None:
    return db.get(Order, order_id)


def get_order_or_404(db: Session, order_id: int) -> Order:
    order = db.get(Order, order_id)
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="订单不存在")
    return order


def _build_item(raw: dict[str, Any]) -> OrderItem:
    product_name = str(raw.get("product_name") or "").strip()
    if not product_name:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="商品名称不能为空")

    quantity = int(raw.get("quantity") or 0)
    if quantity <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="商品数量必须大于 0")

    unit_price = _money(raw.get("unit_price"))
    item_amount = _money(raw.get("item_amount") or unit_price * quantity)
    discount_amount = _money(raw.get("discount_amount"))
    pay_amount = _money(raw.get("pay_amount") or item_amount - discount_amount)

    return OrderItem(
        product_id=raw.get("product_id"),
        sku_id=raw.get("sku_id"),
        product_name=product_name,
        sku_spec=raw.get("sku_spec"),
        unit_price=unit_price,
        quantity=quantity,
        item_amount=item_amount,
        discount_amount=discount_amount,
        pay_amount=pay_amount,
    )


def create_order(
    db: Session,
    *,
    user_id: int,
    items: list[dict[str, Any]],
    receiver_name: str,
    receiver_phone: str,
    receiver_address: str,
    receiver_province: str = "",
    receiver_city: str = "",
    receiver_district: str = "",
    order_status: str = "pending_shipment",
    payment_status: str = "paid",
    shipping_status: str = "unshipped",
    freight_amount: Any = "0.00",
    discount_amount: Any = "0.00",
    shop_id: int = 1,
    payment_method: str | None = None,
    buyer_note: str | None = None,
    logistics_company: str | None = None,
    tracking_no: str | None = None,
    paid_at: datetime | None = None,
    shipped_at: datetime | None = None,
    received_at: datetime | None = None,
    after_sale_status: str = "none",
) -> Order:
    """创建订单。金额由商品明细推导，不信任调用方传入的总价。"""
    if not items:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="订单至少需要一个商品")
    _check_status(order_status, ORDER_STATUSES, "order_status")
    _check_status(payment_status, PAYMENT_STATUSES, "payment_status")
    _check_status(shipping_status, SHIPPING_STATUSES, "shipping_status")
    _check_status(after_sale_status, AFTER_SALE_STATUSES, "after_sale_status")

    order_items = [_build_item(raw) for raw in items]
    goods_amount = _money(sum(item.item_amount for item in order_items))
    item_discount = _money(sum(item.discount_amount for item in order_items))
    total_discount = _money(Decimal(str(discount_amount or 0)) + item_discount)
    freight = _money(freight_amount)
    payable = _money(goods_amount - total_discount + freight)
    if payable < 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="订单应付金额不能为负")

    now = datetime.now()
    paid_amount = payable if payment_status in {"paid", "refunding", "refunded"} else Decimal("0.00")

    order = Order(
        order_no=f"TMP-{uuid4().hex[:12]}",
        user_id=user_id,
        shop_id=shop_id,
        order_status=order_status,
        payment_status=payment_status,
        shipping_status=shipping_status,
        after_sale_status=after_sale_status,
        currency="CNY",
        goods_amount=goods_amount,
        discount_amount=total_discount,
        freight_amount=freight,
        payable_amount=payable,
        paid_amount=paid_amount,
        refund_amount=Decimal("0.00"),
        payment_method=payment_method,
        order_source="app",
        buyer_note=buyer_note,
        receiver_name=receiver_name,
        receiver_phone=receiver_phone,
        receiver_province=receiver_province,
        receiver_city=receiver_city,
        receiver_district=receiver_district,
        receiver_address=receiver_address,
        logistics_company=logistics_company,
        tracking_no=tracking_no,
        item_count=sum(item.quantity for item in order_items),
        paid_at=paid_at or (now if paid_amount > 0 else None),
        shipped_at=shipped_at,
        received_at=received_at,
        created_at=now,
        updated_at=now,
    )
    order.items = order_items
    db.add(order)
    db.flush()
    order.order_no = f"ORD{now:%Y%m%d}{order.id:06d}"
    db.flush()
    return order


def list_orders(
    db: Session,
    *,
    user_id: int | None = None,
    order_status: str | None = None,
    after_sale_status: str | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Order], int]:
    """按条件分页查询订单，返回 (订单列表, 总数)。"""
    base = select(Order)
    if user_id is not None:
        base = base.where(Order.user_id == user_id)
    if order_status:
        base = base.where(Order.order_status == order_status)
    if after_sale_status:
        base = base.where(Order.after_sale_status == after_sale_status)
    if keyword:
        term = f"%{keyword.strip()}%"
        base = base.where(
            or_(
                Order.order_no.ilike(term),
                Order.receiver_name.ilike(term),
                Order.receiver_phone.ilike(term),
                Order.items.any(OrderItem.product_name.ilike(term)),
            )
        )

    total = db.scalar(select(func.count()).select_from(base.subquery())) or 0
    orders = db.scalars(
        base.order_by(Order.created_at.desc())
        .offset((max(page, 1) - 1) * page_size)
        .limit(page_size)
    ).all()
    return list(orders), total


def update_order(db: Session, order_id: int, **fields: Any) -> Order:
    """更新订单白名单字段。未知字段直接拒绝，避免误改主键/归属。"""
    order = get_order_or_404(db, order_id)
    unknown = set(fields) - _ALLOWED_UPDATE_FIELDS
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持更新的字段：{'、'.join(sorted(unknown))}",
        )

    if "order_status" in fields:
        _check_status(str(fields["order_status"]), ORDER_STATUSES, "order_status")
    if "payment_status" in fields:
        _check_status(str(fields["payment_status"]), PAYMENT_STATUSES, "payment_status")
    if "shipping_status" in fields:
        _check_status(str(fields["shipping_status"]), SHIPPING_STATUSES, "shipping_status")
    if "after_sale_status" in fields:
        _check_status(str(fields["after_sale_status"]), AFTER_SALE_STATUSES, "after_sale_status")

    if "refund_amount" in fields:
        refund_amount = _money(fields["refund_amount"])
        paid_amount = _money(fields.get("paid_amount", order.paid_amount))
        if refund_amount < 0 or refund_amount > paid_amount:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="退款金额不能为负且不能超过实付金额",
            )
        fields["refund_amount"] = refund_amount
    for money_field in ("paid_amount", "freight_amount", "discount_amount"):
        if money_field in fields:
            fields[money_field] = _money(fields[money_field])

    for key, value in fields.items():
        setattr(order, key, value)
    order.updated_at = datetime.now()
    db.flush()
    return order


def delete_order(db: Session, order_id: int) -> None:
    """删除订单。存在售后工单的订单禁止删除，避免破坏工单关联。"""
    order = get_order_or_404(db, order_id)
    ticket_count = db.scalar(
        select(func.count()).select_from(Ticket).where(Ticket.order_id == order_id)
    ) or 0
    if ticket_count:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="订单存在售后工单，不能删除",
        )
    db.delete(order)
    db.flush()


__all__ = [
    "create_order",
    "get_order",
    "get_order_or_404",
    "list_orders",
    "update_order",
    "delete_order",
]
