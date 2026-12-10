---
doc_type: product_category
category: 食品
source_table: products
version: 1.0
effective_date: 2026-12-08
---

# 食品类商品

> 价格、规格、保修期以 `products` / `product_skus` 数据库表为准；
> 本文件提供类目售后说明和商品描述，供 AI 语义检索使用。

## 类目售后说明

食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。

**通用规则**

- 7 天无理由从签收日起算，商品需保持完好、不影响二次销售。
- 质量问题按签收时间和保修期判定换货、退货退款或维修。
- 是否特殊类目：是。

## 商品清单

| product_id | 商品 | SKU | 规格 | 参考价 | 保修月数 |
| --- | --- | --- | --- | --- | --- |
| 5001 | 每日坚果礼盒 | FOOD-NUTS-001 | 30 袋装 | 129.00 | 0 |
| 5001 | 每日坚果礼盒 | FOOD-NUTS-002 | 30 袋装 / 混合坚果 | 129.00 | 0 |
| 5001 | 每日坚果礼盒 | FOOD-NUTS-003 | 30 袋装 / 每日坚果 | 129.00 | 0 |
| 5002 | 精品挂耳咖啡 | FOOD-COFFEE-001 | 20 包 / 中度烘焙 | 79.00 | 0 |
| 5002 | 精品挂耳咖啡 | FOOD-COFFEE-002 | 20 包 / 浅度烘焙 | 79.00 | 0 |
| 5002 | 精品挂耳咖啡 | FOOD-COFFEE-003 | 20 包 / 深度烘焙 | 79.00 | 0 |
| 5003 | 全脂纯牛奶 | FOOD-MILK-001 | 250ml × 24 盒 | 89.00 | 0 |
| 5003 | 全脂纯牛奶 | FOOD-MILK-002 | 250ml × 12 盒 | 89.00 | 0 |
| 5003 | 全脂纯牛奶 | FOOD-MILK-003 | 250ml × 24 盒 / 低脂 | 89.00 | 0 |
| 5004 | 乳清蛋白粉 | FOOD-PROTEIN-001 | 香草味 / 1kg | 259.00 | 0 |
| 5004 | 乳清蛋白粉 | FOOD-PROTEIN-002 | 巧克力味 / 1kg | 259.00 | 0 |
| 5004 | 乳清蛋白粉 | FOOD-PROTEIN-003 | 香草味 / 2kg | 259.00 | 0 |

## 商品说明

### 5001 每日坚果礼盒

- doc_type: product
- product_id: 5001
- sku_id: FOOD-NUTS-001
- category: 食品
- spec: 30 袋装
- available_specs: 30 袋装；30 袋装 / 混合坚果；30 袋装 / 每日坚果
- price: 129.00
- warranty_months: 0
- is_special_category: true
- price_tier: 中端

**商品描述**：每日坚果礼盒，规格：30 袋装。食品类商品。

**可选规格**：
- FOOD-NUTS-001 30 袋装 · 129.00
- FOOD-NUTS-002 30 袋装 / 混合坚果 · 129.00
- FOOD-NUTS-003 30 袋装 / 每日坚果 · 129.00

**售后提示**：食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。

### 5002 精品挂耳咖啡

- doc_type: product
- product_id: 5002
- sku_id: FOOD-COFFEE-001
- category: 食品
- spec: 20 包 / 中度烘焙
- available_specs: 20 包 / 中度烘焙；20 包 / 浅度烘焙；20 包 / 深度烘焙
- price: 79.00
- warranty_months: 0
- is_special_category: true
- price_tier: 入门

**商品描述**：精品挂耳咖啡，规格：20 包 / 中度烘焙。食品类商品。

**可选规格**：
- FOOD-COFFEE-001 20 包 / 中度烘焙 · 79.00
- FOOD-COFFEE-002 20 包 / 浅度烘焙 · 79.00
- FOOD-COFFEE-003 20 包 / 深度烘焙 · 79.00

**售后提示**：食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。

### 5003 全脂纯牛奶

- doc_type: product
- product_id: 5003
- sku_id: FOOD-MILK-001
- category: 食品
- spec: 250ml × 24 盒
- available_specs: 250ml × 24 盒；250ml × 12 盒；250ml × 24 盒 / 低脂
- price: 89.00
- warranty_months: 0
- is_special_category: true
- price_tier: 入门

**商品描述**：全脂纯牛奶，规格：250ml × 24 盒。食品类商品。

**可选规格**：
- FOOD-MILK-001 250ml × 24 盒 · 89.00
- FOOD-MILK-002 250ml × 12 盒 · 89.00
- FOOD-MILK-003 250ml × 24 盒 / 低脂 · 89.00

**售后提示**：食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。

### 5004 乳清蛋白粉

- doc_type: product
- product_id: 5004
- sku_id: FOOD-PROTEIN-001
- category: 食品
- spec: 香草味 / 1kg
- available_specs: 香草味 / 1kg；巧克力味 / 1kg；香草味 / 2kg
- price: 259.00
- warranty_months: 0
- is_special_category: true
- price_tier: 中端

**商品描述**：乳清蛋白粉，规格：香草味 / 1kg。食品类商品。

**可选规格**：
- FOOD-PROTEIN-001 香草味 / 1kg · 259.00
- FOOD-PROTEIN-002 巧克力味 / 1kg · 259.00
- FOOD-PROTEIN-003 香草味 / 2kg · 259.00

**售后提示**：食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。
