from __future__ import annotations

from typing import Any, TypedDict

GRAPH_VERSION = "after-sale-langgraph-v1"


class AfterSaleState(TypedDict, total=False):
    # 输入
    ticket_id: int
    ticket_no: str
    order_id: int
    order_item_ids: list[int]
    order_item_quantities: dict[int, int]
    customer_id: int
    description: str
    expected_resolution: str | None
    emotion: str

    # 分类 / 事实 / 决策
    classification: dict[str, Any]
    order_facts: dict[str, Any] | None
    facts_payload: dict[str, Any]
    products: list[dict[str, Any]]
    decision: dict[str, Any] | None

    # 订单阶段与状态门禁
    order_phase: str
    gate: dict[str, Any]
    allowed_ticket_types: list[str]
    proposed_actions: dict[str, Any] | None
    reply_mode: str

    # 知识检索
    knowledge: dict[str, Any] | None

    # 输出
    ticket_result: dict[str, Any] | None
    verify: dict[str, Any] | None

    # 运行信息
    errors: list[str]
    retry_count: int
    graph_version: str
    langsmith_run_id: str | None
    llm_usage: list[dict[str, Any]]
    verify_history: list[dict[str, Any]]
    timings: dict[str, int]


__all__ = ["AfterSaleState", "GRAPH_VERSION"]
