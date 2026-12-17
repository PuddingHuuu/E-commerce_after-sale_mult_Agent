from app.agents.graph.verify import route_after_retry, verify_node


def test_verify_rejects_premature_execution_claim():
    state = {
        "classification": {"problem_type": "退换货申请", "need_human": False},
        "decision": {"ticket_type": "return_refund", "policy_ref": "7天无理由", "need_human": False},
        "knowledge": {"citations": {"policy_ref": "7天无理由"}},
        "ticket_result": {
            "reply": "已为您退款，款项将原路退回。",
            "resolution": "refunded",
            "citations": {"policy_ref": "7天无理由"},
        },
        "retry_count": 0,
    }
    result = verify_node(state)
    assert result["verify"]["passed"] is False
    assert any("方案确认阶段" in error for error in result["verify"]["errors"])
    assert result["verify"]["retry_allowed"] is True


def test_verify_allows_proposal_claim():
    state = {
        "classification": {"problem_type": "订单履约", "need_human": False},
        "decision": {"ticket_type": "cancel_order", "policy_ref": "未付款取消", "need_human": False},
        "knowledge": {"citations": {"policy_ref": "未付款取消"}},
        "ticket_result": {
            "reply": "可以为您取消订单，确认后订单将关闭，不会产生扣款。是否确认取消？",
            "resolution": "cancelled",
            "citations": {"policy_ref": "未付款取消"},
        },
        "retry_count": 0,
    }
    result = verify_node(state)
    assert result["verify"]["passed"] is True


def test_retry_routes_back_to_same_renderer():
    assert route_after_retry({"reply_mode": "gate"}) == "gate_reply"
    assert route_after_retry({"reply_mode": "agent"}) == "reply"
    assert route_after_retry({}) == "reply"
