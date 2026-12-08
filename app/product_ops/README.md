# 商品信息查询模块

内部只读模块，供 AI、工单流水线和后续接口层调用，**不暴露 HTTP 接口**。

## 数据来源

- `products`：商品类目、描述、保修月数、特殊类目、售后说明
- `product_skus`：SKU 编码、规格、参考价
- 种子数据：`database/products_seed.json`
- 建表与灌数：`database/products_seed.sql`

## 主要函数

| 函数 | 用途 |
| --- | --- |
| `get_product_by_id(db, product_id)` | 按商品 ID 查询 |
| `get_product_by_sku(db, sku_id)` | 按 SKU 查询 |
| `resolve_for_order_item(db, product_id=..., sku_id=...)` | 按订单明细字段解析商品 |
| `search_products(db, keyword=..., category=...)` | 关键词/类目检索 |
| `get_products_for_order_items(db, items)` | 给订单明细批量补商品信息 |
| `get_after_sale_profile(db, ...)` | 返回 AI 判定所需的售后画像 |
| `list_categories(db)` | 列出类目和商品数量 |

## AI 使用示例

```python
from app.product_ops import get_after_sale_profile

profile = get_after_sale_profile(db, product_id=5003, sku_id="FOOD-MILK-001")
# {
#   "product_id": 5003,
#   "name": "全脂纯牛奶",
#   "category": "食品",
#   "warranty_months": 0,
#   "is_special_category": True,
#   "after_sale_note": "食品类商品非质量问题不支持退换……"
# }
```

## 约定

- 只读，不修改商品数据，不提交事务
- 价格、规格、保修期以数据库为准
- 返回值带 `product_id` / `sku_id`，便于 AI 结果回链
- 后续向量检索商品描述时，应放在 `app/knowledge`，不要改本模块的精确查询职责
