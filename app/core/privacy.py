# -*- coding: utf-8 -*-
"""PII 脱敏小工具。"""
from __future__ import annotations

import re

_PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d)(\d{4})(\d{4})(?!\d)")


def mask_phone(text: str | None) -> str | None:
    if not text:
        return text
    return _PHONE_RE.sub(r"\1****\3", text)


__all__ = ["mask_phone"]
