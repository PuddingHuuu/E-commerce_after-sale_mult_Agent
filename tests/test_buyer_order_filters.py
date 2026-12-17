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


def _create_orders(marker: str, statuses: list[str]) -> list[int]:
    customer_id = _customer_id()
    db = SessionLocal()
    try:
        order_ids: list[int] = []
        for index, order_status in enumerate(statuses):
            order = create_order(
                db,
                user_id=customer_id,
                items=[
                    {
                        "product_name": f"{marker}-商品{index}",
                        "sku_spec": "默认规格",
                        "unit_price": "10.00",
                        "quantity": 1,
                    }
                ],
                receiver_name="林晓",
                receiver_phone="13812345678",
                receiver_address="演示收货地址",
                order_status=order_status,
                payment_status="paid" if order_status != "pending_payment" else "unpaid",
                shipping_status="shipped" if order_status == "shipped" else "unshipped",
            )
            order_ids.append(order.id)
        db.commit()
        return order_ids
    finally:
        db.close()


def _list(client, auth_headers, **params):
    response = client.get(
        "/api/v1/buyer/orders",
        headers=auth_headers["consumer"],
        params=params,
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_multi_tab_filter_and_single_tab_fallback(client, auth_headers):
    marker = f"OF{uuid4().hex[:8]}"
    order_ids = _create_orders(marker, ["pending_shipment", "shipped", "cancelled"])

    payload = _list(
        client,
        auth_headers,
        tabs="pending_shipment,shipped",
        keyword=marker,
    )
    assert payload["total"] == 2
    assert {item["id"] for item in payload["items"]} == set(order_ids[:2])

    cancelled_payload = _list(client, auth_headers, tabs="cancelled", keyword=marker)
    assert cancelled_payload["total"] == 1
    assert cancelled_payload["items"][0]["id"] == order_ids[2]

    # 兼容旧参数：tabs 为空时仍按单个 tab 过滤
    legacy_payload = _list(client, auth_headers, tab="shipped", keyword=marker)
    assert legacy_payload["total"] == 1
    assert legacy_payload["items"][0]["id"] == order_ids[1]


def test_after_sale_filter_excludes_cancelled_orders_with_tickets(client, auth_headers):
    marker = f"OF{uuid4().hex[:8]}"
    order_ids = _create_orders(marker, ["cancelled", "refunding"])

    db = SessionLocal()
    try:
        db.add(
            Ticket(
                ticket_no=f"T{uuid4().hex[:12]}",
                customer_id=_customer_id(),
                order_id=order_ids[0],
                subject=f"{marker} 已取消订单残留工单",
                description="验证已取消订单不会被退款/售后筛选带出",
                status="resolved",
                priority="normal",
            )
        )
        db.commit()
    finally:
        db.close()

    payload = _list(client, auth_headers, tabs="after_sale", keyword=marker)
    assert [item["id"] for item in payload["items"]] == [order_ids[1]]
    assert payload["total"] == 1
    assert payload["counts"]["after_sale"] >= 1

    default_tabs = "pending_payment,pending_shipment,shipped,received,completed,after_sale"
    default_payload = _list(client, auth_headers, tabs=default_tabs, keyword=marker)
    assert [item["id"] for item in default_payload["items"]] == [order_ids[1]]
