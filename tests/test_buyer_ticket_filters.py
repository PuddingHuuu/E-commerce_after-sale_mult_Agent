from datetime import datetime, timedelta
from uuid import uuid4

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Ticket, User
from app.order_ops import create_order


def _customer_id() -> int:
    db = SessionLocal()
    try:
        return db.scalar(select(User.id).where(User.login_name == "13812345678"))
    finally:
        db.close()


def _create_orders(count: int) -> list[tuple[int, str]]:
    customer_id = _customer_id()
    db = SessionLocal()
    try:
        orders: list[tuple[int, str]] = []
        for index in range(count):
            order = create_order(
                db,
                user_id=customer_id,
                items=[
                    {
                        "product_name": f"筛选测试商品{index}",
                        "sku_spec": "默认规格",
                        "unit_price": "10.00",
                        "quantity": 1,
                    }
                ],
                receiver_name="林晓",
                receiver_phone="13812345678",
                receiver_address="演示收货地址",
                order_status="completed",
                payment_status="paid",
                shipping_status="delivered",
                received_at=datetime.now() - timedelta(days=2),
            )
            orders.append((order.id, order.order_no))
        db.commit()
        return orders
    finally:
        db.close()


def _create_ticket(
    order_id: int,
    *,
    status: str,
    subject: str,
    description: str,
) -> Ticket:
    db = SessionLocal()
    try:
        ticket = Ticket(
            ticket_no=f"T{uuid4().hex[:12]}",
            customer_id=_customer_id(),
            order_id=order_id,
            subject=subject,
            description=description,
            status=status,
            priority="normal",
        )
        db.add(ticket)
        db.commit()
        db.refresh(ticket)
        return ticket
    finally:
        db.close()


def _list(client, auth_headers, **params):
    response = client.get(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        params=params,
    )
    assert response.status_code == 200, response.text
    return response.json()


def _build_marker_tickets() -> tuple[str, list[Ticket], list[tuple[int, str]]]:
    marker = f"MK{uuid4().hex[:8]}"
    orders = _create_orders(3)
    tickets = [
        _create_ticket(
            orders[0][0],
            status="ai_processing",
            subject=f"{marker} 物流更新异常",
            description=f"{marker} 包裹一周没有物流更新",
        ),
        _create_ticket(
            orders[1][0],
            status="resolved",
            subject=f"{marker} 质量问题退款",
            description=f"{marker} 商品破损已经退款",
        ),
        _create_ticket(
            orders[2][0],
            status="cancelled",
            subject=f"{marker} 订单信息填错",
            description=f"{marker} 买家取消了售后申请",
        ),
    ]
    return marker, tickets, orders


def test_filter_by_group_and_counts(client, auth_headers):
    marker, tickets, _ = _build_marker_tickets()

    payload = _list(client, auth_headers, keyword=marker, group="done")
    assert [item["id"] for item in payload["items"]] == [tickets[1].id]
    assert payload["total"] == 1
    assert payload["counts"]["all"] == 3
    assert payload["counts"]["done"] == 1
    assert payload["counts"]["ai_processing"] == 1
    assert payload["counts"]["cancelled"] == 1
    assert payload["counts"]["human"] == 0

    human_payload = _list(client, auth_headers, keyword=marker, group="human")
    assert human_payload["items"] == []
    assert human_payload["total"] == 0


def test_search_by_ticket_no(client, auth_headers):
    marker, tickets, _ = _build_marker_tickets()
    target = tickets[0]

    payload = _list(client, auth_headers, keyword=target.ticket_no)
    assert [item["id"] for item in payload["items"]] == [target.id]


def test_search_by_order_no(client, auth_headers):
    marker, tickets, orders = _build_marker_tickets()
    target = tickets[1]
    order_no = orders[1][1]

    payload = _list(client, auth_headers, keyword=order_no)
    assert [item["id"] for item in payload["items"]] == [target.id]


def test_search_by_text(client, auth_headers):
    marker, tickets, _ = _build_marker_tickets()

    payload = _list(client, auth_headers, keyword=f"{marker} 物流")
    assert [item["id"] for item in payload["items"]] == [tickets[0].id]


def test_invalid_group_returns_400(client, auth_headers):
    response = client.get(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        params={"group": "unknown"},
    )
    assert response.status_code == 400, response.text
