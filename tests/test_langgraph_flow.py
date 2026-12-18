from datetime import datetime, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Order, User
from app.order_ops import create_order


def _create_ticket(
    client,
    auth_headers,
    order_id: int,
    description: str,
    expected: str,
    *,
    order_item_ids: list[int] | None = None,
) -> int:
    payload = {
        "order_id": order_id,
        "description": description,
        "expected_resolution": expected,
    }
    if order_item_ids is not None:
        payload["order_item_ids"] = order_item_ids
    created = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json=payload,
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
    unpaid: bool = False,
    received: bool = False,
    in_transit: bool = False,
    missing_received_at: bool = False,
) -> int:
    db = SessionLocal()
    try:
        customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
        order_status = "completed"
        if unpaid:
            order_status = "pending_payment"
        elif unshipped:
            order_status = "pending_shipment"
        elif in_transit:
            order_status = "shipped"
        elif received:
            order_status = "received"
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
            order_status=order_status,
            payment_status="unpaid" if unpaid else "paid",
            shipping_status=(
                "unshipped"
                if (unpaid or unshipped)
                else "shipped"
                if in_transit
                else "delivered"
            ),
            received_at=(
                None
                if (unpaid or unshipped or missing_received_at)
                else datetime.now() - timedelta(days=days_ago)
            ),
        )
        db.commit()
        return order.id
    finally:
        db.close()


def _create_multi_item_order(
    items: list[dict],
    *,
    order_status: str = "pending_shipment",
    payment_status: str = "paid",
    shipping_status: str = "unshipped",
) -> tuple[int, list[int]]:
    db = SessionLocal()
    try:
        customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
        order = create_order(
            db,
            user_id=customer_id,
            items=items,
            receiver_name="林晓",
            receiver_phone="13812345678",
            receiver_address="演示收货地址",
            order_status=order_status,
            payment_status=payment_status,
            shipping_status=shipping_status,
        )
        db.commit()
        return order.id, [item.id for item in order.items]
    finally:
        db.close()


def _mark_order_shipped(order_id: int) -> None:
    db = SessionLocal()
    try:
        order = db.get(Order, order_id)
        order.order_status = "shipped"
        order.shipping_status = "shipped"
        order.shipped_at = datetime.now()
        order.tracking_no = "SF-TEST-001"
        db.commit()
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
        "gate",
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
        received=True,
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


def test_buyer_can_cancel_unfinished_ticket(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望换货。",
        "换货",
    )
    cancelled = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/cancel",
        headers=auth_headers["consumer"],
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"

    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    assert ticket.json()["status"] == "cancelled"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["after_sale_status"] == "none"

    again = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/cancel",
        headers=auth_headers["consumer"],
    )
    assert again.status_code == 409


def test_buyer_can_cancel_human_ticket(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "商品屏幕碎了，开不了机，完全不能用，希望换货。",
        "换货",
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": False, "reason": "还是想再确认一下"},
    )
    assert feedback.status_code == 200
    assert feedback.json()["ticket"]["status"] in {"waiting_human", "human_processing"}

    cancelled = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/cancel",
        headers=auth_headers["consumer"],
    )
    assert cancelled.status_code == 200, cancelled.text
    assert cancelled.json()["status"] == "cancelled"


def test_buyer_cannot_cancel_resolved_ticket(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "我不小心把商品摔坏了，想换货。",
        "换货",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    assert ticket.json()["status"] == "resolved"
    cancelled = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/cancel",
        headers=auth_headers["consumer"],
    )
    assert cancelled.status_code == 409


def test_low_confidence_safe_refund_waits_for_user(client, auth_headers):
    order_id = _create_order("101.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，取消订单。",
        "取消订单",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["ticket_type"] == "refund_only"
    assert payload["ai_result_json"]["review_required"] is True
    assert payload["ai_result_json"]["ticket_result"]["need_human"] is False
    assert payload["ai_result_json"]["ticket_result"]["review_required"] is True
    assert payload["conversation_id"] is None

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["refund_amount"] == "0.00"

    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": False, "reason": "方案不太对"},
    )
    assert feedback.status_code == 200
    assert feedback.json()["conversation_id"] is not None


