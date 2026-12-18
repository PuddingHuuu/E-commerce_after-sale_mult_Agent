from datetime import datetime, timedelta
from decimal import Decimal

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import User
from app.order_ops import create_order


def _create_order(
    *,
    items: list[dict],
    order_status: str = "completed",
    payment_status: str = "paid",
    shipping_status: str = "delivered",
) -> tuple[int, list[dict]]:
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
            received_at=(
                None
                if shipping_status != "delivered"
                else datetime.now() - timedelta(days=2)
            ),
        )
        db.commit()
        result = [
            {
                "id": item.id,
                "product_name": item.product_name,
                "quantity": item.quantity,
                "pay_amount": str(item.pay_amount),
            }
            for item in order.items
        ]
        result.sort(key=lambda item: item["id"])
        return order.id, result
    finally:
        db.close()


def _post_ticket(client, auth_headers, order_id: int, payload: dict) -> dict:
    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": payload["description"],
            "expected_resolution": payload.get("expected_resolution"),
            **({"items": payload["items"]} if payload.get("items") is not None else {}),
            **(
                {"order_item_ids": payload["order_item_ids"]}
                if payload.get("order_item_ids") is not None
                else {}
            ),
        },
    )
    assert response.status_code == 202, response.text
    return response.json()


def _ticket(client, auth_headers, ticket_id: int) -> dict:
    response = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _order(client, auth_headers, order_id: int) -> dict:
    response = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_ticket_items_support_quantity_and_show_selected_quantity(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "双件商品",
                "sku_spec": "默认规格",
                "unit_price": "50.00",
                "quantity": 2,
            }
        ]
    )
    item = items[0]
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "items": [{"order_item_id": item["id"], "quantity": 1}],
            "description": "商品有质量问题，屏幕碎裂无法使用，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    ticket = _ticket(client, auth_headers, created["id"])
    selected = ticket["selected_order_items"][0]
    assert selected["quantity"] == 2
    assert selected["selected_quantity"] == 1
    assert ticket["ai_result_json"]["effective_scope"] == [
        {"order_item_id": item["id"], "quantity": 1}
    ]


def test_ticket_items_reject_quantity_over_remaining(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "双件商品",
                "sku_spec": "默认规格",
                "unit_price": "50.00",
                "quantity": 2,
            }
        ]
    )
    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "items": [{"order_item_id": items[0]["id"], "quantity": 3}],
            "description": "商品有质量问题，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    assert response.status_code == 400, response.text


def test_unshipped_partial_quantity_refund_auto_applies(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "双件商品",
                "sku_spec": "默认规格",
                "unit_price": "150.00",
                "quantity": 2,
            }
        ],
        order_status="pending_shipment",
        payment_status="paid",
        shipping_status="unshipped",
    )
    item = items[0]
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "items": [{"order_item_id": item["id"], "quantity": 1}],
            "description": "不想要了，退货处理。",
            "expected_resolution": "退货",
        },
    )
    feedback = client.post(
        f"/api/v1/buyer/tickets/{created['id']}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    assert feedback.json()["conversation_id"] is None
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "resolved"
    order = _order(client, auth_headers, order_id)
    assert Decimal(order["refund_amount"]) == Decimal("150.00")
    assert order["payment_status"] == "paid"
    assert order["order_status"] == "pending_shipment"
    order_item = order["items"][0]
    assert order_item["refund_quantity"] == 1
    assert Decimal(order_item["refund_amount"]) == Decimal("150.00")


def test_return_refund_execution_tracks_partial_quantity(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "双件商品",
                "sku_spec": "默认规格",
                "unit_price": "50.00",
                "quantity": 2,
            }
        ]
    )
    item = items[0]
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "items": [{"order_item_id": item["id"], "quantity": 1}],
            "description": "商品有质量问题，屏幕碎裂无法使用，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    ticket = _ticket(client, auth_headers, created["id"])
    assert ticket["status"] == "awaiting_feedback"
    feedback = client.post(
        f"/api/v1/buyer/tickets/{created['id']}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert feedback.status_code == 200, feedback.text
    ticket = feedback.json()["ticket"]
    assert ticket["status"] == "executing"
    execution = ticket["execution"]
    assert execution["status"] == "awaiting_return"
    assert execution["selected_item_quantities"] == {str(item["id"]): 1}
    assert Decimal(execution["planned_refund_amount"]) == Decimal("50.00")

    shipped = client.post(
        f"/api/v1/buyer/tickets/{created['id']}/return-shipment",
        headers=auth_headers["consumer"],
        json={"carrier": "顺丰", "tracking_no": "SF-RET-001"},
    )
    assert shipped.status_code == 200, shipped.text
    received = client.post(
        f"/api/v1/platform/tickets/{created['id']}/confirm-return",
        headers=auth_headers["platform"],
        json={"received": True},
    )
    assert received.status_code == 200, received.text
    order = _order(client, auth_headers, order_id)
    assert Decimal(order["refund_amount"]) == Decimal("50.00")
    order_item = order["items"][0]
    assert order_item["refund_quantity"] == 1
    assert Decimal(order_item["refund_amount"]) == Decimal("50.00")


def test_text_scope_can_narrow_quantity_from_description(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "双件商品",
                "sku_spec": "默认规格",
                "unit_price": "50.00",
                "quantity": 2,
            }
        ]
    )
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "order_item_ids": [items[0]["id"]],
            "description": "买了两个，只退1个，商品有质量问题，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    ticket = _ticket(client, auth_headers, created["id"])
    assert ticket["selected_order_items"][0]["selected_quantity"] == 1
    assert ticket["ai_result_json"]["effective_scope"] == [
        {"order_item_id": items[0]["id"], "quantity": 1}
    ]

    resolved = client.post(
        f"/api/v1/platform/tickets/{created['id']}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded"},
    )
    assert resolved.status_code == 200, resolved.text
    order = _order(client, auth_headers, order_id)
    order_item = order["items"][0]
    assert order_item["refund_quantity"] == 1
    assert Decimal(order_item["refund_amount"]) == Decimal("50.00")
    assert Decimal(order["refund_amount"]) == Decimal("50.00")


