from datetime import datetime, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import MerchantConfirmation, User
from app.order_ops import create_order

SPEC_DESCRIPTION = "颜色买错了，商品还没发出，想换成云白色，麻烦换货。"
UNCLEAR_DESCRIPTION = "颜色买错了，商品还没发出，想换个颜色，麻烦换货。"
UNKNOWN_SPEC_DESCRIPTION = "颜色买错了，商品还没发出，想换成紫色，麻烦换货。"
ADDRESS_DESCRIPTION = (
    "地址填错了，商品还没发出，帮我改到浙江省杭州市西湖区文三路100号，"
    "收件人张三，电话13800001111。"
)
ADDRESS_WITHOUT_TARGET = "地址填错了，商品还没发出，帮我改一下地址。"
TARGET_SPEC = "云白 / 旗舰版"


def _create_unshipped_order(
    price: str = "399.00",
    *,
    sku_spec: str = "曜石黑 / 旗舰版",
    sku_id: str | None = "DIGI-EAR-001",
    product_id: int | None = 1001,
    product_name: str = "无线降噪耳机",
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
                    "sku_spec": sku_spec,
                    "unit_price": price,
                    "quantity": 1,
                }
            ],
            receiver_name="林晓",
            receiver_phone="13812345678",
            receiver_address="演示收货地址",
            order_status="pending_shipment",
            payment_status="paid",
            shipping_status="unshipped",
            shop_id=1,
        )
        db.commit()
        return order.id
    finally:
        db.close()


def _create_ticket(
    client,
    auth_headers,
    order_id: int,
    *,
    description: str = SPEC_DESCRIPTION,
    expected_resolution: str = "换货",
) -> int:
    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": description,
            "expected_resolution": expected_resolution,
        },
    )
    assert response.status_code == 202, response.text
    return response.json()["id"]


def _ticket(client, auth_headers, ticket_id: int) -> dict:
    response = client.get(
        f"/api/v1/buyer/tickets/{ticket_id}",
        headers=auth_headers["consumer"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _merchant_confirmations(client, auth_headers, status: str | None = None) -> list[dict]:
    params = {"status": status} if status else {}
    response = client.get(
        "/api/v1/merchant/confirmations",
        headers=auth_headers["merchant"],
        params=params,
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


def test_unshipped_exchange_extracts_spec_and_creates_confirmation(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id)

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["ticket_type"] == "order_modify"
    # AI 从描述“想换成云白色”中提取，并匹配到数据库中的真实 SKU 规格
    assert payload["target_spec"] == TARGET_SPEC
    confirmation = payload["merchant_confirmation"]
    assert confirmation["status"] == "pending"
    assert confirmation["current_spec"] == "曜石黑 / 旗舰版"
    assert confirmation["requested_spec"] == TARGET_SPEC

    items = _merchant_confirmations(client, auth_headers, "pending")
    match = next(item for item in items if item["ticket_id"] == ticket_id)
    assert match["order_no"]
    assert match["product_name"] == "无线降噪耳机"
    assert match["quantity"] == 1
    assert match["requested_spec"] == TARGET_SPEC
    assert match["current_price"] == "399.00"
    assert {option["spec"] for option in match["available_specs"]} == {
        "曜石黑 / 旗舰版",
        "云白 / 旗舰版",
        "晨曦蓝 / 旗舰版",
    }


def test_unclear_exchange_spec_asks_for_clarification_then_dispatches(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id, description=UNCLEAR_DESCRIPTION)

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "awaiting_clarification"
    assert payload["ticket_type"] == "clarify"
    assert "可选规格" in payload["ai_reply"]
    assert TARGET_SPEC in payload["ai_reply"]
    assert payload["merchant_confirmation"] is None

    clarified = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/clarify",
        headers=auth_headers["consumer"],
        json={"message": "想换成云白色"},
    )
    assert clarified.status_code == 202, clarified.text

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["target_spec"] == TARGET_SPEC


def test_unknown_exchange_spec_asks_for_clarification(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description=UNKNOWN_SPEC_DESCRIPTION,
    )

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "awaiting_clarification"
    assert "可选规格" in payload["ai_reply"]
    assert "云白 / 旗舰版" in payload["ai_reply"]
    assert "晨曦蓝 / 旗舰版" in payload["ai_reply"]
    assert payload["merchant_confirmation"] is None


def test_unshipped_address_change_creates_merchant_confirmation(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description=ADDRESS_DESCRIPTION,
        expected_resolution="修改地址",
    )

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    confirmation = payload["merchant_confirmation"]
    assert confirmation["change_type"] == "address"
    assert confirmation["status"] == "pending"
    assert "文三路100号" in confirmation["requested_address"]
    assert "演示收货地址" in confirmation["current_address"]

    items = _merchant_confirmations(client, auth_headers, "pending")
    match = next(item for item in items if item["ticket_id"] == ticket_id)
    assert match["change_type"] == "address"
    assert match["product_name"] is None
    assert "文三路100号" in match["requested_address"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation['id']}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_address": "浙江省杭州市西湖区文三路100号 张三 13800001111"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    assert "文三路100号" in response.json()["accepted_address"]

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "closed"
    assert payload["execution"]["execution_type"] == "order_modify"
    assert payload["execution"]["status"] == "completed"
    order = _order(client, auth_headers, order_id)
    assert order["receiver_address"].startswith("浙江省杭州市西湖区文三路100号")
    assert order["after_sale_status"] == "completed"


def test_unshipped_address_without_target_asks_for_clarification_then_dispatches(
    client, auth_headers
):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description=ADDRESS_WITHOUT_TARGET,
        expected_resolution="修改地址",
    )

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "awaiting_clarification"
    assert "收货地址" in payload["ai_reply"]
    assert "补充信息" in payload["ai_reply"]
    assert "提交补充信息" in payload["ai_reply"]
    assert payload["ai_result_json"]["knowledge"]["script_id"] == "SCR-COM-CLARIFY-001"
    clarification = payload["ai_result_json"]["clarification"]
    assert "收货地址" in clarification["needed_info"]
    assert clarification["needed_info"] in payload["ai_reply"]
    assert payload["merchant_confirmation"] is None

    clarified = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/clarify",
        headers=auth_headers["consumer"],
        json={"message": "浙江省杭州市西湖区文三路100号 张三 13800001111"},
    )
    assert clarified.status_code == 202, clarified.text

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["merchant_confirmation"]["change_type"] == "address"
    assert "文三路100号" in payload["merchant_confirmation"]["requested_address"]


