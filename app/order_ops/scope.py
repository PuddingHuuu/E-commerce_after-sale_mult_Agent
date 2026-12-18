# -*- coding: utf-8 -*-
"""文本描述与勾选范围的确定性收敛。

AI 可以从描述中提取 scope_items，但最终有效范围只能：
  - 等于用户勾选范围；或
  - 收敛为用户勾选范围的子集。

不允许自动扩大到未勾选商品，也不允许超过勾选/剩余可退数量。
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.core.config import settings

_CHINESE_NUMBERS = {
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
_QUANTITY_UNITS = "个件份包盒瓶支台条双套"
_QUANTITY_RE = re.compile(
    rf"(?:退|只退|只留|留)\s*(\d+|[一二两三四五六七八九十])\s*[{_QUANTITY_UNITS}]"
)
_QUANTITY_ANY_RE = re.compile(
    rf"(\d+|[一二两三四五六七八九十])\s*[{_QUANTITY_UNITS}]"
)


@dataclass(frozen=True)
class ScopeResolution:
    effective_scope: list[dict[str, int]] = field(default_factory=list)
    conflict: bool = False
    reason: str | None = None
    source: str = "user"
    kind: str | None = None
    mentioned_products: list[str] = field(default_factory=list)


def _parse_number(raw: str) -> int | None:
    raw = (raw or "").strip()
    if raw.isdigit():
        return int(raw)
    return _CHINESE_NUMBERS.get(raw)


def _parse_quantity(text: str) -> int | str | None:
    if "一半" in text:
        return "half"
    match = _QUANTITY_RE.search(text) or _QUANTITY_ANY_RE.search(text)
    if not match:
        return None
    return _parse_number(match.group(1))


def _snapshot_items(snapshot: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not snapshot:
        return []
    all_items = snapshot.get("all_items")
    if isinstance(all_items, list) and all_items:
        return [item for item in all_items if isinstance(item, dict)]
    items = snapshot.get("items")
    return [item for item in items if isinstance(item, dict)] if isinstance(items, list) else []


def _user_scope(
    snapshot: dict[str, Any] | None,
    requested_ids: list[int] | None,
    requested_quantities: dict[int, int] | None,
) -> tuple[dict[int, int], list[dict[str, Any]]]:
    all_items = _snapshot_items(snapshot)
    by_id = {int(item["id"]): item for item in all_items if item.get("id") is not None}
    requested_qty = {
        int(item_id): int(quantity)
        for item_id, quantity in (requested_quantities or {}).items()
        if int(quantity or 0) > 0
    }
    scope: dict[int, int] = {}
    if all_items:
        for item in all_items:
            if not item.get("selected"):
                continue
            item_id = int(item["id"])
            total = int(item.get("quantity") or 0)
            remaining = max(0, total - int(item.get("refund_quantity") or 0))
            raw_qty = requested_qty.get(
                item_id,
                int(item.get("selected_quantity") or total),
            )
            qty = max(1, min(int(raw_qty or 0), remaining))
            if remaining > 0 and qty > 0:
                scope[item_id] = qty
        return scope, all_items

    for item_id in requested_ids or []:
        item = by_id.get(int(item_id))
        if item is None:
            total = 1
        else:
            total = max(
                0,
                int(item.get("quantity") or 0) - int(item.get("refund_quantity") or 0),
            )
        qty = requested_qty.get(int(item_id), total)
        if total > 0 and qty > 0:
            scope[int(item_id)] = min(int(qty), total)
    return scope, all_items


def _as_scope_list(scope: dict[int, int]) -> list[dict[str, int]]:
    return [
        {"order_item_id": sid, "quantity": qty}
        for sid, qty in scope.items()
    ]


def _item_name(item: dict[str, Any] | None, item_id: int) -> str:
    name = str((item or {}).get("product_name") or "").strip()
    return name or f"商品#{item_id}"


def _selected_summary(user_scope: dict[int, int], all_items: list[dict[str, Any]]) -> str:
    by_id = {int(item["id"]): item for item in all_items if item.get("id") is not None}
    parts = [
        f"「{_item_name(by_id.get(item_id), item_id)}」×{qty}"
        for item_id, qty in user_scope.items()
    ]
    return "、".join(parts) or "无"


def _normalize_mentioned(raw: Any) -> list[str]:
    if isinstance(raw, str):
        raw = [raw]
    if not isinstance(raw, list):
        return []
    names: list[str] = []
    seen: set[str] = set()
    for entry in raw:
        name = str(entry or "").strip()
        if not name or name in seen:
            continue
        seen.add(name)
        names.append(name[:80])
    return names[:5]


def _product_mismatch_reason(
    mentioned: list[str],
    user_scope: dict[int, int],
    all_items: list[dict[str, Any]],
) -> str:
    summary = _selected_summary(user_scope, all_items)
    if mentioned:
        names = "、".join(f"「{name}」" for name in mentioned)
        heading = f"您描述的{names}与本次勾选商品（{summary}）不一致"
    else:
        heading = f"描述中的商品与本次勾选商品（{summary}）不一致"
    return (
        f"{heading}，无法在本次工单中处理。"
        "请重新发起工单并勾选需要处理的商品后再提交。"
    )


def _validate_narrowed(
    scope_items: list[dict[str, int]],
    user_scope: dict[int, int],
    all_items: list[dict[str, Any]],
) -> tuple[dict[int, int] | None, str | None, str | None, list[str]]:
    if not scope_items:
        return None, None, None, []
    by_id = {int(item["id"]): item for item in all_items if item.get("id") is not None}
    summary = _selected_summary(user_scope, all_items)
    narrowed: dict[int, int] = {}
    for entry in scope_items:
        item_id = int(entry["order_item_id"])
        qty = int(entry["quantity"])
        if item_id not in user_scope:
            name = _item_name(by_id.get(item_id), item_id)
            return (
                None,
                _product_mismatch_reason([name], user_scope, all_items),
                "product",
                [name],
            )
        if qty <= 0 or qty > user_scope[item_id]:
            return (
                None,
                f"描述中的数量超过本次勾选数量（已勾选：{summary}）。"
                "请在补充说明中写明实际要退的数量",
                "quantity",
                [],
            )
        narrowed[item_id] = qty
    return narrowed or None, None, None, []


def _rule_scope_from_text(
    text: str,
    user_scope: dict[int, int],
    all_items: list[dict[str, Any]],
) -> tuple[dict[int, int] | None, bool, str | None, str | None, list[str]]:
    if not user_scope or not text.strip():
        return None, False, None, None, []
    by_id = {int(item["id"]): item for item in all_items if item.get("id") is not None}
    selected_ids = set(user_scope.keys())
    unselected_ids = {
        int(item["id"])
        for item in all_items
        if item.get("id") is not None and int(item["id"]) not in selected_ids
    }
    matched_selected: list[int] = []
    matched_unselected: list[int] = []
    for item in all_items:
        item_id = item.get("id")
        if item_id is None:
            continue
        name = str(item.get("product_name") or "").strip()
        if len(name) < 2 or name not in text:
            continue
        if int(item_id) in selected_ids:
            matched_selected.append(int(item_id))
        elif int(item_id) in unselected_ids:
            matched_unselected.append(int(item_id))

    if matched_unselected and not matched_selected:
        names = [_item_name(by_id.get(item_id), item_id) for item_id in matched_unselected]
        return (
            None,
            True,
            _product_mismatch_reason(names, user_scope, all_items),
            "product",
            names,
        )
    if matched_selected and matched_unselected:
        names = [_item_name(by_id.get(item_id), item_id) for item_id in matched_unselected]
        return (
            None,
            True,
            _product_mismatch_reason(names, user_scope, all_items),
            "product",
            names,
        )

    summary = _selected_summary(user_scope, all_items)
    quantity = _parse_quantity(text)
    if quantity is None and ("一部分" in text or "部分" in text):
        return None, True, "请说明具体要退哪个商品、退几件", "unclear", []
    if quantity is not None:
        # 单纯提到“退1件”但未指定商品（且勾选了多个）时，需要澄清。
        if not matched_selected and len(selected_ids) > 1:
            return None, True, f"已勾选：{summary}。请说明要退哪个商品以及具体几件", "unclear", []
        targets = matched_selected or sorted(selected_ids)
        if len(targets) > 1 and "各" not in text:
            return (
                None,
                True,
                f"无法确定每个商品的数量（已勾选：{summary}）。请在补充说明中分别写明每个商品退几件",
                "unclear",
                [],
            )
        result: dict[int, int] = {}
        for item_id in targets:
            max_qty = user_scope[item_id]
            if quantity == "half":
                qty = max_qty // 2
                if qty < 1 or max_qty % 2 != 0:
                    return None, True, "无法按一半拆分数量，请在补充说明中写明具体件数", "quantity", []
            else:
                qty = int(quantity)
            if qty <= 0 or qty > max_qty:
                return (
                    None,
                    True,
                    f"描述中的数量超过本次勾选数量（{_item_name(by_id.get(item_id), item_id)}"
                    f" 最多可退 {max_qty} 件）。请在补充说明中确认实际要退的数量",
                    "quantity",
                    [],
                )
            result[item_id] = qty
        return result, False, None, None, []

    if matched_selected:
        return {item_id: user_scope[item_id] for item_id in matched_selected}, False, None, None, []
    if "只退" in text or "只要" in text:
        return None, True, f"已勾选：{summary}。请说明具体要退哪个商品和数量", "unclear", []
    return None, False, None, None, []


def resolve_effective_scope(
    *,
    classification: dict[str, Any],
    snapshot: dict[str, Any] | None,
    requested_ids: list[int] | None,
    requested_quantities: dict[int, int] | None,
    text: str,
) -> ScopeResolution:
    """根据分类结果和描述收敛有效范围。"""
    user_scope, all_items = _user_scope(snapshot, requested_ids, requested_quantities)
    if not user_scope:
        return ScopeResolution(effective_scope=[], source="user")

    intent = str(classification.get("intent") or "")
    if intent and intent != "after_sale":
        return ScopeResolution(effective_scope=_as_scope_list(user_scope), source="user")

    scope_items = classification.get("scope_items") or []
    source = str(
        classification.get("classifier_source")
        or classification.get("source")
        or "rules"
    )
    if source not in {"llm", "rules"}:
        source = "rules"
    summary = _selected_summary(user_scope, all_items)
    if source == "llm":
        if classification.get("scope_conflict"):
            mentioned = _normalize_mentioned(classification.get("mentioned_products"))
            kind = str(classification.get("scope_conflict_kind") or "").strip() or None
            if kind not in {"product", "quantity", "unclear"}:
                kind = None
            if kind == "product" or (kind is None and mentioned):
                return ScopeResolution(
                    effective_scope=_as_scope_list(user_scope),
                    conflict=True,
                    reason=_product_mismatch_reason(mentioned, user_scope, all_items),
                    source="llm",
                    kind="product",
                    mentioned_products=mentioned,
                )
            return ScopeResolution(
                effective_scope=_as_scope_list(user_scope),
                conflict=True,
                reason=(
                    f"您本次勾选了{summary}，但描述中的商品或数量与此不一致。"
                    "请在补充说明中写明要处理的商品名称和件数（如：只退某商品 1 件）"
                ),
                source="llm",
                kind=kind or "unclear",
                mentioned_products=mentioned,
            )
        if scope_items:
            confidence = float(classification.get("scope_confidence") or 0)
            if confidence and confidence < settings.ai_confidence_threshold:
                return ScopeResolution(
                    effective_scope=_as_scope_list(user_scope),
                    conflict=True,
                    reason=(
                        f"您本次勾选了{summary}，但暂时无法确定描述要处理的具体商品和数量。"
                        "请在补充说明中写明商品名称和件数"
                    ),
                    source="llm",
                    kind="unclear",
                )
            narrowed, error, kind, mentioned = _validate_narrowed(
                scope_items, user_scope, all_items
            )
            if error:
                return ScopeResolution(
                    effective_scope=_as_scope_list(user_scope),
                    conflict=True,
                    reason=error,
                    source="llm",
                    kind=kind,
                    mentioned_products=mentioned,
                )
            if narrowed:
                return ScopeResolution(
                    effective_scope=_as_scope_list(narrowed),
                    source="llm",
                )
        return ScopeResolution(effective_scope=_as_scope_list(user_scope), source="user")

    # 规则兜底：LLM 不可用时做轻量商品/数量解析。
    narrowed, conflict, reason, kind, mentioned = _rule_scope_from_text(
        text, user_scope, all_items
    )
    if conflict:
        return ScopeResolution(
            effective_scope=_as_scope_list(user_scope),
            conflict=True,
            reason=reason,
            source="rules",
            kind=kind,
            mentioned_products=mentioned,
        )
    if narrowed:
        return ScopeResolution(effective_scope=_as_scope_list(narrowed), source="rules")
    return ScopeResolution(effective_scope=_as_scope_list(user_scope), source="user")


def build_order_scope_context(snapshot: dict[str, Any] | None) -> str:
    """给 LLM 的订单商品范围上下文。"""
    items = _snapshot_items(snapshot)
    if not items:
        return ""
    lines = [
        "订单商品信息（用于识别文本中提到的商品和数量；未明确说明部分时 scope_items 填 []）："
    ]
    for item in items:
        selected = "已勾选" if item.get("selected") else "未勾选"
        lines.append(
            f"- order_item_id={item.get('id')} 商品={item.get('product_name')} "
            f"购买数量={item.get('quantity')} 已退数量={item.get('refund_quantity', 0)} "
            f"本次勾选数量={item.get('selected_quantity', 0)} {selected}"
        )
    return "\n".join(lines)


__all__ = [
    "ScopeResolution",
    "build_order_scope_context",
    "resolve_effective_scope",
]
