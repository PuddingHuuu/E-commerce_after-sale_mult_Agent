"""从种子文件派生测试中使用的数据量，避免硬编码。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

_ORDERS = json.loads((ROOT / "database" / "orders_seed_data.json").read_text(encoding="utf-8"))
_TESTSET_ORDERS = json.loads(
    (ROOT / "database" / "testset_orders_seed.json").read_text(encoding="utf-8")
)
_PRODUCTS = json.loads((ROOT / "database" / "products_seed.json").read_text(encoding="utf-8"))

ORDER_COUNT = len(_ORDERS["orders"]) + len(_TESTSET_ORDERS["orders"])
ORDER_ITEM_COUNT = sum(len(order["items"]) for order in _ORDERS["orders"]) + sum(
    len(order["items"]) for order in _TESTSET_ORDERS["orders"]
)
PRODUCT_COUNT = len(_PRODUCTS["products"])
SKU_COUNT = sum(len(product["skus"]) for product in _PRODUCTS["products"])

# 知识库 policy_ref 数量由知识库内容决定，单独固定断言，提醒同步 catalog
POLICY_REF_COUNT = 37
