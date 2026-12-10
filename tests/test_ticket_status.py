from sqlalchemy import select

from app.core.constants import TicketStatus
from app.db.session import SessionLocal
from app.models import Ticket, User
from app.order_ops import create_order
from app.order_ops.ticket_status import refresh_order_after_sale_status


def _customer_id(db) -> int:
    customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
    assert customer_id is not None
    return customer_id


def _make_order_with_tickets(db, tickets: list[tuple[str, str | None]]):
    customer_id = _customer_id(db)
    order = create_order(
        db,
        user_id=customer_id,
        items=[
            {
                "product_name": "售后状态测试商品",
                "unit_price": "10.00",
                "quantity": 1,
            }
        ],
        receiver_name="林晓",
        receiver_phone="13812345678",
        receiver_address="演示收货地址",
        order_status="pending_shipment",
        payment_status="paid",
        shipping_status="unshipped",
    )
    db.flush()
    rows = []
    for index, (status, resolution) in enumerate(tickets):
        row = Ticket(
            ticket_no=f"TST{order.id}{index}",
            customer_id=customer_id,
            order_id=order.id,
            subject="状态测试",
            description="状态回算测试工单",
            status=status,
            resolution=resolution,
            priority="normal",
        )
        db.add(row)
        rows.append(row)
    db.flush()
    return order, rows


def test_refresh_order_after_sale_status_precedence(client):
    cases = [
        ([], "none"),
        ([(TicketStatus.WAITING_MERCHANT.value, None)], "processing"),
        ([(TicketStatus.RESOLVED.value, "rejected")], "rejected"),
        ([(TicketStatus.RESOLVED.value, "closed")], "completed"),
        (
            [
                (TicketStatus.RESOLVED.value, "closed"),
                (TicketStatus.RESOLVED.value, "rejected"),
            ],
            "rejected",
        ),
        (
            [
                (TicketStatus.RESOLVED.value, "rejected"),
                (TicketStatus.WAITING_HUMAN.value, None),
            ],
            "processing",
        ),
    ]

    db = SessionLocal()
    try:
        for tickets, expected in cases:
            order, rows = _make_order_with_tickets(db, tickets)
            refresh_order_after_sale_status(db, order)
            assert order.after_sale_status == expected
            for row in rows:
                db.delete(row)
            db.flush()
            db.delete(order)
            db.commit()
    finally:
        db.close()
