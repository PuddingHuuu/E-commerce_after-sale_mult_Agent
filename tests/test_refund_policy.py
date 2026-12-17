from datetime import datetime
from decimal import Decimal
from types import SimpleNamespace

from app.core.config import settings
from app.order_ops.refund_policy import (
    evaluate_unshipped_refund_approval,
    is_paid_unshipped,
    validate_refund_scope,
)


class _NoConflictSession:
    """策略单测：没有其他工单/商家确认/执行单。"""

    def scalar(self, _statement):
        return None


def _order(
    *,
    paid_amount: str = "200.00",
    refund_amount: str = "0.00",
    order_status: str = "pending_shipment",
    payment_status: str = "paid",
    shipping_status: str = "unshipped",
    items: list | None = None,
):
    if items is None:
        items = [
            SimpleNamespace(
                id=11,
                quantity=1,
                refund_quantity=0,
                pay_amount=Decimal("200.00"),
                refund_amount=Decimal("0.00"),
            )
        ]
    return SimpleNamespace(
        id=1,
        order_status=order_status,
        payment_status=payment_status,
        shipping_status=shipping_status,
        paid_amount=Decimal(paid_amount),
        refund_amount=Decimal(refund_amount),
        shipped_at=None,
        received_at=None,
        tracking_no=None,
        items=items,
    )


def _ticket(snapshot_shipping: str = "unshipped"):
    return SimpleNamespace(
        id=99,
        ai_result_json={"order_snapshot": {"shipping_status": snapshot_shipping}},
    )


def test_is_paid_unshipped_requires_current_state_and_no_shipment_time():
    order = _order()
    assert is_paid_unshipped(order) is True

    # 提前生成的物流单号不单独视为发货证据。
    order.tracking_no = "SF-001"
    assert is_paid_unshipped(order) is True

    order = _order()
    order.shipped_at = datetime.now()
    assert is_paid_unshipped(order) is False

    order = _order(payment_status="refunding")
    assert is_paid_unshipped(order) is False


def test_validate_refund_scope_full_and_partial():
    full_order = _order()
    assert validate_refund_scope(full_order, None, Decimal("200.00")) is None
    assert validate_refund_scope(full_order, None, Decimal("200.01")) is not None
    assert validate_refund_scope(full_order, None, Decimal("0.00")) is not None

    items = [
        SimpleNamespace(
            id=11,
            quantity=1,
            refund_quantity=0,
            pay_amount=Decimal("120.00"),
            refund_amount=Decimal("20.00"),
        ),
        SimpleNamespace(
            id=12,
            quantity=1,
            refund_quantity=0,
            pay_amount=Decimal("80.00"),
            refund_amount=Decimal("0.00"),
        ),
    ]
    partial_order = _order(paid_amount="200.00", items=items)
    assert validate_refund_scope(partial_order, [11], Decimal("100.00")) is None
    assert validate_refund_scope(partial_order, [11], Decimal("100.01")) is not None
    assert validate_refund_scope(partial_order, [11], Decimal("0.00")) is not None


def test_evaluate_unshipped_refund_allows_clean_order():
    approval = evaluate_unshipped_refund_approval(
        _NoConflictSession(),
        _ticket(),
        _order(),
        Decimal("200.00"),
        None,
    )
    assert approval.allow is True
    assert approval.policy == "unshipped_auto_approve"
    assert approval.blocked is False


def test_evaluate_unshipped_refund_blocks_state_change():
    order = _order(order_status="shipped", shipping_status="shipped")
    order.shipped_at = datetime.now()
    approval = evaluate_unshipped_refund_approval(
        _NoConflictSession(),
        _ticket("unshipped"),
        order,
        Decimal("200.00"),
        None,
    )
    assert approval.allow is False
    assert approval.policy == "state_changed"
    assert approval.blocked is True


def test_evaluate_unshipped_refund_keeps_ceiling_for_non_unshipped_snapshot():
    order = _order(order_status="shipped", shipping_status="shipped")
    order.shipped_at = datetime.now()
    approval = evaluate_unshipped_refund_approval(
        _NoConflictSession(),
        _ticket("delivered"),
        order,
        Decimal("200.00"),
        None,
    )
    assert approval.allow is False
    assert approval.policy == "amount_ceiling"
    assert approval.blocked is False


def test_evaluate_unshipped_refund_blocks_invalid_scope():
    approval = evaluate_unshipped_refund_approval(
        _NoConflictSession(),
        _ticket(),
        _order(),
        Decimal("300.00"),
        None,
    )
    assert approval.allow is False
    assert approval.policy == "scope_invalid"
    assert approval.blocked is True


def test_evaluate_unshipped_refund_falls_back_with_shipment_time():
    order = _order()
    order.shipped_at = datetime.now()
    approval = evaluate_unshipped_refund_approval(
        _NoConflictSession(),
        _ticket(),
        order,
        Decimal("200.00"),
        None,
    )
    assert approval.allow is False
    assert approval.policy == "shipment_evidence"
    assert approval.blocked is False


def test_evaluate_unshipped_refund_respects_feature_flag(monkeypatch):
    monkeypatch.setattr(settings, "auto_approve_unshipped_refund", False)
    approval = evaluate_unshipped_refund_approval(
        _NoConflictSession(),
        _ticket(),
        _order(),
        Decimal("200.00"),
        None,
    )
    assert approval.allow is False
    assert approval.policy == "disabled"