def test_watch_white_color_request_matches_catalog_and_dispatches(client, auth_headers):
    order_id = _create_unshipped_order(
        "899.00",
        sku_spec="46mm / 曜黑",
        sku_id="DIGI-WATCH-001",
        product_id=1004,
        product_name="智能运动手表",
    )
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description="买错颜色了，商品还没发出，我要换白色的，麻烦换货。",
    )

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["target_spec"] == "46mm / 白色"
    assert payload["merchant_confirmation"]["requested_spec"] == "46mm / 白色"


def test_no_alternative_spec_rejects_instead_of_hands_off(client, auth_headers):
    order_id = _create_unshipped_order(
        "68.00",
        sku_spec="默认规格",
        sku_id=None,
        product_id=9999,
        product_name="无目录旧款商品",
    )
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description="颜色买错了，商品还没发出，想换成白色，麻烦换货。",
    )

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "rejected"
    assert payload["merchant_confirmation"] is None
    assert "暂无可更换" in payload["ai_reply"]
    assert _order(client, auth_headers, order_id)["after_sale_status"] == "rejected"


def test_merchant_accept_applies_spec_and_audits(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id)
    confirmation_id = _ticket(client, auth_headers, ticket_id)["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_spec": TARGET_SPEC, "note": "该颜色有现货"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "accepted"
    assert response.json()["accepted_spec"] == TARGET_SPEC

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "closed"
    assert TARGET_SPEC in payload["ai_reply"]
    assert payload["merchant_confirmation"]["status"] == "accepted"
    assert payload["execution"]["execution_type"] == "order_modify"
    assert payload["execution"]["status"] == "completed"
    audit_actions = [item["action"] for item in payload["execution"]["audit_history"]]
    assert audit_actions == ["merchant_accept", "apply_order_modify"]

    order = _order(client, auth_headers, order_id)
    assert order["items"][0]["sku_id"] == "DIGI-EAR-002"
    assert order["items"][0]["sku_spec"] == TARGET_SPEC
    assert order["order_status"] == "pending_shipment"
    assert order["payment_status"] == "paid"
    assert order["after_sale_status"] == "completed"


def test_merchant_accept_rejects_spec_not_in_catalog(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id)
    confirmation_id = _ticket(client, auth_headers, ticket_id)["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_spec": "黑色 / 基础款"},
    )
    assert response.status_code == 400, response.text
    assert "可选规格" in response.json()["detail"]

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["merchant_confirmation"]["status"] == "pending"
    order = _order(client, auth_headers, order_id)
    assert order["items"][0]["sku_spec"] == "曜石黑 / 旗舰版"


