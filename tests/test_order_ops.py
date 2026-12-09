from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Ticket
from app.order_ops import (
    apply_after_sale_result,
    create_order,
    delete_order,
    get_order,
    get_order_snapshot,
    list_orders,
    update_order,
)


def _make_order(db, **overrides):
    params = {
        "user_id": 10001,
        "items": [
            {
                "product_name": "演示商品",
                "sku_spec": "默认规格",
                "unit_price": "120.00",
                "quantity": 1,
            }
        ],
        "receiver_name": "林晓",
        "receiver_phone": "13812345678",
        "receiver_address": "演示收货地址",
    }
    params.update(overrides)
    return create_order(db, **params)


def test_order_crud_and_delete_guard(client):
    db = SessionLocal()
    try:
        order = _make_order(db)
        assert order.order_no.startswith("ORD")
        assert order.goods_amount == Decimal("120.00")
        assert order.payable_amount == Decimal("120.00")
        assert order.paid_amount == Decimal("120.00")
        assert get_order(db, order.id).id == order.id

        orders, total = list_orders(db, user_id=order.user_id, keyword=order.order_no)
        assert total == 1
        assert orders[0].id == order.id

        updated = update_order(db, order.id, receiver_city="上海市")
        assert updated.receiver_city == "上海市"

        with pytest.raises(HTTPException):
            update_order(db, order.id, user_id=99999)
        with pytest.raises(HTTPException):
            update_order(db, order.id, refund_amount=Decimal("999.00"))

        db.add(
            Ticket(
                ticket_no=f"AS-TEST-{uuid4().hex[:8]}",
                customer_id=10001,
                order_id=order.id,
                subject="测试工单",
                description="用于验证删除保护",
                status="resolved",
                priority="normal",
            )
        )
        db.flush()
        with pytest.raises(HTTPException) as conflict:
            delete_order(db, order.id)
        assert conflict.value.status_code == 409

        ticket = db.scalar(select(Ticket).where(Ticket.order_id == order.id))
        db.delete(ticket)
        db.flush()
        delete_order(db, order.id)
        assert get_order(db, order.id) is None
    finally:
        db.rollback()
        db.close()


def test_ai_order_snapshot_excludes_pii(client):
    db = SessionLocal()
    try:
        order = _make_order(db, received_at=datetime.now() - timedelta(days=2))
        snapshot = get_order_snapshot(db, order.id)
        assert snapshot is not None
        assert snapshot["order_no"] == order.order_no
        assert snapshot["items"][0]["product_name"] == "演示商品"
        assert "receiver_phone" not in snapshot
        assert "receiver_address" not in snapshot
        assert "receiver_name" not in snapshot
    finally:
        db.rollback()
        db.close()


def test_apply_after_sale_result_mapping_and_idempotency(client):
    db = SessionLocal()
    try:
        unshipped = _make_order(
            db,
            order_status="pending_shipment",
            shipping_status="unshipped",
        )
        apply_after_sale_result(db, unshipped, resolution="refunded")
        assert unshipped.order_status == "cancelled"
        assert unshipped.payment_status == "refunded"
        assert unshipped.after_sale_status == "completed"
        assert unshipped.refund_amount == Decimal("120.00")
        assert unshipped.cancelled_at is not None
        assert all(item.refund_quantity == item.quantity for item in unshipped.items)

        delivered = _make_order(
            db,
            order_status="completed",
            shipping_status="delivered",
            received_at=datetime.now() - timedelta(days=2),
        )
        apply_after_sale_result(
            db,
            delivered,
            resolution="refunded",
            refund_amount=Decimal("50.00"),
        )
        assert delivered.order_status == "completed"
        assert delivered.payment_status == "paid"
        assert delivered.after_sale_status == "completed"
        assert delivered.refund_amount == Decimal("50.00")
        assert delivered.items[0].refund_amount == Decimal("50.00")

        # 重复调用不累加，也不会把已退金额改小
        apply_after_sale_result(
            db,
            delivered,
            resolution="refunded",
            refund_amount=Decimal("30.00"),
        )
        assert delivered.refund_amount == Decimal("50.00")

        exchanged = _make_order(db, order_status="completed", shipping_status="delivered")
        apply_after_sale_result(db, exchanged, resolution="exchanged")
        assert exchanged.after_sale_status == "completed"
        assert exchanged.refund_amount == Decimal("0.00")

        rejected = _make_order(db, order_status="completed", shipping_status="delivered")
        apply_after_sale_result(db, rejected, resolution="rejected")
        assert rejected.after_sale_status == "rejected"

        with pytest.raises(HTTPException):
            apply_after_sale_result(
                db,
                delivered,
                resolution="refunded",
                refund_amount=Decimal("999.00"),
            )
    finally:
        db.rollback()
        db.close()
