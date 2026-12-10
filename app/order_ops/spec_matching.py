# -*- coding: utf-8 -*-
"""换货目标规格提取与商品主数据匹配。

分类 Agent 从买家表单文本中提取“想换成什么”，这里负责：
  1. 判断用户是否在说规格（颜色/尺码/型号），而不是改地址等其它订单修改；
  2. 用订单商品在 ProductSKU 中的真实规格做校验，只接受目录中存在的目标规格；
  3. 找不到时返回可选规格，由上层追问用户补充。
"""
from __future__ import annotations

import re
from typing import Any

SPEC_NOUN_WORDS = ("颜色", "色", "尺码", "码数", "码", "型号", "规格", "款式", "款")
ADDRESS_WORDS = ("地址", "收货人", "收件人", "联系电话", "手机号")

# 颜色/尺码同义词：买家说“白色”，目录写“云白/银白”也能匹配
ALIAS_GROUPS: tuple[tuple[str, ...], ...] = (
    ("白", "白色", "云白", "米白", "银白", "珍珠白", "奶白", "雪白"),
    ("黑", "黑色", "曜黑", "曜石黑", "深黑"),
    ("灰", "灰色", "深空灰", "银灰", "雾灰", "灰白"),
    ("蓝", "蓝色", "星空蓝", "晨曦蓝", "天空蓝", "深蓝", "浅蓝", "雾蓝"),
    ("粉", "粉色", "樱花粉"),
    ("紫", "紫色"),
    ("绿", "绿色", "军绿色"),
    ("红", "红色"),
    ("银", "银色"),
    ("m", "中码", "中号"),
    ("l", "大码", "大号"),
    ("xl", "加大码", "加大号"),
    ("s", "小码", "小号"),
    ("xxl", "2xl", "加大两码"),
)

_NORMALIZED_ALIAS_GROUPS = tuple(
    tuple("".join(item.split()).casefold() for item in group) for group in ALIAS_GROUPS
)

GENERIC_SEGMENTS = {
    "标准版",
    "旗舰版",
    "静音版",
    "升级版",
    "基础版",
    "通用",
    "默认",
    "版",
    "款",
}

_NORMALIZED_GENERIC = {"".join(word.split()).casefold() for word in GENERIC_SEGMENTS}


def normalize_spec(value: str | None) -> str:
    """统一空格/大小写，用于规格比较和 SKU 匹配。"""
    return "".join(str(value or "").split()).casefold()


def _segments(spec: str | None) -> list[str]:
    return [part for part in re.split(r"[/／|,，、;；\s]+", str(spec or "")) if part]


def _is_distinctive(segment: str) -> bool:
    normalized = normalize_spec(segment)
    return bool(normalized) and normalized not in _NORMALIZED_GENERIC


def _segment_match_score(segment: str, haystack: str) -> int:
    """精确命中优先于同义词命中，避免“白色”与“银白”同分。"""
    normalized = normalize_spec(segment)
    if not normalized:
        return 0
    if normalized in haystack:
        return max(len(normalized) * 10, 10)
    for group in _NORMALIZED_ALIAS_GROUPS:
        if normalized not in group:
            continue
        return max((len(alias) for alias in group if alias and alias in haystack), default=0)
    return 0


def _score_spec(spec: str, haystack: str) -> int:
    """按规格片段命中长度打分；必须命中至少一个非通用片段（如颜色/尺码）。"""
    normalized_spec = normalize_spec(spec)
    if normalized_spec and normalized_spec in haystack:
        return 1000 + len(normalized_spec)

    score = 0
    distinctive = False
    for segment in _segments(spec):
        segment_score = _segment_match_score(segment, haystack)
        if segment_score <= 0:
            continue
        score += segment_score
        if _is_distinctive(segment):
            distinctive = True
    return score if distinctive else 0