def test_merchant_can_choose_alternative_catalog_spec(client, auth_headers):
    order_id = _create_unshipped_order(
        "899.00",
        sku_spec="46mm / 曜黑",
        sku_id="DIGI-WATCH-001",
        product_id=1004,
        product_name="智能运动手表",
    )
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description="买错颜色了，商品还没发出，我想换白色，麻烦换货。",
    )
    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["target_spec"] == "46mm / 白色"
    confirmation_id = payload["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_spec": "42mm / 银白", "note": "白色缺货，提供同价银白"},
    )
    assert response.status_code == 200, response.text

    order = _order(client, auth_headers, order_id)
    assert order["items"][0]["sku_id"] == "DIGI-WATCH-003"
    assert order["items"][0]["sku_spec"] == "42mm / 银白"


def test_merchant_accept_matches_existing_sku_by_normalized_spec(client, auth_headers):
    order_id = _create_unshipped_order(sku_spec="旧规格", sku_id=None)
    ticket_id = _create_ticket(client, auth_headers, order_id)
    confirmation_id = _ticket(client, auth_headers, ticket_id)["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_spec": " 云白/旗舰版 "},
    )
    assert response.status_code == 200, response.text

    order = _order(client, auth_headers, order_id)
    assert order["items"][0]["sku_id"] == "DIGI-EAR-002"
    assert order["items"][0]["sku_spec"] == TARGET_SPEC


def test_merchant_accept_rejects_price_difference(client, auth_headers):
    order_id = _create_unshipped_order(price="399.00")
    ticket_id = _create_ticket(
        client, auth_headers, order_id,
        description="颜色买错了，商品还没发出，想换成晨曦蓝，麻烦换货。",
    )
    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["target_spec"] == "晨曦蓝 / 旗舰版"
    confirmation_id = payload["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_spec": "晨曦蓝 / 旗舰版"},
    )
    assert response.status_code == 409, response.text
    assert "同价" in response.json()["detail"]

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "waiting_merchant"
    assert payload["merchant_confirmation"]["status"] == "pending"
    order = _order(client, auth_headers, order_id)
    assert order["items"][0]["sku_spec"] == "曜石黑 / 旗舰版"


def test_merchant_reject_ends_after_sale_with_reason(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id)
    confirmation_id = _ticket(client, auth_headers, ticket_id)["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/reject",
        headers=auth_headers["merchant"],
        json={"note": "该颜色暂时缺货"},
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "rejected"

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "rejected"
    assert "该颜色暂时缺货" in payload["ai_reply"]
    assert payload["merchant_confirmation"]["merchant_note"] == "该颜色暂时缺货"
    assert _order(client, auth_headers, order_id)["after_sale_status"] == "rejected"


def test_buyer_cancel_while_waiting_merchant_cancels_confirmation(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id)
    confirmation_id = _ticket(client, auth_headers, ticket_id)["merchant_confirmation"]["id"]

    response = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/cancel",
        headers=auth_headers["consumer"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "cancelled"

    items = _merchant_confirmations(client, auth_headers)
    match = next(item for item in items if item["id"] == confirmation_id)
    assert match["status"] == "cancelled"
    assert _order(client, auth_headers, order_id)["after_sale_status"] == "none"


def test_expired_confirmation_auto_rejects_with_guidance(client, auth_headers):
    order_id = _create_unshipped_order()
    ticket_id = _create_ticket(client, auth_headers, order_id)
    confirmation_id = _ticket(client, auth_headers, ticket_id)["merchant_confirmation"]["id"]

    db = SessionLocal()
    try:
        confirmation = db.get(MerchantConfirmation, confirmation_id)
        confirmation.expires_at = datetime.now() - timedelta(hours=1)
        db.commit()
    finally:
        db.close()

    items = _merchant_confirmations(client, auth_headers)
    match = next(item for item in items if item["id"] == confirmation_id)
    assert match["status"] == "expired"

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "rejected"
    assert payload["escalation_reason"] is None
    assert "超时" in payload["ai_reply"]
    assert _order(client, auth_headers, order_id)["after_sale_status"] == "rejected"

    response = client.post(
        f"/api/v1/merchant/confirmations/{confirmation_id}/accept",
        headers=auth_headers["merchant"],
        json={"accepted_spec": "米白色"},
    )
    assert response.status_code == 409, response.text
