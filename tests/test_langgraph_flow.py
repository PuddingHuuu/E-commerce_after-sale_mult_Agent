from datetime import datetime, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import User
from app.order_ops import create_order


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


def _create_order(
    price: str,
    *,
    product_id: int | None = None,
    sku_id: str | None = None,
    product_name: str = "演示商品",
    days_ago: int = 2,
    unshipped: bool = False,
) -> int:
    db = SessionLocal()
    try:
        customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
        order = create_order(
            db,
            user_id=customer_id,
            items=[
                {
                    "product_id": product_id,
                    "sku_id": sku_id,
                    "product_name": product_name,
                    "unit_price": price,
                    "quantity": 1,
                }
            ],
            receiver_name="林晓",
            receiver_phone="13812345678",
            receiver_address="演示收货地址",
            order_status="pending_shipment" if unshipped else "completed",
            payment_status="paid",
            shipping_status="unshipped" if unshipped else "delivered",
            received_at=None if unshipped else datetime.now() - timedelta(days=days_ago),
        )
        db.commit()
        return order.id
    finally:
        db.close()


def test_langgraph_classification_and_knowledge_result(client, auth_headers, recent_order_id):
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
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["problem_type"] == "质量问题"
    assert payload["ticket_type"] == "exchange"
    assert [run["agent_name"] for run in payload["agent_runs"]] == [
        "classifier",
        "order_query",
        "product_query",
        "policy",
        "knowledge",
        "reply",
        "verify",
    ]

    result = payload["ai_result_json"]
    assert result["orchestrator"] == "langgraph"
    assert result["classification"]["ticket_type"] == "exchange"
    assert result["decision"]["policy_ref"]
    assert result["knowledge"]["citations"]["script_id"] == "SCR-QLTY-EXCHANGE-001"
    assert result["ticket_result"]["resolution"] == "exchanged"
    assert result["ticket_result"]["order_update_plan"]["resolution"] == "exchanged"
    assert result["verify"]["passed"] is True


def test_langgraph_reject_for_special_category(client, auth_headers):
    order_id = _create_order(
        "89.00",
        product_id=5003,
        sku_id="FOOD-MILK-001",
        product_name="全脂纯牛奶",
        days_ago=10,
    )
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，退货处理。",
        "退货",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    assert payload["status"] == "resolved"
    assert payload["ticket_type"] == "reject"
    assert payload["resolution"] == "rejected"
    result = payload["ai_result_json"]
    assert result["knowledge"]["script_id"] == "SCR-RET-REJECT-SPECIAL-001"
    assert result["knowledge"]["compensation_rule_id"] is None

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["after_sale_status"] == "rejected"


def test_clarify_flow_reruns_graph(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "这个订单有点问题，帮我看看怎么处理比较好。",
        "帮我看看",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    assert ticket.json()["status"] == "awaiting_clarification"
    assert ticket.json()["ticket_type"] == "clarify"

    clarified = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/clarify",
        headers=auth_headers["consumer"],
        json={"message": "商品屏幕碎了，开不了机，完全不能用，希望换货处理。"},
    )
    assert clarified.status_code == 202, clarified.text

    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["problem_type"] == "质量问题"
    assert payload["ticket_type"] == "exchange"
    assert len(payload["ai_result_json"]["clarifications"]) == 1


def test_unshipped_return_is_refund_only(client, auth_headers):
    order_id = _create_order("68.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，退货处理。",
        "退货",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["ticket_type"] == "refund_only"
    assert "退款" in payload["ai_reply"]
    assert "转接人工客服" not in payload["ai_reply"]


def test_clarify_round_limit_hands_off(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "这个订单有点问题，帮我看看怎么处理比较好。",
        "帮我看看",
    )
    for message in ("还是有问题", "就是有问题"):
        response = client.post(
            f"/api/v1/buyer/tickets/{ticket_id}/clarify",
            headers=auth_headers["consumer"],
            json={"message": message},
        )
        assert response.status_code == 202, response.text

    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    payload = ticket.json()
    assert payload["status"] in {"waiting_human", "human_processing"}
    assert payload["ai_result_json"]["clarification_round"] == 2


def test_langgraph_missing_sign_time_hands_off(client, auth_headers):
    shipped = client.get(
        "/api/v1/buyer/orders?tab=shipped&page=1&page_size=1",
        headers=auth_headers["consumer"],
    )
    assert shipped.status_code == 200
    order_id = shipped.json()["items"][0]["id"]

    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "商品坏了，希望换货处理。",
        "换货",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    payload = ticket.json()
    assert payload["status"] in {"waiting_human", "human_processing"}
    assert payload["conversation_id"] is not None
    assert "转接人工客服" in payload["ai_reply"]


def test_feedback_satisfied_applies_exchange_plan(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望换货处理。",
        "换货",
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is None
    assert feedback.json()["ticket"]["status"] == "resolved"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert payload["after_sale_status"] == "completed"
    assert payload["refund_amount"] == "0.00"


def test_feedback_refund_over_100_requires_human(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望退货处理。",
        "退货",
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is not None
    assert feedback.json()["ticket"]["status"] in {"waiting_human", "human_processing"}
    order_update = feedback.json()["ticket"]["ai_result_json"]["order_update"]
    assert order_update["applied"] is False
    assert order_update["needs_human"] is True
    assert "100" in order_update["reason"]

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["refund_amount"] == "0.00"
    assert order.json()["payment_status"] == "paid"


def test_feedback_refund_under_100_auto_applies(client, auth_headers):
    order_id = _create_order("50.00")
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望退货处理。",
        "退货",
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is None
    assert feedback.json()["ticket"]["status"] == "resolved"
    assert feedback.json()["ticket"]["ai_result_json"]["order_update"]["applied"] is True

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert payload["refund_amount"] == "50.00"
    assert payload["payment_status"] == "refunded"
    assert payload["after_sale_status"] == "completed"
