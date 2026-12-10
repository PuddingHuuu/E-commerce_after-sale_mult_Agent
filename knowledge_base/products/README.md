---
doc_type: product_docs
version: 1.0
effective_date: 2026-12-08
---

# 商品知识文档

本目录按类目维护商品描述与售后提示，供 AI 语义检索使用。

## 数据来源

- 结构化主数据：`products`、`product_skus` 表（价格、规格、保修、特殊类目）
- 种子数据：`database/products_seed.json`
- 建表与灌数脚本：`database/products_seed.sql`

## 使用约定

1. 商品是否存在、当前价格、SKU 规格、保修月数、是否特殊类目，一律以数据库为准。
2. 本目录文档补充商品描述、可选规格、使用注意和售后说明；价格与库存以数据库为准。
3. 每个商品一个 H3 小节，元数据包含 `product_id` 和 `sku_id`；多规格商品用 `available_specs` 列出全部规格，便于检索结果回链。
4. 商品信息变更时，先更新数据库，再同步本目录描述。

## 文件

| 文件 | 类目 |
| --- | --- |
| `digital.md` | 数码 |
| `home.md` | 家居 |
| `clothing.md` | 服饰 |
| `sports.md` | 运动 |
| `beauty.md` | 美妆 |
| `food.md` | 食品 |
| `baby.md` | 母婴 |
