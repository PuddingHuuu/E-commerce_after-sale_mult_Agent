from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Order, User
from app.order_ops import apply_after_sale_result, create_order

DESCRIPTION = "商品有质量问题，屏幕碎裂无法使用，希望退货处理。"
EXPECTED = "退货"


def _create_multi_order(
    price_a: str = "40.00",
    price_b: str = "60.00",
    *,
    freight: str = "0.00",
) -> tuple[int, list[dict]]:
    db = SessionLocal()
    try:
        customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
        order = create_order(
            db,
            user_id=customer_id,
            items=[
                {
                    "product_name": "测试商品甲",
                    "sku_spec": "默认规格",
                    "unit_price": price_a,
                    "quantity": 1,
                },
                {
                    "product_name": "测试商品乙",
                    "sku_spec": "默认规格",
                    "unit_price": price_b,
                    "quantity": 1,
                },
            ],
            receiver_name="林晓",
            receiver_phone="13812345678",
            receiver_address="演示收货地址",
            order_status="completed",
            payment_status="paid",
            shipping_status="delivered",
            freight_amount=freight,
            received_at=datetime.now() - timedelta(days=2),
        )
        db.commit()
        items = [
            {
                "id": item.id,
                "product_name": item.product_name,
                "pay_amount": str(item.pay_amount),
            }
            for item in order.items
        ]
        items.sort(key=lambda item: item["id"])
        return order.id, items
    finally:
        db.close()


def _post_ticket(client, auth_headers, order_id: int, item_ids: list[int] | None):
    payload: dict = {
        "order_id": order_id,
        "description": DESCRIPTION,
        "expected_resolution": EXPECTED,
    }
    if item_ids is not None:
        payload["order_item_ids"] = item_ids
    return client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json=payload,
    )


def _order_payload(client, auth_headers, order_id: int) -> dict:
    response = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_create_ticket_persists_selected_items(client, auth_headers):
    order_id, items = _create_multi_order()
    selected_id = items[0]["id"]

    created = _post_ticket(client, auth_headers, order_id, [selected_id])
    assert created.status_code == 202, created.text

    ticket = client.get(
        f"/api/v1/buyer/tickets/{created.json()['id']}",
        headers=auth_headers["consumer"],
    )
    assert ticket.status_code == 200, ticket.text
    payload = ticket.json()
    assert [item["id"] for item in payload["selected_order_items"]] == [selected_id]
    assert payload["order"]["item_count"] == 2
    assert "等2件商品" in payload["order"]["product_name"]


def test_create_ticket_rejects_items_from_another_order(client, auth_headers):
    order_id, _ = _create_multi_order()
    _, other_items = _create_multi_order()
    foreign_item_id = other_items[0]["id"]

    created = _post_ticket(client, auth_headers, order_id, [foreign_item_id])
    assert created.status_code == 400, created.text


def test_create_ticket_without_items_stays_whole_order(client, auth_headers):
    order_id, _ = _create_multi_order()

    created = _post_ticket(client, auth_headers, order_id, None)
    assert created.status_code == 202, created.text

    ticket = client.get(
        f"/api/v1/buyer/tickets/{created.json()['id']}",
        headers=auth_headers["consumer"],
    )
    assert ticket.status_code == 200
    assert ticket.json()["selected_order_items"] == []


def test_ai_facts_only_cover_selected_items(client, auth_headers):
    order_id, items = _create_multi_order()
    selected = items[0]

    created = _post_ticket(client, auth_headers, order_id, [selected["id"]])
    assert created.status_code == 202, created.text

    ticket = client.get(
        f"/api/v1/buyer/tickets/{created.json()['id']}",
        headers=auth_headers["consumer"],
    )
    facts = (ticket.json().get("ai_result_json") or {}).get("facts") or {}
    product_names = facts.get("product_names") or []
    assert selected["product_name"] in product_names
    assert items[1]["product_name"] not in product_names


def test_platform_partial_refund_only_touches_selected_item(client, auth_headers):
    order_id, items = _create_multi_order()
    selected = items[0]

    created = _post_ticket(client, auth_headers, order_id, [selected["id"]])
    assert created.status_code == 202, created.text

    resolved = client.post(
        f"/api/v1/platform/tickets/{created.json()['id']}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded", "note": "仅退款所选商品"},
    )
    assert resolved.status_code == 200, resolved.text

    payload = _order_payload(client, auth_headers, order_id)
    by_id = {item["id"]: item for item in payload["items"]}
    selected_item = by_id[selected["id"]]
    other_item = by_id[items[1]["id"]]
    assert Decimal(selected_item["refund_amount"]) == Decimal(selected["pay_amount"])
    assert selected_item["refund_quantity"] == selected_item["quantity"]
    assert Decimal(other_item["refund_amount"]) == Decimal("0.00")
    assert other_item["refund_quantity"] == 0
    assert Decimal(payload["refund_amount"]) == Decimal(selected["pay_amount"])
    assert payload["payment_status"] == "paid"
    assert payload["after_sale_status"] == "completed"


def test_partial_refund_cannot_exceed_selected_amount(client, auth_headers):
    order_id, items = _create_multi_order()
    selected = items[0]

    created = _post_ticket(client, auth_headers, order_id, [selected["id"]])
    assert created.status_code == 202, created.text

    resolved = client.post(
        f"/api/v1/platform/tickets/{created.json()['id']}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded", "refund_amount": "80.00"},
    )
    assert resolved.status_code == 400, resolved.text


def test_full_selection_keeps_whole_order_refund(client, auth_headers):
    order_id, items = _create_multi_order(freight="10.00")
    all_ids = [item["id"] for item in items]

    created = _post_ticket(client, auth_headers, order_id, all_ids)
    assert created.status_code == 202, created.text

    resolved = client.post(
        f"/api/v1/platform/tickets/{created.json()['id']}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded"},
    )
    assert resolved.status_code == 200, resolved.text

    payload = _order_payload(client, auth_headers, order_id)
    assert Decimal(payload["refund_amount"]) == Decimal(payload["paid_amount"])
    assert payload["payment_status"] == "refunded"
    assert all(item["refund_quantity"] == item["quantity"] for item in payload["items"])


def test_two_partial_tickets_accumulate_order_refund():
    order_id, items = _create_multi_order()

    db = SessionLocal()
    try:
        order = db.get(Order, order_id)
        first = apply_after_sale_result(
            db, order, resolution="refunded", order_item_ids=[items[0]["id"]]
        )
        assert Decimal(first.refund_amount) == Decimal(items[0]["pay_amount"])
        second = apply_after_sale_result(
            db, order, resolution="refunded", order_item_ids=[items[1]["id"]]
        )
        assert Decimal(second.refund_amount) == Decimal(
            items[0]["pay_amount"]
        ) + Decimal(items[1]["pay_amount"])
        assert second.payment_status == "refunded"
        db.commit()
    finally:
        db.close()
