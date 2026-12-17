from datetime import datetime, timedelta

from sqlalchemy import select

from app.db.session import SessionLocal
from app.models import Ticket, User
from app.order_ops import create_order


def _customer_id(db) -> int:
    customer_id = db.scalar(select(User.id).where(User.login_name == "13812345678"))
    assert customer_id is not None
    return customer_id


def _create_order(
    client,
    *,
    order_status: str = "shipped",
    payment_status: str = "paid",
    shipping_status: str = "shipped",
    received_at: datetime | None = None,
    product_id: int = 1001,
    sku_id: str = "DIGI-EAR-001",
    product_name: str = "无线降噪耳机",
    price: str = "399.00",
) -> int:
    db = SessionLocal()
    try:
        order = create_order(
            db,
            user_id=_customer_id(db),
            items=[
                {
                    "product_id": product_id,
                    "sku_id": sku_id,
                    "product_name": product_name,
                    "sku_spec": "默认规格",
                    "unit_price": price,
                    "quantity": 1,
                }
            ],
            receiver_name="林晓",
            receiver_phone="13812345678",
            receiver_address="演示收货地址",
            order_status=order_status,
            payment_status=payment_status,
            shipping_status=shipping_status,
            received_at=received_at,
            logistics_company="顺丰",
            tracking_no="SF123456789",
        )
        db.commit()
        return order.id
    finally:
        db.close()


def _create_ticket(client, auth_headers, order_id: int, description: str, expected: str | None = None) -> int:
    response = client.post(
        "/api/v1/buyer/tickets",
        headers=auth_headers["consumer"],
        json={
            "order_id": order_id,
            "description": description,
            "expected_resolution": expected,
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


def _choose(client, auth_headers, ticket_id: int, option_key: str):
    return client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/choose-action",
        headers=auth_headers["consumer"],
        json={"option_key": option_key},
    )


def _confirm(client, auth_headers, ticket_id: int):
    return client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/confirm-action",
        headers=auth_headers["consumer"],
    )


def _set_selected_expiry(ticket_id: int, value: str) -> None:
    db = SessionLocal()
    try:
        ticket = db.get(Ticket, ticket_id)
        data = dict(ticket.ai_result_json or {})
        selected = dict(data.get("selected_action") or {})
        selected["expires_at"] = value
        data["selected_action"] = selected
        ticket.ai_result_json = data
        db.commit()
    finally:
        db.close()


def _merchant_returns(client, auth_headers) -> list[dict]:
    response = client.get("/api/v1/merchant/return-executions", headers=auth_headers["merchant"])
    assert response.status_code == 200, response.text
    return response.json()


