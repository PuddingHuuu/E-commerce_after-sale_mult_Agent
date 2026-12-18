from datetime import datetime, timedelta

from app.agents.comfort import build_comfort_options, build_comfort_reply
from app.knowledge import get_retriever


def _snapshot(
    *,
    shipping_status: str = "delivered",
    order_status: str = "completed",
    payment_status: str = "paid",
    days_ago: int = 2,
    product_name: str = "演示商品",
    paid_amount: str = "120.00",
) -> dict:
    received_at = (datetime.now() - timedelta(days=days_ago)).isoformat() if shipping_status == "delivered" else None
    return {
        "order_status": order_status,
        "payment_status": payment_status,
        "shipping_status": shipping_status,
        "paid_amount": paid_amount,
        "received_at": received_at,
        "shipped_at": None,
        "updated_at": datetime.now().isoformat(),
        "items": [
            {
                "id": 1,
                "product_id": 1,
                "sku_id": "SKU-1",
                "product_name": product_name,
                "sku_spec": "默认",
                "unit_price": paid_amount,
                "pay_amount": paid_amount,
                "quantity": 1,
                "refund_quantity": 0,
                "refund_amount": "0.00",
                "selected": True,
                "selected_quantity": 1,
            }
        ],
        "all_items": [],
    }


def test_comfort_options_include_7_day_only_when_eligible():
    eligible = build_comfort_options(_snapshot(days_ago=2), [])
    assert any("7 天无理由" in option for option in eligible)
    assert any("转人工客服" in option for option in eligible)

    special = build_comfort_options(
        _snapshot(days_ago=2),
        [{"product_id": 1, "name": "演示食品", "category": "食品", "warranty_months": 0}],
    )
    assert not any("7 天无理由" in option for option in special)
    assert any("质量问题" in option for option in special)

    over_7_days = build_comfort_options(_snapshot(days_ago=10), [])
    assert not any("7 天无理由" in option for option in over_7_days)
    assert any("质量问题" in option for option in over_7_days)

    unshipped = build_comfort_options(
        _snapshot(shipping_status="unshipped", order_status="pending_shipment"),
        [],
    )
    assert any("取消订单并退款" in option for option in unshipped)


def test_comfort_reply_uses_knowledge_fragments_for_service_complaint():
    comfort_scripts = get_retriever().get_comfort_scripts()
    result = build_comfort_reply(
        description="你们客服态度太差了",
        snapshot=_snapshot(days_ago=2),
        products=[{"product_id": 1, "name": "演示商品", "category": "数码"}],
        emotion="angry",
        knowledge={"comfort_scripts": comfort_scripts},
    )
    reply = result["reply"]
    assert "非常抱歉" in reply
    assert "平台客服" in reply
    assert "7 天无理由" in reply
    assert "转人工客服" in reply
    assert result["target"] == "service"
    assert result["options"]
    for phrase in ("保证", "百分百", "额外赔偿", "已为您退款", "已取消订单"):
        assert phrase not in reply


def test_comfort_reply_merchant_target():
    result = build_comfort_reply(
        description="这个商家太敷衍了，什么态度",
        snapshot=_snapshot(days_ago=2),
        products=[],
        emotion="calm",
        knowledge={"comfort_scripts": get_retriever().get_comfort_scripts()},
    )
    assert result["target"] == "merchant"
    assert "入驻商家" in result["reply"]
    assert "入驻商家" in result["reply"]
