import json
from pathlib import Path

from sqlalchemy import func, select

from app.db.seed import seed_demo_data
from app.db.session import SessionLocal
from app.models import Order
from app.testset import service as testset_service
from app.testset.evaluator import list_cases

ROOT = Path(__file__).resolve().parents[1]


def _seed_data():
    products = {
        product["id"]: product
        for product in json.loads(
            (ROOT / "database" / "products_seed.json").read_text(encoding="utf-8")
        )["products"]
    }
    orders = {
        order["order_no"]: order
        for order in json.loads(
            (ROOT / "database" / "testset_orders_seed.json").read_text(encoding="utf-8")
        )["orders"]
    }
    return products, orders


def test_cases_use_three_categories_and_matching_fixture_orders():
    products, orders = _seed_data()
    cases = list_cases()
    assert len(cases) == 107
    for case in cases:
        items = case.get("items")
        assert items, f"{case['id']} 缺少明确商品 items"
        fixture_no = case.get("fixture_order_no")
        assert fixture_no in orders, f"{case['id']} 缺少有效 fixture_order_no"
        fixture = orders[fixture_no]
        fixture_pids = {int(item["product_id"]) for item in fixture["items"]}
        case_pids = set()
        for item in items:
            pid = int(item["product_id"])
            case_pids.add(pid)
            product = products[pid]
            assert item["category"] in {"数码", "服饰", "食品"}
            assert product["category"] == item["category"]
            assert product["name"] == item["product_name"]
            assert any(sku["sku_id"] == item["sku_id"] for sku in product["skus"])
        assert case_pids == fixture_pids, f"{case['id']} 与测试订单商品不一致"
        if case["id"] == "T041":
            assert case["category"] == "服饰"
            assert items[0]["product_name"] == "纯棉短袖T恤"
            assert fixture["items"][0]["product_name"] == "纯棉短袖T恤"


def test_sandbox_cases_link_real_orders_and_expected_types(client):
    cases = {case["id"]: case for case in list_cases()}

    t041 = testset_service._execute_case(
        "sandbox", cases["T041"], testset_service.datetime.now()
    )
    assert t041["passed"] is True, t041.get("extra_json", {}).get("checks")
    assert t041["ticket_type"] == "return_refund"
    extra = t041["extra_json"]
    assert extra["order"]["order_no"] == cases["T041"]["fixture_order_no"]
    assert [item["product_name"] for item in extra["order"]["items"]] == ["纯棉短袖T恤"]

    mixed = testset_service._execute_case(
        "sandbox", cases["T063"], testset_service.datetime.now()
    )
    assert mixed["passed"] is True, mixed.get("extra_json", {}).get("checks")
    assert mixed["ticket_type"] == "exchange"
    mixed_items = {
        item["product_name"] for item in mixed["extra_json"]["order"]["items"]
    }
    assert mixed_items == {"精品挂耳咖啡", "27 英寸 2K 显示器"}

    special = testset_service._execute_case(
        "sandbox", cases["T046"], testset_service.datetime.now()
    )
    assert special["passed"] is True, special.get("extra_json", {}).get("checks")
    assert special["ticket_type"] == "reject"
    assert special["extra_json"]["order"]["items"][0]["product_name"] == "每日坚果礼盒"


def test_main_db_testset_orders_seed_is_idempotent(client):
    _, orders = _seed_data()
    db = SessionLocal()
    try:
        first = db.scalar(
            select(func.count()).select_from(Order).where(Order.order_source == "testset")
        )
        assert first == len(orders)
        seed_demo_data(db)
        second = db.scalar(
            select(func.count()).select_from(Order).where(Order.order_source == "testset")
        )
        assert second == len(orders)
    finally:
        db.close()
