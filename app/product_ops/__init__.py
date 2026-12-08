"""商品信息查询模块：内部 AI / 流水线使用，不暴露 HTTP。"""

from app.product_ops.query import (
    ProductInfo,
    SKUInfo,
    get_after_sale_profile,
    get_product_by_id,
    get_product_by_sku,
    get_products_by_ids,
    get_products_for_order_items,
    list_categories,
    resolve_for_order_item,
    search_products,
)

__all__ = [
    "ProductInfo",
    "SKUInfo",
    "get_after_sale_profile",
    "get_product_by_id",
    "get_product_by_sku",
    "get_products_by_ids",
    "get_products_for_order_items",
    "list_categories",
    "resolve_for_order_item",
    "search_products",
]
