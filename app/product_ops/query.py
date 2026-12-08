# -*- coding: utf-8 -*-
"""商品信息只读查询，供内部 AI、工单流水线和后续接口层调用。

设计原则：
  - 只读：本模块不修改商品数据，不 commit
  - 结构化：价格、规格、保修、特殊类目以 products / product_skus 表为准
  - 可解释：返回 product_id / sku_id，AI 结果可以回链到商品
  - 不暴露 HTTP：接口层如需使用，应新增薄路由调用本模块
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Iterable

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import Product, ProductSKU


@dataclass(frozen=True)
class SKUInfo:
    sku_id: str
    spec: str | None
    price: str
    status: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "sku_id": self.sku_id,
            "spec": self.spec,
            "price": self.price,
            "status": self.status,
        }


@dataclass(frozen=True)
class ProductInfo:
    product_id: int
    name: str
    category: str
    brand: str | None
    description: str | None
    attributes: dict[str, Any]
    warranty_months: int
    is_special_category: bool
    after_sale_note: str | None
    status: str
    skus: list[SKUInfo] = field(default_factory=list)
    matched_sku_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {
            "product_id": self.product_id,
            "name": self.name,
            "category": self.category,
            "brand": self.brand,
            "description": self.description,
            "attributes": self.attributes,
            "warranty_months": self.warranty_months,
            "is_special_category": self.is_special_category,
            "after_sale_note": self.after_sale_note,
            "status": self.status,
            "skus": [sku.as_dict() for sku in self.skus],
            "matched_sku_id": self.matched_sku_id,
        }

    def after_sale_profile(self) -> dict[str, Any]:
        """AI 判定售后时最需要的字段，避免把整份商品详情塞进 Prompt。"""
        return {
            "product_id": self.product_id,
            "sku_id": self.matched_sku_id or (self.skus[0].sku_id if self.skus else None),
            "name": self.name,
            "category": self.category,
            "warranty_months": self.warranty_months,
            "is_special_category": self.is_special_category,
            "after_sale_note": self.after_sale_note,
            "attributes": self.attributes,
        }


def _to_info(product: Product, matched_sku_id: str | None = None) -> ProductInfo:
    skus = [
        SKUInfo(
            sku_id=sku.sku_id,
            spec=sku.spec,
            price=f"{sku.price:.2f}",
            status=sku.status,
        )
        for sku in product.skus
    ]
    return ProductInfo(
        product_id=product.id,
        name=product.name,
        category=product.category,
        brand=product.brand,
        description=product.description,
        attributes=dict(product.attributes or {}),
        warranty_months=product.warranty_months,
        is_special_category=bool(product.is_special_category),
        after_sale_note=product.after_sale_note,
        status=product.status,
        skus=skus,
        matched_sku_id=matched_sku_id,
    )


def get_product_by_id(db: Session, product_id: int) -> ProductInfo | None:
    product = db.get(Product, product_id)
    return _to_info(product) if product else None


def get_product_by_sku(db: Session, sku_id: str) -> ProductInfo | None:
    sku = db.scalar(select(ProductSKU).where(ProductSKU.sku_id == sku_id))
    if sku is None:
        return None
    return _to_info(sku.product, matched_sku_id=sku.sku_id)


def resolve_for_order_item(
    db: Session,
    *,
    product_id: int | None = None,
    sku_id: str | None = None,
) -> ProductInfo | None:
    """按订单明细里的商品快照字段找商品主数据。优先 product_id，失败再试 SKU。"""
    if product_id is not None:
        product = get_product_by_id(db, product_id)
        if product is not None:
            if sku_id:
                matched = next((sku for sku in product.skus if sku.sku_id == sku_id), None)
                if matched is not None:
                    return replace(product, matched_sku_id=matched.sku_id)
            return product
    if sku_id:
        return get_product_by_sku(db, sku_id)
    return None


def search_products(
    db: Session,
    *,
    keyword: str | None = None,
    category: str | None = None,
    special_only: bool | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[ProductInfo]:
    """按关键词/类目检索商品。当前为 SQL 模糊匹配，后续可叠加向量检索。"""
    stmt = select(Product).where(Product.status == "active")
    if category:
        stmt = stmt.where(Product.category == category)
    if special_only is not None:
        stmt = stmt.where(Product.is_special_category.is_(special_only))
    if keyword:
        term = f"%{keyword.strip()}%"
        stmt = stmt.where(
            or_(
                Product.name.ilike(term),
                Product.description.ilike(term),
                Product.brand.ilike(term),
                Product.skus.any(ProductSKU.sku_id.ilike(term)),
            )
        )
    limit = max(1, min(limit, 100))
    products = db.scalars(
        stmt.order_by(Product.id).offset(max(offset, 0)).limit(limit)
    ).all()
    return [_to_info(product) for product in products]


def get_products_by_ids(db: Session, product_ids: Iterable[int]) -> list[ProductInfo]:
    ids = sorted({int(product_id) for product_id in product_ids})
    if not ids:
        return []
    products = db.scalars(
        select(Product).where(Product.id.in_(ids)).order_by(Product.id)
    ).all()
    return [_to_info(product) for product in products]


def get_products_for_order_items(db: Session, items: Iterable[Any]) -> list[ProductInfo]:
    """给一组订单明细补商品主数据，供 AI 构造订单事实。"""
    product_ids = [
        getattr(item, "product_id", None)
        for item in items
        if getattr(item, "product_id", None) is not None
    ]
    if product_ids:
        return get_products_by_ids(db, product_ids)

    sku_ids = [
        getattr(item, "sku_id", None)
        for item in items
        if getattr(item, "sku_id", None) is not None
    ]
    products: list[ProductInfo] = []
    seen: set[int] = set()
    for sku_id in sku_ids:
        product = get_product_by_sku(db, sku_id)
        if product is not None and product.product_id not in seen:
            seen.add(product.product_id)
            products.append(product)
    return products


def get_after_sale_profile(
    db: Session,
    *,
    product_id: int | None = None,
    sku_id: str | None = None,
) -> dict[str, Any] | None:
    """返回 AI 判定所需的商品售后画像；找不到返回 None。"""
    product = resolve_for_order_item(db, product_id=product_id, sku_id=sku_id)
    return product.after_sale_profile() if product else None


def list_categories(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(
        select(Product.category, func.count(Product.id))
        .where(Product.status == "active")
        .group_by(Product.category)
        .order_by(Product.category)
    ).all()
    return [{"category": category, "product_count": count} for category, count in rows]


__all__ = [
    "ProductInfo",
    "SKUInfo",
    "get_product_by_id",
    "get_product_by_sku",
    "resolve_for_order_item",
    "search_products",
    "get_products_by_ids",
    "get_products_for_order_items",
    "get_after_sale_profile",
    "list_categories",
]