def test_text_scope_can_narrow_selected_items(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "测试商品甲",
                "sku_spec": "默认规格",
                "unit_price": "40.00",
                "quantity": 1,
            },
            {
                "product_name": "测试商品乙",
                "sku_spec": "默认规格",
                "unit_price": "60.00",
                "quantity": 1,
            },
        ]
    )
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "order_item_ids": [item["id"] for item in items],
            "description": "只退测试商品甲，商品有质量问题，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    ticket = _ticket(client, auth_headers, created["id"])
    assert [entry["id"] for entry in ticket["selected_order_items"]] == [items[0]["id"]]
    assert ticket["ai_result_json"]["effective_scope"] == [
        {"order_item_id": items[0]["id"], "quantity": 1}
    ]

    resolved = client.post(
        f"/api/v1/platform/tickets/{created['id']}/resolve",
        headers=auth_headers["platform"],
        json={"resolution": "refunded"},
    )
    assert resolved.status_code == 200, resolved.text
    order = _order(client, auth_headers, order_id)
    by_id = {item["id"]: item for item in order["items"]}
    assert Decimal(by_id[items[0]["id"]]["refund_amount"]) == Decimal("40.00")
    assert Decimal(by_id[items[1]["id"]]["refund_amount"]) == Decimal("0.00")
    assert Decimal(order["refund_amount"]) == Decimal("40.00")


def test_product_scope_mismatch_rejects_and_can_reinitiate(client, auth_headers):
    order_id, items = _create_order(
        items=[
            {
                "product_name": "测试商品甲",
                "sku_spec": "默认规格",
                "unit_price": "40.00",
                "quantity": 1,
            },
            {
                "product_name": "测试商品乙",
                "sku_spec": "默认规格",
                "unit_price": "60.00",
                "quantity": 1,
            },
        ]
    )
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "order_item_ids": [items[0]["id"]],
            "description": "我要退测试商品乙，商品有质量问题，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    ticket = _ticket(client, auth_headers, created["id"])
    assert ticket["status"] == "resolved"
    assert ticket["ticket_type"] == "reject"
    assert ticket["resolution"] == "rejected"
    assert ticket["ai_result_json"]["decision"]["policy_ref"] == "商品不匹配"
    assert ticket["ai_result_json"]["classification"]["scope_conflict_kind"] == "product"
    assert "测试商品乙" in ticket["ai_reply"]
    assert "测试商品甲" in ticket["ai_reply"]
    assert "重新发起工单" in ticket["ai_reply"]
    assert "勾选" in ticket["ai_reply"]
    assert "补充说明" not in ticket["ai_reply"]
    assert ticket["conversation_id"] is None

    # 驳回后可以重新发起一张选择正确商品的工单
    retried = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "order_item_ids": [items[1]["id"]],
            "description": "测试商品乙有质量问题，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    retried_ticket = _ticket(client, auth_headers, retried["id"])
    assert [entry["id"] for entry in retried_ticket["selected_order_items"]] == [items[1]["id"]]
    assert retried_ticket["ai_result_json"]["classification"]["scope_conflict_kind"] != "product"
    assert retried_ticket["ai_result_json"]["decision"]["policy_ref"] != "商品不匹配"


def test_llm_product_scope_mismatch_is_rejected(client, auth_headers, monkeypatch):
    from types import SimpleNamespace

    from app.agents import llm_client as llm_module
    from app.core.config import settings

    order_id, items = _create_order(
        items=[
            {
                "product_name": "测试商品甲",
                "sku_spec": "默认规格",
                "unit_price": "40.00",
                "quantity": 1,
            }
        ]
    )
    monkeypatch.setattr(settings, "llm_api_key", "test-key")

    def fake_chat_json(*_args, **_kwargs):
        return SimpleNamespace(
            data={
                "intent": "after_sale",
                "problem_type": "退换货申请",
                "action": "退货",
                "confidence": 0.9,
                "human_damage": False,
                "severity": None,
                "target_spec": None,
                "scope_items": [],
                "scope_confidence": 0.9,
                "scope_conflict": True,
                "scope_conflict_kind": "product",
                "mentioned_products": ["订单外商品"],
                "reason": "描述中的商品不在订单中",
            },
            model="test-model",
            prompt_tokens=10,
            completion_tokens=5,
            duration_ms=3,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)
    created = _post_ticket(
        client,
        auth_headers,
        order_id,
        {
            "order_item_ids": [items[0]["id"]],
            "description": "我要退订单外商品，商品有质量问题，希望退货处理。",
            "expected_resolution": "退货",
        },
    )
    ticket = _ticket(client, auth_headers, created["id"])
    assert ticket["status"] == "resolved"
    assert ticket["ticket_type"] == "reject"
    assert ticket["resolution"] == "rejected"
    assert ticket["ai_result_json"]["decision"]["policy_ref"] == "商品不匹配"
    assert ticket["ai_result_json"]["classification"]["mentioned_products"] == ["订单外商品"]
    assert "订单外商品" in ticket["ai_reply"]
    assert "测试商品甲" in ticket["ai_reply"]
    assert "重新发起工单" in ticket["ai_reply"]
    assert ticket["conversation_id"] is None
