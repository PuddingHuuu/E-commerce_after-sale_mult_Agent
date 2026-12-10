from types import SimpleNamespace

from app.db.session import SessionLocal
from app.product_ops import (
    get_after_sale_profile,
    get_product_by_id,
    get_product_by_sku,
    get_products_for_order_items,
    list_categories,
    resolve_for_order_item,
    search_products,
)
from tests.data_counts import PRODUCT_COUNT


def test_product_lookup_and_categories(client):
    db = SessionLocal()
    try:
        product = get_product_by_id(db, 1001)
        assert product is not None
        assert product.name == "无线降噪耳机"
        assert product.category == "数码"
        assert product.warranty_months == 12
        assert product.skus[0].sku_id == "DIGI-EAR-001"

        by_sku = get_product_by_sku(db, "DIGI-EAR-001")
        assert by_sku is not None
        assert by_sku.product_id == 1001
        assert by_sku.matched_sku_id == "DIGI-EAR-001"

        resolved = resolve_for_order_item(
            db, product_id=1001, sku_id="DIGI-EAR-001"
        )
        assert resolved is not None
        assert resolved.matched_sku_id == "DIGI-EAR-001"

        categories = list_categories(db)
        assert len(categories) == 7
        assert sum(item["product_count"] for item in categories) == PRODUCT_COUNT
    finally:
        db.close()


def test_search_products(client):
    db = SessionLocal()
    try:
        by_keyword = search_products(db, keyword="耳机")
        assert any(item.product_id == 1001 for item in by_keyword)

        food = search_products(db, category="食品")
        assert len(food) == 4
        assert all(item.category == "食品" for item in food)
        assert all(item.is_special_category for item in food)

        special = search_products(db, special_only=True)
        assert len(special) == 4

        limited = search_products(db, limit=3)
        assert len(limited) == 3
    finally:
        db.close()


def test_after_sale_profile(client):
    db = SessionLocal()
    try:
        digital = get_after_sale_profile(db, product_id=1001)
        assert digital is not None
        assert digital["category"] == "数码"
        assert digital["warranty_months"] == 12
        assert digital["is_special_category"] is False

        food = get_after_sale_profile(db, sku_id="FOOD-MILK-001")
        assert food is not None
        assert food["product_id"] == 5003
        assert food["category"] == "食品"
        assert food["warranty_months"] == 0
        assert food["is_special_category"] is True

        assert get_after_sale_profile(db, product_id=999999) is None
    finally:
        db.close()


def test_products_for_order_items(client):
    db = SessionLocal()
    try:
        items = [
            SimpleNamespace(product_id=1001, sku_id="DIGI-EAR-001"),
            SimpleNamespace(product_id=5003, sku_id="FOOD-MILK-001"),
        ]
        products = get_products_for_order_items(db, items)
        assert {item.product_id for item in products} == {1001, 5003}

        fallback = get_products_for_order_items(
            db, [SimpleNamespace(product_id=None, sku_id="DIGI-EAR-001")]
        )
        assert [item.product_id for item in fallback] == [1001]
    finally:
        db.close()