def test_unpaid_refund_is_directly_rejected(client, auth_headers):
    order_id = _create_order("68.00", unpaid=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "还没付款，我要退款处理。",
        "退款",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["ticket_type"] == "cancel_order"
    assert payload["ai_result_json"]["gate"]["verdict"] == "alternative"
    options = payload["ai_result_json"]["proposed_actions"]["options"]
    assert any(option["key"] == "cancel_unpaid_order" for option in options)
    assert payload["ai_result_json"]["verify"]["passed"] is True

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["order_status"] == "pending_payment"
    assert order.json()["refund_amount"] == "0.00"


def test_unshipped_quality_offers_alternatives(client, auth_headers):
    order_id = _create_order("68.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "商品坏了，想换货处理。",
        "换货",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["ai_result_json"]["gate"]["verdict"] == "alternative"
    options = payload["ai_result_json"]["proposed_actions"]["options"]
    assert any(option["key"] == "cancel_unshipped_refund" for option in options)


def test_in_transit_return_offers_alternatives(client, auth_headers):
    order_id = _create_order("68.00", in_transit=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不要了，退货退货的。",
        "退货",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    assert payload["status"] == "awaiting_feedback"
    assert payload["ticket_type"] == "return_refund"
    assert payload["ai_result_json"]["gate"]["verdict"] == "alternative"
    options = payload["ai_result_json"]["proposed_actions"]["options"]
    keys = {option["key"] for option in options}
    assert "intercept_return_refund" in keys
    assert "wait_until_signed" in keys
    assert "transfer_human" in keys
    assert payload["ai_result_json"]["verify"]["passed"] is True


def test_received_cancel_is_directly_rejected(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "不想要了，取消订单。",
        "取消订单",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    assert payload["status"] == "resolved"
    assert payload["ticket_type"] == "reject"
    assert payload["ai_result_json"]["gate"]["verdict"] == "reject"


def test_unpaid_order_can_cancel_without_refund(client, auth_headers):
    order_id = _create_order("68.00", unpaid=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "还没付款，不想要了，取消订单。",
        "取消订单",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    payload = ticket.json()
    # 未付款取消属于系统直接执行的处置，创建后即结案
    assert payload["status"] == "resolved"
    assert payload["ticket_type"] == "cancel_order"
    assert payload["resolution"] == "cancelled"
    assert payload["ai_result_json"]["ticket_result"]["resolution"] == "cancelled"
    assert payload["ai_result_json"]["verify"]["passed"] is True
    assert "已为您取消" in payload["ai_reply"]
    assert "已为您登记取消" not in payload["ai_reply"]

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    order_payload = order.json()
    assert order_payload["order_status"] == "cancelled"
    assert order_payload["payment_status"] == "closed"
    assert order_payload["refund_amount"] == "0.00"
    assert order_payload["after_sale_status"] == "completed"

    # 已取消订单不能再发起售后
    blocked = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": "已取消的订单还想售后处理一下。",
        },
    )
    assert blocked.status_code == 400


def test_unpaid_modify_hands_off(client, auth_headers):
    order_id = _create_order("68.00", unpaid=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "还没付款，地址填错了，帮我改一下地址。",
        "改地址",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    payload = ticket.json()
    assert payload["status"] in {"waiting_human", "human_processing"}
    assert payload["ticket_type"] == "order_modify"
    assert "转接人工客服" in payload["ai_reply"]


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


def test_langgraph_missing_sign_time_estimated_from_order(client, auth_headers):
    order_id = _create_order("68.00", missing_received_at=True)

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
    # 缺少签收时间时按订单更新时间估算，15 天质量问题换货仍可自动出方案
    assert payload["status"] == "awaiting_feedback"
    assert payload["ticket_type"] == "exchange"
    assert payload["ai_result_json"]["verify"]["passed"] is True
    assert "换货" in payload["ai_reply"]


def test_return_refund_waits_for_receipt_before_refund(client, auth_headers, recent_order_id):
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
    assert feedback.json()["conversation_id"] is None
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "executing"
    assert ticket["execution"]["status"] == "awaiting_return"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["refund_amount"] == "0.00"

    early = client.post(
        f"/api/v1/platform/tickets/{ticket_id}/confirm-return",
        headers=auth_headers["platform"],
        json={"received": True},
    )
    assert early.status_code == 409

    shipped = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/return-shipment",
        headers=auth_headers["consumer"],
        json={"carrier": "顺丰", "tracking_no": "SF123456789"},
    )
    assert shipped.status_code == 200, shipped.text
    assert shipped.json()["execution"]["status"] == "return_in_transit"

    confirmed = client.post(
        f"/api/v1/platform/tickets/{ticket_id}/confirm-return",
        headers=auth_headers["platform"],
        json={"received": True, "note": "验收通过"},
    )
    assert confirmed.status_code == 200, confirmed.text
    final = confirmed.json()
    assert final["status"] == "resolved"
    assert final["execution"]["status"] == "completed"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert payload["refund_amount"] == order.json()["paid_amount"]
    assert payload["payment_status"] == "refunded"
    assert payload["after_sale_status"] == "completed"
    assert payload["after_sale_result"] == "refunded"
    assert payload["after_sale_ticket_type"] == "return_refund"
    assert payload["after_sale_ticket_no"]


def test_feedback_exchange_waits_for_receipt(client, auth_headers, recent_order_id):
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
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "executing"
    assert ticket["execution"]["status"] == "awaiting_return"

    shipped = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/return-shipment",
        headers=auth_headers["consumer"],
        json={"carrier": "顺丰", "tracking_no": "SF987654321"},
    )
    assert shipped.status_code == 200

    confirmed = client.post(
        f"/api/v1/platform/tickets/{ticket_id}/confirm-return",
        headers=auth_headers["platform"],
        json={"received": True},
    )
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["status"] == "resolved"
    assert confirmed.json()["execution"]["status"] == "completed"

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["after_sale_status"] == "completed"
    assert order.json()["refund_amount"] == "0.00"


def test_unshipped_refund_over_100_auto_applies(client, auth_headers):
    order_id = _create_order("120.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，取消订单。",
        "取消订单",
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is None
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "resolved"
    assert ticket["execution"]["status"] == "completed"
    order_update = ticket["ai_result_json"]["order_update"]
    assert order_update["applied"] is True
    assert order_update["auto_approved"] is True
    assert order_update["approval_policy"] == "unshipped_auto_approve"

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert payload["refund_amount"] == "120.00"
    assert payload["payment_status"] == "refunded"
    assert payload["order_status"] == "cancelled"
    assert payload["after_sale_status"] == "completed"
    assert payload["cancelled_at"]


def test_unshipped_refund_under_100_auto_applies(client, auth_headers):
    order_id = _create_order("50.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，取消订单。",
        "取消订单",
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is None
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "resolved"
    assert ticket["execution"]["status"] == "completed"
    assert ticket["ai_result_json"]["order_update"]["applied"] is True

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    payload = order.json()
    assert payload["refund_amount"] == "50.00"
    assert payload["payment_status"] == "refunded"
    assert payload["after_sale_status"] == "completed"
    assert payload["after_sale_result"] == "refunded"
    assert payload["after_sale_ticket_type"] == "refund_only"


def test_unshipped_partial_refund_over_100_auto_applies(client, auth_headers):
    order_id, item_ids = _create_multi_item_order(
        [
            {"product_name": "低价商品", "unit_price": "60.00", "quantity": 1},
            {"product_name": "高价商品", "unit_price": "150.00", "quantity": 1},
        ]
    )
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，退货处理。",
        "退货",
        order_item_ids=[item_ids[1]],
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is None
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "resolved"
    assert ticket["ai_result_json"]["order_update"]["auto_approved"] is True

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    ).json()
    assert order["refund_amount"] == "150.00"
    assert order["payment_status"] == "paid"
    assert order["order_status"] == "pending_shipment"
    by_name = {item["product_name"]: item for item in order["items"]}
    assert by_name["高价商品"]["refund_amount"] == "150.00"
    assert by_name["低价商品"]["refund_amount"] == "0.00"


def test_refund_after_shipment_requires_human(client, auth_headers):
    order_id = _create_order("120.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "不想要了，取消订单。",
        "取消订单",
    )
    _mark_order_shipped(order_id)

    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is not None
    ticket = feedback.json()["ticket"]
    assert ticket["status"] in {"waiting_human", "human_processing"}
    order_update = ticket["ai_result_json"]["order_update"]
    assert order_update["applied"] is False
    assert order_update["needs_human"] is True
    assert "变化" in order_update["reason"]

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    ).json()
    assert order["refund_amount"] == "0.00"
    assert order["payment_status"] == "paid"


def test_invoice_auto_closes_after_verify(client, auth_headers):
    order_id = _create_order("69.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "麻烦开一下发票，抬头是个人。",
        "开票",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    ).json()
    assert ticket["status"] == "resolved"
    assert ticket["resolution"] == "closed"
    assert ticket["ai_result_json"]["informational_auto_close"]["policy"] == "verified_informational_result"

    order = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    ).json()
    assert order["after_sale_status"] == "completed"


def test_urge_shipment_auto_closes_after_verify(client, auth_headers):
    order_id = _create_order("69.00", unshipped=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "麻烦尽快发货，着急用。",
        "催发货",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    ).json()
    assert ticket["status"] == "resolved"
    assert ticket["resolution"] == "closed"


def test_logistics_still_waits_for_buyer_confirmation(client, auth_headers):
    order_id = _create_order("69.00", in_transit=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "物流一直不动，帮我看看。",
        "查询物流",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    ).json()
    assert ticket["status"] == "awaiting_feedback"
    assert ticket["ticket_type"] == "logistics"


def test_gate_reject_uses_knowledge_script(client, auth_headers):
    order_id = _create_order("68.00", unpaid=True)
    ticket_id = _create_ticket(
        client,
        auth_headers,
        order_id,
        "怎么还没发货，帮我催一下。",
        "催发货",
    )
    ticket = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    ).json()
    assert ticket["status"] == "resolved"
    assert ticket["resolution"] == "rejected"
    assert ticket["ticket_type"] == "reject"
    assert ticket["ai_result_json"]["verify"]["passed"] is True

    knowledge = ticket["ai_result_json"]["knowledge"]
    assert knowledge["script_id"] == "SCR-GATE-STATE-REJECT-001"
    assert knowledge["policy"]["policy_ref"] == "订单状态不允许"
    assert knowledge["citations"]["policy_ref"] == "订单状态不允许"
    assert "当前订单状态不支持该售后申请" in ticket["ai_reply"]
    assert "订单未付款，无法发货" in ticket["ai_reply"]


