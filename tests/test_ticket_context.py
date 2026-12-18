from datetime import datetime, timedelta

from sqlalchemy import select

from app.agents.classification import graph as classification_graph
from app.agents.graph import runner
from app.db.session import SessionLocal
from app.models import Order, OrderItem, Product, Ticket, User
from app.order_ops import create_order
from app.order_ops.context import (
    build_ticket_context,
    hydrate_ticket_context,
    is_valid_ticket_context,
)


def _create_order_with_product() -> tuple[int, int, int, str]:
    db = SessionLocal()
    try:
        customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
        product = db.scalars(select(Product).order_by(Product.id)).first()
        assert product is not None
        sku = product.skus[0] if product.skus else None
        order = create_order(
            db,
            user_id=customer_id,
            items=[
                {
                    "product_id": product.id,
                    "sku_id": sku.sku_id if sku else None,
                    "product_name": product.name,
                    "sku_spec": sku.spec if sku else "默认规格",
                    "unit_price": "60.00",
                    "quantity": 2,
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
        db.commit()
        item_id = order.items[0].id
        return order.id, item_id, product.id, product.category
    finally:
        db.close()


def test_create_ticket_persists_compact_static_context(client, auth_headers):
    order_id, item_id, product_id, category = _create_order_with_product()
    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "items": [{"order_item_id": item_id, "quantity": 1}],
            "description": "商品有质量问题，希望换货处理。",
            "expected_resolution": "换货",
        },
    )
    assert response.status_code == 202, response.text
    ticket_id = response.json()["id"]

    db = SessionLocal()
    try:
        ticket = db.get(Ticket, ticket_id)
        context = ticket.input_context_json
        assert is_valid_ticket_context(context)
        assert context["schema_version"] == 1
        assert context["captured_at"]
        item = context["items"][0]
        assert item["id"] == item_id
        assert item["selected"] is True
        assert item["selected_quantity"] == 1
        assert item["quantity"] == 2
        assert item["pay_amount"] == "120.00"
        # 易变字段不进入静态上下文
        assert "refund_quantity" not in item
        assert "refund_amount" not in item
        assert "order_status" not in context
        assert "paid_amount" not in context
        # 不保存 PII
        serialized = str(context)
        assert "13812345678" not in serialized
        assert "演示收货地址" not in serialized
        # 商品只保留规则需要的紧凑字段
        product = context["products"][0]
        assert product["product_id"] == product_id
        assert product["category"] == category
        assert "brand" not in product
        assert "description" not in product
        assert "attributes" not in product
        assert "after_sale_note" not in product
        assert all("price" not in sku for sku in product["skus"])
    finally:
        db.close()


def test_hydrate_uses_live_order_state_and_static_product_info():
    order_id, item_id, product_id, _ = _create_order_with_product()
    db = SessionLocal()
    try:
        order = db.get(Order, order_id)
        context = build_ticket_context(db, order, [(item_id, 1)])

        # 模拟工单创建后订单状态与商品项退款发生变化
        order.order_status = "shipped"
        order.shipping_status = "shipped"
        order.shipped_at = datetime.now()
        order.tracking_no = "SF-TEST-001"
        item = db.get(OrderItem, item_id)
        item.refund_quantity = 1
        item.refund_amount = "60.00"
        db.commit()

        hydrated = hydrate_ticket_context(context, order)
        assert hydrated is not None
        snapshot, products = hydrated
        assert snapshot["shipping_status"] == "shipped"
        assert snapshot["order_status"] == "shipped"
        assert snapshot["tracking_no"] == "SF-TEST-001"
        snapshot_item = snapshot["items"][0]
        assert snapshot_item["refund_quantity"] == 1
        assert snapshot_item["refund_amount"] == "60.00"
        assert snapshot_item["selected_quantity"] == 1
        assert snapshot_item["product_name"] == order.items[0].product_name
        assert products[0]["product_id"] == product_id
        # 实时合并后保留与现有快照一致的结构
        assert snapshot["all_items"][0]["selected"] is True
        assert snapshot["selected_item_ids"] == [item_id]
        assert snapshot["selected_item_quantities"] == {str(item_id): 1}
    finally:
        db.close()


def test_classification_nodes_reuse_injected_context_without_db(monkeypatch):
    order_id, item_id, _, _ = _create_order_with_product()
    db = SessionLocal()
    try:
        order = db.get(Order, order_id)
        context = build_ticket_context(db, order, [(item_id, 1)])
        snapshot, products = hydrate_ticket_context(context, order)
    finally:
        db.close()

    def _fail_open_session():
        raise AssertionError("classification node should not open a DB session")

    monkeypatch.setattr(classification_graph, "open_session", _fail_open_session)
    order_result = classification_graph.order_node(
        {"order_id": order_id, "order_facts": snapshot}
    )
    assert order_result["order_facts"] == snapshot
    assert order_result["timings"]["order_query"] >= 0
    products_result = classification_graph.products_node(
        {"order_facts": snapshot, "products": products}
    )
    assert products_result["products"] == products
    assert products_result["timings"]["product_query"] >= 0


def test_classification_order_node_falls_back_to_db_when_context_missing(monkeypatch):
    order_id, item_id, _, _ = _create_order_with_product()
    calls = {"count": 0}
    real_open_session = classification_graph.open_session

    def _counting_open_session():
        calls["count"] += 1
        return real_open_session()

    monkeypatch.setattr(classification_graph, "open_session", _counting_open_session)
    result = classification_graph.order_node(
        {
            "order_id": order_id,
            "order_item_ids": [item_id],
            "order_item_quantities": {item_id: 1},
        }
    )
    assert calls["count"] == 1
    assert result["order_facts"]["order_id"] == order_id
    assert result["order_facts"]["items"][0]["id"] == item_id


def test_runner_injects_hydrated_context_into_graph_state(client, auth_headers, monkeypatch):
    order_id, item_id, _, _ = _create_order_with_product()
    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "items": [{"order_item_id": item_id, "quantity": 1}],
            "description": "商品有质量问题，希望换货处理。",
            "expected_resolution": "换货",
        },
    )
    assert response.status_code == 202, response.text
    ticket_id = response.json()["id"]

    captured: dict = {}

    class _CapturingGraph:
        def invoke(self, state, config=None):
            captured.update(state)
            return {}

    db = SessionLocal()
    try:
        ticket = db.get(Ticket, ticket_id)
        original_status = ticket.status
        ticket.status = "ai_processing"
        db.commit()
    finally:
        db.close()

    monkeypatch.setattr(runner, "get_graph", lambda: _CapturingGraph())
    try:
        runner.process_ticket(ticket_id)
        assert captured["order_facts"]["order_id"] == order_id
        assert captured["order_facts"]["items"][0]["id"] == item_id
        assert captured["products"][0]["product_id"] is not None
    finally:
        db = SessionLocal()
        try:
            ticket = db.get(Ticket, ticket_id)
            ticket.status = original_status
            db.commit()
        finally:
            db.close()


def test_invalid_ticket_context_is_rejected():
    assert is_valid_ticket_context(None) is False
    assert is_valid_ticket_context({"schema_version": 999, "items": [], "products": []}) is False
    assert hydrate_ticket_context({"schema_version": 1}, None) is None
