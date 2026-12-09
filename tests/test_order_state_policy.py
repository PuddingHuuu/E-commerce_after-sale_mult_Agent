import pytest

from app.order_ops.state import (
    OrderPhase,
    derive_phase,
    evaluate_state_gate,
    validate_ticket_resolution,
    validate_transition,
)


def _snapshot(order_status: str, payment_status: str, shipping_status: str) -> dict:
    return {
        "order_status": order_status,
        "payment_status": payment_status,
        "shipping_status": shipping_status,
    }


@pytest.mark.parametrize(
    ("order_status", "payment_status", "shipping_status", "problem_type", "action", "verdict"),
    [
        ("pending_payment", "unpaid", "unshipped", "退换货申请", "退", "reject"),
        ("pending_payment", "unpaid", "unshipped", "质量问题", "换", "reject"),
        ("pending_payment", "unpaid", "unshipped", "订单履约", "取消", "allow"),
        ("pending_shipment", "paid", "unshipped", "质量问题", "换", "reject"),
        ("pending_shipment", "paid", "unshipped", "订单履约", "退", "allow"),
        ("shipped", "paid", "shipped", "质量问题", "换", "reject"),
        ("shipped", "paid", "shipped", "物流未收到", "无", "allow"),
        ("received", "paid", "delivered", "订单履约", "取消", "reject"),
        ("received", "paid", "delivered", "质量问题", "换", "allow"),
        ("completed", "paid", "delivered", "订单履约", "取消", "reject"),
        ("completed", "paid", "delivered", "退换货申请", "退", "reject"),
        ("completed", "paid", "delivered", "质量问题", "修", "allow"),
        ("refunding", "refunding", "delivered", "质量问题", "退", "reject"),
        ("cancelled", "closed", "unshipped", "订单履约", "取消", "reject"),
    ],
)
def test_state_gate_matrix(
    order_status, payment_status, shipping_status, problem_type, action, verdict
):
    result = evaluate_state_gate(
        _snapshot(order_status, payment_status, shipping_status),
        problem_type,
        action,
    )
    assert result.verdict == verdict


def test_state_gate_returns_allowed_ticket_types():
    result = evaluate_state_gate(
        _snapshot("pending_shipment", "paid", "unshipped"),
        "订单履约",
        "退",
    )
    assert result.verdict == "allow"
    assert "refund_only" in result.allowed_ticket_types
    assert "cancel_order" not in result.allowed_ticket_types


def test_phase_derivation():
    assert derive_phase("pending_payment", "unpaid", "unshipped") == OrderPhase.UNPAID
    assert derive_phase("pending_shipment", "paid", "unshipped") == OrderPhase.PAID_UNSHIPPED
    assert derive_phase("shipped", "paid", "shipped") == OrderPhase.IN_TRANSIT
    assert derive_phase("received", "paid", "delivered") == OrderPhase.SIGNED
    assert derive_phase("completed", "paid", "delivered") == OrderPhase.COMPLETED
    assert derive_phase("refunding", "refunding", "delivered") == OrderPhase.REFUNDING
    assert derive_phase("cancelled", "closed", "unshipped") == OrderPhase.CANCELLED


def test_transition_guards():
    assert validate_transition("pending_payment", "unpaid", "unshipped", "cancelled")[0]
    assert not validate_transition("pending_payment", "unpaid", "unshipped", "refunded")[0]
    assert validate_transition("pending_shipment", "paid", "unshipped", "refunded")[0]
    assert not validate_transition("pending_shipment", "paid", "unshipped", "exchanged")[0]
    assert validate_transition("received", "paid", "delivered", "exchanged")[0]
    assert validate_transition("completed", "paid", "delivered", "repaired")[0]
    assert not validate_transition("completed", "paid", "delivered", "cancelled")[0]
    assert validate_ticket_resolution("cancel_order", "cancelled")[0]
    assert not validate_ticket_resolution("cancel_order", "refunded")[0]