def test_gibberish_submission_rejected_before_classifier(client, auth_headers, recent_order_id):
    before = client.get(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        params={"page": 1, "page_size": 50},
    ).json()
    order_before = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    ).json()

    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": recent_order_id,
            "description": "asdfghjkl qwerty",
            "expected_resolution": "",
        },
    )
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert "乱码" in detail or "重新填写" in detail

    after = client.get(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        params={"page": 1, "page_size": 50},
    ).json()
    assert after["total"] == before["total"]
    order_after = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    ).json()
    assert order_after["after_sale_status"] == order_before["after_sale_status"]


def test_gibberish_clarification_rejected_and_ticket_can_retry(
    client, auth_headers, recent_order_id
):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "这个订单有点问题，帮我看看怎么处理比较好。",
        "帮我看看",
    )
    rejected = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/clarify",
        headers=auth_headers["consumer"],
        json={"message": "zxcvbnm hjkl"},
    )
    assert rejected.status_code == 422, rejected.text
    assert "乱码" in rejected.json()["detail"] or "重新填写" in rejected.json()["detail"]

    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    ).json()
    assert ticket["status"] == "awaiting_clarification"
    assert ticket["ai_result_json"]["clarification_round"] == 0
    assert ticket["ai_result_json"]["clarifications"] == []

    clarified = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/clarify",
        headers=auth_headers["consumer"],
        json={"message": "商品屏幕碎了，开不了机，完全不能用，希望换货处理。"},
    )
    assert clarified.status_code == 202, clarified.text

    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    ).json()
    assert ticket["status"] == "awaiting_feedback"
    assert ticket["problem_type"] == "质量问题"
    assert ticket["ticket_type"] == "exchange"
    assert ticket["ai_result_json"]["classification"]["intent"] == "after_sale"
    assert ticket["ai_result_json"]["clarification_round"] == 1