def detect_spec_intent(
    text: str,
    target_spec_hint: str | None = None,
    action: str | None = None,
) -> bool:
    """判断本次订单修改是否在要求换规格（而不是改地址等）。"""
    if target_spec_hint:
        return True
    if any(word in text for word in ADDRESS_WORDS) and not any(
        word in text for word in SPEC_NOUN_WORDS
    ):
        return False
    if action == "换":
        return True
    if any(word in text for word in SPEC_NOUN_WORDS):
        return True
    return "换成" in text or "换个" in text


ADDRESS_PATTERNS = (
    re.compile(r"(?:改到|改成|改为|换到|移到|送达至|新地址(?:是|为)?)\s*([^\n。；;]+)"),
    re.compile(r"(?:收货地址|详细地址|地址)[：:\s]+([^\n。；;]{4,})"),
)


def detect_address_intent(text: str, target_address_hint: str | None = None) -> bool:
    if target_address_hint:
        return True
    return any(word in text for word in ADDRESS_WORDS)


ADDRESS_HINT_WORDS = ("省", "市", "区", "县", "路", "街", "号", "镇", "村", "小区", "大厦", "栋", "楼")


def _looks_like_address(value: str) -> bool:
    return len(value) >= 4 and any(word in value for word in ADDRESS_HINT_WORDS)


def extract_address_phrase(text: str) -> str | None:
    for pattern in ADDRESS_PATTERNS:
        match = pattern.search(text)
        if match:
            value = match.group(1).strip(" ，,。；;")
            if _looks_like_address(value):
                return value

    # 买家追问后可能只回复一行地址，没有“改到/地址是”等前缀
    supplement = re.search(r"用户补充（\d+）：(.+)\Z", text, re.S)
    if supplement:
        value = supplement.group(1).strip(" ，,。；;\n")
        if _looks_like_address(value):
            return value

    general = re.search(r"([一-龥]{2,}(?:省|市|自治区)[^\n。；;]{4,})", text)
    if general:
        return general.group(1).strip(" ，,。；;")
    return None


def resolve_target_spec(
    text: str,
    target_spec_hint: str | None,
    products: list[dict[str, Any]] | None,
) -> tuple[str | None, list[str]]:
    """在商品 SKU 主数据中匹配目标规格。

    返回 (匹配到的规格, 可选规格列表)。可选列表已排除当前规格，
    用于追问用户时给出明确选项。
    """
    haystack = normalize_spec(f"{text} {target_spec_hint or ''}")
    available: list[str] = []
    seen: set[str] = set()
    current_specs: set[str] = set()
    candidates: list[tuple[str, int]] = []

    for product in products or []:
        skus = [
            sku
            for sku in (product.get("skus") or [])
            if (sku.get("status") or "active") == "active" and sku.get("spec")
        ]
        if not skus:
            continue
        matched_sku_id = product.get("matched_sku_id")
        current_spec = next(
            (sku["spec"] for sku in skus if sku.get("sku_id") == matched_sku_id),
            skus[0]["spec"],
        )
        current_normalized = normalize_spec(current_spec)
        current_specs.add(current_normalized)

        for sku in skus:
            spec = str(sku["spec"])
            normalized = normalize_spec(spec)
            if normalized not in seen:
                seen.add(normalized)
                available.append(spec)
            if normalized == current_normalized:
                continue
            score = _score_spec(spec, haystack)
            if score > 0:
                candidates.append((spec, score))

    alternatives = [spec for spec in available if normalize_spec(spec) not in current_specs]

    # LLM 提取的短句优先做精确匹配，避免被其它片段干扰
    hint_normalized = normalize_spec(target_spec_hint)
    if hint_normalized:
        for spec, _score in candidates:
            if normalize_spec(spec) == hint_normalized:
                return spec, alternatives

    if not candidates:
        return None, alternatives

    best_score = max(score for _spec, score in candidates)
    best_specs = {spec for spec, score in candidates if score == best_score}
    if len(best_specs) == 1:
        return next(iter(best_specs)), alternatives
    return None, alternatives


__all__ = [
    "detect_address_intent",
    "detect_spec_intent",
    "extract_address_phrase",
    "normalize_spec",
    "resolve_target_spec",
]
