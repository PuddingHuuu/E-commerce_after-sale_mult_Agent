from decimal import Decimal

from app.core.constants import workflow_steps


def _create_ticket(client, auth_headers, order_id: int, description: str, expected: str) -> int:
    created = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": description,
            "expected_resolution": expected,
        },
    )
    assert created.status_code == 202, created.text
    return created.json()["id"]


def test_resolve_refund_updates_order(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望退货处理。",
        "退货",
    )

    order_before = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    paid_amount = Decimal(order_before.json()["paid_amount"])

    resolved = client.post(
        f"/api/v1/platform/tickets/{ticket_id}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded", "note": "核实后全额退款"},
    )
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["status"] == "resolved"
    assert resolved.json()["resolution"] == "refunded"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert Decimal(payload["refund_amount"]) == paid_amount
    assert payload["payment_status"] == "refunded"
    assert payload["after_sale_status"] == "completed"
    assert payload["order_status"] == "completed"
    assert all(item["refund_quantity"] == item["quantity"] for item in payload["items"])


def test_partial_refund_keeps_payment_status(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望退货处理。",
        "退货",
    )
    resolved = client.post(
        f"/api/v1/platform/tickets/{ticket_id}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded", "refund_amount": "50.00"},
    )
    assert resolved.status_code == 200, resolved.text

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert Decimal(payload["refund_amount"]) == Decimal("50.00")
    assert payload["payment_status"] == "paid"
    assert payload["after_sale_status"] == "completed"


def test_workflow_completion_updates_order(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望换货处理。",
        "换货",
    )

    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    assert ticket.status_code == 200
    steps = workflow_steps(ticket.json()["ticket_type"])
    assert ticket.json()["ticket_type"] == "exchange"
    assert len(steps) == 4

    for _ in range(len(steps)):
        advanced = client.post(
            f"/api/v1/platform/tickets/{ticket_id}/advance",
            headers=auth_headers["platform"],
            json={"note": "流程推进"},
        )
        assert advanced.status_code == 200, advanced.text

    final = advanced.json()
    assert final["status"] == "resolved"
    assert final["resolution"] == "exchanged"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert payload["after_sale_status"] == "completed"
    assert Decimal(payload["refund_amount"]) == Decimal("0.00")


def test_ai_reject_updates_order(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "我不小心把商品摔坏了，想换货处理。",
        "换货",
    )

    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    assert ticket.status_code == 200
    assert ticket.json()["status"] == "resolved"
    assert ticket.json()["ticket_type"] == "reject"
    assert ticket.json()["resolution"] == "rejected"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["after_sale_status"] == "rejected"
