# -*- coding: utf-8 -*-
"""金额格式化与比较的统一入口。"""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from typing import Any

MONEY = Decimal("0.01")


def money(value: Any) -> Decimal:
    """转成两位小数 Decimal（四舍五入）。"""
    return Decimal(str(value or 0)).quantize(MONEY, rounding=ROUND_HALF_UP)


def money_text(value: Any) -> str:
    """转成展示/快照用的两位小数字符串。"""
    return f"{Decimal(str(value or 0)):.2f}"


__all__ = ["MONEY", "money", "money_text"]
