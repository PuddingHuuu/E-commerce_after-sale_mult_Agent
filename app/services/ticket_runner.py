# -*- coding: utf-8 -*-
"""工单处理入口：根据配置选择 LangGraph 或 legacy 流水线。"""
from __future__ import annotations

from app.core.config import settings


def process_ticket(ticket_id: int) -> None:
    mode = (settings.agent_orchestrator or "langgraph").strip().lower()
    if mode in {"legacy", "simple"}:
        from app.services.ticket_pipeline import process_ticket as legacy_process

        legacy_process(ticket_id)
        return

    from app.agents.graph.runner import process_ticket as graph_process

    graph_process(ticket_id)


__all__ = ["process_ticket"]
