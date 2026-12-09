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


def test_langgraph_reject_uses_knowledge_and_writes_order(
    client, auth_headers, recent_order_id
):
    ticket_id = _create_ticket(
        client,
        auth_headers,
        recent_order_id,
        "这个订单有点问题，帮我看看怎么处理比较好。",
        "帮我看看",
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
    assert result["knowledge"]["script_id"] == "SCR-REJ-VAGUE-001"
    assert result["knowledge"]["compensation_rule_id"] is None

    order = client.get(
        f"/api/v1/platform/orders/{recent_order_id}",
        headers=auth_headers["platform"],
    )
    assert order.json()["after_sale_status"] == "rejected"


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