def _platform_order(client, auth_headers, order_id: int) -> dict:
    response = client.get(
        f"/api/v1/platform/orders/{order_id}",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200, response.text
    return response.json()


def _set_proposal_expiry(ticket_id: int, value: str) -> None:
    db = SessionLocal()
    try:
        ticket = db.get(Ticket, ticket_id)
        data = dict(ticket.ai_result_json or {})
        proposal = dict(data.get("proposed_actions") or {})
        proposal["expires_at"] = value
        data["proposed_actions"] = proposal
        ticket.ai_result_json = data
        db.commit()
    finally:
        db.close()


def _remove_proposal_expiry_and_age_ticket(ticket_id: int) -> None:
    db = SessionLocal()
    try:
        ticket = db.get(Ticket, ticket_id)
        data = dict(ticket.ai_result_json or {})
        proposal = dict(data.get("proposed_actions") or {})
        proposal.pop("expires_at", None)
        data["proposed_actions"] = proposal
        ticket.ai_result_json = data
        ticket.updated_at = datetime.now() - timedelta(hours=2)
        db.commit()
    finally:
        db.close()


def test_in_transit_return_choice_and_merchant_refund(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "awaiting_feedback"
    proposal = payload["ai_result_json"]["proposed_actions"]
    option_keys = {item["key"] for item in proposal["options"]}
    assert {"intercept_return_refund", "wait_until_signed", "transfer_human"} <= option_keys
    assert proposal["status"] == "pending"
    assert proposal["expires_at"]

    # 旧确认接口不能绕过方案选择
    blocked = client.post(
        f"/api/v1/buyer/tickets/{ticket_id}/feedback",
        headers=auth_headers["consumer"],
        json={"satisfied": True},
    )
    assert blocked.status_code == 409

    chosen = _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    assert chosen.status_code == 200, chosen.text
    chosen_payload = chosen.json()["ticket"]
    assert chosen_payload["status"] == "awaiting_feedback"
    selected = chosen_payload["ai_result_json"]["selected_action"]
    assert selected["status"] == "pending_confirmation"
    preview = selected["preview"]
    assert preview["order_no"]
    assert preview["items"]
    assert preview["planned_refund_amount"] == "399.00"
    assert preview["steps"]
    assert preview["warnings"]
    assert preview["expires_at"]
    assert chosen_payload["execution"] is None

    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200, confirmed.text
    chosen_payload = confirmed.json()["ticket"]
    assert chosen_payload["status"] == "executing"
    assert chosen_payload["execution"]["execution_type"] == "in_transit_refund"
    assert chosen_payload["execution"]["status"] == "awaiting_intercept"
    assert chosen_payload["ai_result_json"]["selected_action"]["status"] == "confirmed"

    returns = _merchant_returns(client, auth_headers)
    item = next(row for row in returns if row["ticket_id"] == ticket_id)
    assert item["status"] == "awaiting_intercept"
    assert item["order_no"]

    intercepted = client.post(
        f"/api/v1/merchant/return-executions/{item['id']}/intercept",
        headers=auth_headers["merchant"],
        json={"success": True, "note": "已通知快递拦截"},
    )
    assert intercepted.status_code == 200, intercepted.text
    assert intercepted.json()["status"] == "return_in_transit"

    received = client.post(
        f"/api/v1/merchant/return-executions/{item['id']}/confirm-receipt",
        headers=auth_headers["merchant"],
        json={"received": True, "note": "已收到退回商品"},
    )
    assert received.status_code == 200, received.text
    assert received.json()["status"] == "completed"

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "refunded"
    order = _platform_order(client, auth_headers, order_id)
    assert order["payment_status"] == "refunded"
    assert order["after_sale_status"] == "completed"
    assert order["refund_amount"] == "399.00"
    actions = [entry["action"] for entry in payload["execution"]["audit_history"]]
    assert {"request_intercept", "merchant_intercept_success", "confirm_receipt", "refund_order"} <= set(actions)


def test_intercept_failure_prompts_refusal_then_refund(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    _confirm(client, auth_headers, ticket_id)
    item = next(row for row in _merchant_returns(client, auth_headers) if row["ticket_id"] == ticket_id)

    failed = client.post(
        f"/api/v1/merchant/return-executions/{item['id']}/intercept",
        headers=auth_headers["merchant"],
        json={"success": False, "note": "快递已派送，无法拦截"},
    )
    assert failed.status_code == 200, failed.text
    assert failed.json()["status"] == "intercept_failed"

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "executing"
    assert payload["execution"]["status"] == "intercept_failed"
    assert "拒收" in payload["execution"]["failed_reason"]

    received = client.post(
        f"/api/v1/merchant/return-executions/{item['id']}/confirm-receipt",
        headers=auth_headers["merchant"],
        json={"received": True, "note": "买家拒收后已退回"},
    )
    assert received.status_code == 200, received.text
    assert _ticket(client, auth_headers, ticket_id)["status"] == "resolved"


def test_guidance_option_closes_ticket(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    chosen = _choose(client, auth_headers, ticket_id, "wait_until_signed")
    assert chosen.json()["ticket"]["status"] == "awaiting_feedback"
    assert chosen.json()["ticket"]["ai_result_json"]["selected_action"]["status"] == "pending_confirmation"

    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200, confirmed.text
    payload = confirmed.json()["ticket"]
    assert payload["status"] == "resolved"
    assert payload["resolution"] == "closed"
    assert payload["execution"] is None


def test_human_option_transfers_to_platform(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    chosen = _choose(client, auth_headers, ticket_id, "transfer_human")
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["ticket"]["status"] == "awaiting_feedback"
    assert chosen.json()["ticket"]["ai_result_json"]["selected_action"]["status"] == "pending_confirmation"

    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["conversation_id"]
    assert confirmed.json()["ticket"]["status"] in {"waiting_human", "human_processing"}


def test_choice_confirm_and_reselect(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")

    no_selection = _confirm(client, auth_headers, ticket_id)
    assert no_selection.status_code == 409

    invalid = _choose(client, auth_headers, ticket_id, "not-exists")
    assert invalid.status_code == 400

    first = _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    assert first.status_code == 200
    assert first.json()["ticket"]["status"] == "awaiting_feedback"
    assert first.json()["ticket"]["ai_result_json"]["selected_action"]["key"] == "intercept_return_refund"

    reselected = _choose(client, auth_headers, ticket_id, "wait_until_signed")
    assert reselected.status_code == 200
    assert reselected.json()["ticket"]["ai_result_json"]["selected_action"]["key"] == "wait_until_signed"

    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200
    assert confirmed.json()["ticket"]["status"] == "resolved"

    after_confirm = _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    assert after_confirm.status_code == 409
    repeated = _confirm(client, auth_headers, ticket_id)
    assert repeated.status_code == 200
    assert repeated.json()["ticket"]["status"] == "resolved"


def test_unpaid_cancel_alternative_executes_directly(client, auth_headers):
    order_id = _create_order(
        client,
        order_status="pending_payment",
        payment_status="unpaid",
        shipping_status="unshipped",
    )
    ticket_id = _create_ticket(client, auth_headers, order_id, "还没付款，我要退款处理。", "退款")
    payload = _ticket(client, auth_headers, ticket_id)
    keys = {item["key"] for item in payload["ai_result_json"]["proposed_actions"]["options"]}
    assert "cancel_unpaid_order" in keys

    chosen = _choose(client, auth_headers, ticket_id, "cancel_unpaid_order")
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["ticket"]["status"] == "awaiting_feedback"
    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["ticket"]["status"] == "resolved"
    order = _platform_order(client, auth_headers, order_id)
    assert order["order_status"] == "cancelled"
    assert order["payment_status"] == "closed"
    assert order["refund_amount"] == "0.00"


def test_unshipped_quality_cancel_refund_alternative(client, auth_headers):
    order_id = _create_order(
        client,
        order_status="pending_shipment",
        payment_status="paid",
        shipping_status="unshipped",
        price="368.00",
    )
    ticket_id = _create_ticket(client, auth_headers, order_id, "商品坏了，想换货处理。", "换货")
    payload = _ticket(client, auth_headers, ticket_id)
    keys = {item["key"] for item in payload["ai_result_json"]["proposed_actions"]["options"]}
    assert "cancel_unshipped_refund" in keys
    knowledge = payload["ai_result_json"]["knowledge"]
    assert knowledge["script_id"] == "SCR-GATE-ALTERNATIVE-001"
    assert knowledge["policy"]["policy_ref"] == "未发货退款"
    assert knowledge["citations"]["policy_ref"] == "未发货退款"
    option_policy_refs = knowledge["citations"]["option_policy_refs"]
    assert "15天质量问题换货" in option_policy_refs
    assert "订单状态不允许" in option_policy_refs

    chosen = _choose(client, auth_headers, ticket_id, "cancel_unshipped_refund")
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["ticket"]["status"] == "awaiting_feedback"
    preview = chosen.json()["ticket"]["ai_result_json"]["selected_action"]["preview"]
    assert preview["planned_refund_amount"] == "368.00"
    assert any("无需人工审核" in warning for warning in preview["warnings"])

    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200, confirmed.text
    assert confirmed.json()["ticket"]["status"] == "resolved"
    order = _platform_order(client, auth_headers, order_id)
    assert order["order_status"] == "cancelled"
    assert order["payment_status"] == "refunded"
    assert order["refund_amount"] == "368.00"
    assert order["after_sale_status"] == "completed"


def test_signed_cancel_alternative_creates_return_execution(client, auth_headers):
    order_id = _create_order(
        client,
        order_status="received",
        payment_status="paid",
        shipping_status="delivered",
        received_at=datetime.now() - timedelta(days=2),
    )
    ticket_id = _create_ticket(client, auth_headers, order_id, "不想要了，取消订单。", "取消订单")
    payload = _ticket(client, auth_headers, ticket_id)
    keys = {item["key"] for item in payload["ai_result_json"]["proposed_actions"]["options"]}
    assert "seven_day_return" in keys

    chosen = _choose(client, auth_headers, ticket_id, "seven_day_return")
    assert chosen.status_code == 200, chosen.text
    assert chosen.json()["ticket"]["status"] == "awaiting_feedback"
    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 200, confirmed.text
    ticket = confirmed.json()["ticket"]
    assert ticket["status"] == "executing"
    assert ticket["ticket_type"] == "return_refund"
    assert ticket["execution"]["status"] == "awaiting_return"


def test_special_category_in_transit_can_request_intercept(client, auth_headers):
    order_id = _create_order(
        client,
        product_id=5002,
        sku_id="FOOD-COFFEE-001",
        product_name="精品挂耳咖啡",
        price="79.00",
    )
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    keys = {
        item["key"]
        for item in _ticket(client, auth_headers, ticket_id)["ai_result_json"]["proposed_actions"]["options"]
    }
    assert "intercept_return_refund" in keys


def test_expired_proposal_auto_closes_ticket(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    _set_proposal_expiry(ticket_id, (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds"))

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "closed"
    assert payload["resolution"] == "closed"
    assert "自动关闭" in payload["ai_reply"]
    assert payload["ai_result_json"]["proposed_actions"]["status"] == "expired"
    assert payload["ai_result_json"].get("proposal_expired_at")

    order = _platform_order(client, auth_headers, order_id)
    assert order["refund_amount"] == "0.00"
    assert order["after_sale_status"] == "none"

    chosen = _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    assert chosen.status_code == 409
    assert "超时" in chosen.json()["detail"]


def test_pending_selection_times_out_before_confirm(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    _set_selected_expiry(ticket_id, (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds"))

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "closed"
    assert payload["ai_result_json"]["selected_action"]["status"] == "expired"
    assert "确认" in payload["ai_reply"]

    confirmed = _confirm(client, auth_headers, ticket_id)
    assert confirmed.status_code == 409
    assert "超时" in confirmed.json()["detail"]


def test_confirmed_selection_is_not_closed_by_expiry(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    _choose(client, auth_headers, ticket_id, "intercept_return_refund")
    _confirm(client, auth_headers, ticket_id)
    _set_selected_expiry(ticket_id, (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds"))

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "executing"


def test_missing_expiry_uses_ticket_updated_at(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    _remove_proposal_expiry_and_age_ticket(ticket_id)

    payload = _ticket(client, auth_headers, ticket_id)
    assert payload["status"] == "closed"
    assert "自动关闭" in payload["ai_reply"]


def test_platform_ticket_read_also_expires_proposal(client, auth_headers):
    order_id = _create_order(client)
    ticket_id = _create_ticket(client, auth_headers, order_id, "不要了，退货退货的。", "退货")
    _set_proposal_expiry(ticket_id, (datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds"))

    response = client.get(
        f"/api/v1/platform/tickets/{ticket_id}",
        headers=auth_headers["platform"],
    )
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "closed"


def test_merchant_return_endpoints_require_merchant(client, auth_headers):
    consumer = client.get("/api/v1/merchant/return-executions", headers=auth_headers["consumer"])
    assert consumer.status_code == 403
    platform = client.get("/api/v1/merchant/return-executions", headers=auth_headers["platform"])
    assert platform.status_code == 403