def test_explicit_human_request_hands_off(client, auth_headers, recent_order_id):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "不要 AI，帮我转人工客服处理。",
        "",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    ).json()
    assert ticket["status"] in {"waiting_human", "human_processing"}
    assert ticket["ticket_type"] == "other"
    assert ticket["conversation_id"] is not None
    assert ticket["ai_result_json"]["classification"]["intent"] == "human_request"
    assert "转接人工客服" in ticket["ai_reply"]
    assert "如仍有疑问" not in ticket["ai_reply"]

    knowledge = ticket["ai_result_json"]["knowledge"]
    assert knowledge["script_id"] == "SCR-REJ-USER-REQUEST-001"
    assert knowledge["policy"]["policy_ref"] == "用户主动要求转人工"


def test_complaint_gets_comfort_reply_and_can_be_confirmed(
    client, auth_headers, recent_order_id
):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "你们客服态度太差了",
        "",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    ).json()
    assert ticket["status"] == "awaiting_feedback"
    assert ticket["ticket_type"] == "comfort"
    assert ticket["resolution"] is None
    assert ticket["conversation_id"] is None
    assert ticket["ai_result_json"]["classification"]["intent"] == "complaint"
    assert ticket["ai_result_json"]["decision"]["policy_ref"] == "情绪安抚"
    assert ticket["ai_result_json"]["gate"]["verdict"] == "comfort"
    assert ticket["ai_result_json"]["verify"]["passed"] is True

    reply = ticket["ai_reply"]
    assert "非常抱歉" in reply
    assert "平台客服" in reply
    assert "7 天无理由" in reply
    assert "转人工客服" in reply
    knowledge = ticket["ai_result_json"]["knowledge"]
    assert knowledge["policy"]["policy_ref"] == "情绪安抚"
    assert knowledge["script_id"] == "SCR-COMFORT-001"
    assert ticket["ai_result_json"]["ticket_result"]["comfort_options"]

    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    payload = feedback.json()["ticket"]
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "closed"


def test_pure_insult_is_comforted_instead_of_rejected_and_can_transfer_human(
    client, auth_headers, recent_order_id
):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "垃圾客服，傻逼",
        "",
    )
    ticket = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    ).json()
    assert ticket["ticket_type"] == "comfort"
    assert ticket["status"] == "awaiting_feedback"
    assert ticket["ai_result_json"]["classification"]["intent"] == "complaint"
    assert "非常抱歉" in ticket["ai_reply"]

    feedback = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": False, "reason": "还是很生气"},
    )
    assert feedback.status_code == 200, feedback.text
    payload = feedback.json()
    assert payload["ticket"]["status"] in {"waiting_human", "human_processing"}
    assert payload["conversation_id"] is not None
