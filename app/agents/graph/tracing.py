# -*- coding: utf-8 -*-
"""LangSmith 配置。没有 Key 时不启用，不产生外部请求。"""
from __future__ import annotations

import logging
import os
from typing import Any

from app.core.config import settings

logger = logging.getLogger(__name__)


def configure_langsmith() -> bool:
    if not settings.langsmith_tracing:
        return False
    if not settings.langsmith_api_key.strip():
        logger.info("LangSmith tracing 已开启，但 LANGSMITH_API_KEY 为空，本次不启用")
        return False
    os.environ["LANGSMITH_TRACING"] = "true"
    os.environ["LANGSMITH_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGSMITH_PROJECT"] = settings.langsmith_project
    os.environ["LANGSMITH_ENDPOINT"] = settings.langsmith_endpoint
    # 兼容旧变量名
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_API_KEY"] = settings.langsmith_api_key
    os.environ["LANGCHAIN_PROJECT"] = settings.langsmith_project
    logger.info("LangSmith tracing 已启用，project=%s", settings.langsmith_project)
    return True


def current_run_id() -> str | None:
    try:
        from langsmith.run_helpers import get_current_run_tree

        tree = get_current_run_tree()
        return str(tree.id) if tree is not None else None
    except Exception:
        return None


def add_run_metadata(metadata: dict[str, Any]) -> None:
    """把工单关键字段附加到当前 LangSmith run；没有 tracing 时静默跳过。"""
    try:
        from langsmith.run_helpers import get_current_run_tree

        tree = get_current_run_tree()
        if tree is None:
            return
        payload = {key: value for key, value in metadata.items() if value is not None}
        add_metadata = getattr(tree, "add_metadata", None)
        if callable(add_metadata):
            add_metadata(payload)
            return
        extra = getattr(tree, "extra", None)
        if isinstance(extra, dict):
            extra.setdefault("metadata", {}).update(payload)
    except Exception:
        return


def graph_metadata(state: dict[str, Any]) -> dict[str, Any]:
    classification = state.get("classification") or {}
    decision = state.get("decision") or {}
    return {
        "ticket_id": state.get("ticket_id"),
        "ticket_no": state.get("ticket_no"),
        "order_id": state.get("order_id"),
        "problem_type": classification.get("problem_type"),
        "ticket_type": decision.get("ticket_type"),
        "need_human": classification.get("need_human"),
        "policy_ref": decision.get("policy_ref"),
        "graph_version": state.get("graph_version"),
    }


__all__ = [
    "configure_langsmith",
    "current_run_id",
    "add_run_metadata",
    "graph_metadata",
]
