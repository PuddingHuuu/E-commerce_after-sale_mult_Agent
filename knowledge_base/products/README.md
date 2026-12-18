---
doc_type: product_docs
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: database/products_seed.json
---

# 商品知识文档

本目录按类目维护商品描述与售后提示，供 AI 语义检索使用。

## 数据来源

- 结构化主数据：`products`、`product_skus` 表（价格、规格、保修、特殊类目）
- 种子数据：`database/products_seed.json`
- 建表与灌数脚本：`database/products_seed.sql`
- 本目录文档生成脚本：`database/generate_product_docs.py`

## 使用约定

1. 商品是否存在、当前价格、SKU 规格、保修月数、是否特殊类目，一律以数据库为准。
2. 本目录文档只保留描述性内容：类目售后说明、商品描述、可选规格（SKU + 规格，不含价格）和售后提示；**不写价格、保修月数、是否特殊类目等会随主数据变化的字段**。
3. 每个商品一个 H3 小节，元数据只包含 `doc_type`、`product_id`、`category`；检索结果按 `product_id` 回链到数据库主数据。
4. 商品信息变更时，先更新 `database/products_seed.json` 与数据库，再执行 `python database/generate_product_docs.py` 重新生成本目录文档。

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
