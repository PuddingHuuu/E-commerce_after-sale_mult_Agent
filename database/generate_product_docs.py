# -*- coding: utf-8 -*-
"""从 database/products_seed.json 生成 knowledge_base/products/ 下的类目商品文档。

商品主数据（价格、规格、保修、特殊类目）以 products / product_skus 表为准，
商品文档只保留描述性内容与售后提示，供 AI 语义检索使用，避免价格等权威字段漂移。
"""
from __future__ import annotations

import json
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SEED_PATH = ROOT / "database" / "products_seed.json"
OUTPUT_DIR = ROOT / "knowledge_base" / "products"

CATEGORY_FILES = {
    "数码": "digital.md",
    "家居": "home.md",
    "服饰": "clothing.md",
    "运动": "sports.md",
    "美妆": "beauty.md",
    "食品": "food.md",
    "母婴": "baby.md",
}

CATEGORY_NOTES = {
    "数码": "数码类商品支持 7 天无理由（未拆封、未激活且不影响二次销售）；保修期内非人为损坏免费维修，人为损坏可付费维修。",
    "家居": "家居商品 7 天无理由需保持商品及包装完好；大件商品退货运费按实际情况协商。",
    "服饰": "服饰需吊牌完整、未洗涤，支持 7 天无理由；贴身衣物非质量问题不支持退换。",
    "运动": "运动商品需保持完好、不影响二次销售；鞋类要求鞋底无磨损、吊牌完整。",
    "美妆": "美妆商品拆封后非质量问题不支持退换；过敏等问题需提供凭证并按质量问题处理。",
    "食品": "食品类商品非质量问题不支持退换；变质、异物、异味按质量问题处理。",
    "母婴": "未拆封可 7 天无理由；拆封后非质量问题不支持退换，质量问题需提供凭证。",
}


def _render_product(product: dict) -> str:
    lines = [
        f"### {product['id']} {product['name']}",
        "",
        "- doc_type: product",
        f"- product_id: {product['id']}",
        f"- category: {product['category']}",
        "",
        f"**商品描述**：{product['description']}",
        "",
        "**可选规格**：",
    ]
    for sku in product.get("skus") or []:
        lines.append(f"- {sku['sku_id']} {sku.get('spec') or ''}".rstrip())
    lines += [
        "",
        f"**售后提示**：{product['after_sale_note']}",
        "",
    ]
    return "\n".join(lines)


def _render_category(category: str, products: list[dict], effective_date: str) -> str:
    is_special = any(bool(product.get("is_special_category")) for product in products)
    header = [
        "---",
        "doc_type: product_category",
        f"category: {category}",
        "source_table: products",
        "version: 1.0",
        f"effective_date: {effective_date}",
        "owner: 平台售后",
        "source: database/products_seed.json",
        "---",
        "",
        f"# {category}类商品",
        "",
        "> 价格、规格、保修期、特殊类目以 `products` / `product_skus` 数据库表为准；",
        "> 本文件仅维护类目售后说明与商品描述，供 AI 语义检索使用。",
        "",
        "## 类目售后说明",
        "",
        CATEGORY_NOTES[category],
        "",
        "**通用规则**",
        "",
        "- 7 天无理由从签收日起算，商品需保持完好、不影响二次销售。",
        "- 质量问题按签收时间和保修期判定换货、退货退款或维修。",
        f"- 是否特殊类目：{'是' if is_special else '否'}。",
        "",
        "## 商品说明",
        "",
        "",
    ]
    body = "\n".join(_render_product(product) for product in products)
    return "\n".join(header) + body


def main() -> None:
    payload = json.loads(SEED_PATH.read_text(encoding="utf-8"))
    products = payload["products"]
    effective_date = "2026-12-08"
    grouped: dict[str, list[dict]] = defaultdict(list)
    for product in products:
        grouped[product["category"]].append(product)

    for category, filename in CATEGORY_FILES.items():
        if category not in grouped:
            continue
        items = sorted(grouped[category], key=lambda product: product["id"])
        text = _render_category(category, items, effective_date)
        (OUTPUT_DIR / filename).write_text(text, encoding="utf-8")

    missing = sorted(set(grouped) - set(CATEGORY_FILES))
    if missing:
        raise SystemExit(f"未配置类目文件映射：{missing}")


if __name__ == "__main__":
    main()
