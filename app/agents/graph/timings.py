# -*- coding: utf-8 -*-
"""Graph 节点耗时统计工具：把每个步骤的耗时写入 State.timings。"""
from __future__ import annotations

import time
from functools import wraps
from typing import Any, Callable

from app.agents.graph.state import AfterSaleState


def add_timing(
    state: AfterSaleState,
    key: str,
    elapsed_ms: int,
    *,
    accumulate: bool = False,
) -> dict[str, int]:
    timings = {
        str(name): int(value or 0)
        for name, value in (state.get("timings") or {}).items()
    }
    value = max(0, int(elapsed_ms))
    if accumulate:
        timings[key] = int(timings.get(key) or 0) + value
    else:
        timings[key] = value
    return timings


def timed_node(
    key: str,
    *,
    accumulate: bool = False,
) -> Callable[[Callable[[AfterSaleState], dict[str, Any]]], Callable[[AfterSaleState], dict[str, Any]]]:
    """装饰 LangGraph 节点，在返回结果中追加/累计该节点耗时。"""

    def decorator(fn):
        @wraps(fn)
        def wrapped(state: AfterSaleState) -> dict[str, Any]:
            started = time.perf_counter()
            result = fn(state)
            elapsed = int((time.perf_counter() - started) * 1000)
            payload = dict(result or {})
            payload["timings"] = add_timing(state, key, elapsed, accumulate=accumulate)
            return payload

        return wrapped

    return decorator


__all__ = ["add_timing", "timed_node"]
