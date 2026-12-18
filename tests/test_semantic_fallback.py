# -*- coding: utf-8 -*-
"""混合检索主流程接线测试。

验证：
1. 开关关闭时节点完全不生效（保证默认行为不变）
2. 开关打开后每次带用户描述的工单都做语义检索（不再只在 warning 时兜底）
3. 精确结果保留，语义结果写入 knowledge / citations
"""

from __future__ import annotations

import pytest

from app.agents.retrieval import graph as retrieval_graph


@pytest.fixture()
def state_with_warning() -> dict:
    return {
        "ticket_no": "T-001",
        "description": "耳机有杂音，用了一个星期",
        "classification": {"policy_ref": "不存在的条款", "problem_type": "质量问题"},
        "knowledge": {
            "policy": None,
            "scripts": [],
            "warnings": ["未找到政策条款：不存在的条款", "未找到场景话术：质量问题"],
            "citations": {"policy_ref": "不存在的条款"},
        },
    }


FAKE_HITS = [
    {
        "chunk_id": "policies/10-quality.md#15天质量问题换货",
        "doc_type": "policy",
        "title": "15天质量问题换货",
        "path": "knowledge_base/policies/10-quality.md",
        "score": 0.9,
        "policy_ref": "15天质量问题换货",
        "snippet": "…",
    }
]


def test_disabled_by_default(monkeypatch, state_with_warning):
    monkeypatch.setattr(retrieval_graph, "semantic_enabled", lambda: False)
    called = {"n": 0}

    def _boom(*args, **kwargs):
        called["n"] += 1
        return FAKE_HITS

    monkeypatch.setattr(retrieval_graph, "semantic_search", _boom)
    result = retrieval_graph.semantic_fallback_node(state_with_warning)
    assert result == {}
    assert called["n"] == 0, "开关关闭时不应该调用向量检索"


def test_runs_even_when_no_warning(monkeypatch):
    """主检索模式下，精确检索全部命中时向量检索仍然参与。"""
    monkeypatch.setattr(retrieval_graph, "semantic_enabled", lambda: True)
    called = {"n": 0}

    def _fake(*args, **kwargs):
        called["n"] += 1
        return FAKE_HITS

    monkeypatch.setattr(retrieval_graph, "semantic_search", _fake)
    state = {
        "description": "随便",
        "knowledge": {
            "policy": {"body": "精确政策"},
            "warnings": [],
            "citations": {"policy_ref": "7天无理由"},
        },
    }
    result = retrieval_graph.semantic_fallback_node(state)["knowledge"]
    assert called["n"] == 1
    assert result["semantic"] == FAKE_HITS
    assert result["policy"] == {"body": "精确政策"}
    assert result["citations"]["policy_ref"] == "7天无理由"
    assert result["citations"]["semantic_hits"] == [FAKE_HITS[0]["chunk_id"]]


def test_hits_written_when_enabled(monkeypatch, state_with_warning):
    monkeypatch.setattr(retrieval_graph, "semantic_enabled", lambda: True)
    monkeypatch.setattr(retrieval_graph, "semantic_search", lambda *a, **k: FAKE_HITS)

    result = retrieval_graph.semantic_fallback_node(state_with_warning)
    knowledge = result["knowledge"]

    assert knowledge["semantic"] == FAKE_HITS
    assert knowledge["citations"]["semantic_hits"] == [FAKE_HITS[0]["chunk_id"]]
    # 原有的 policy_ref 引用要保留，不能被覆盖
    assert knowledge["citations"]["policy_ref"] == "不存在的条款"


def test_empty_hits_leave_state_untouched(monkeypatch, state_with_warning):
    monkeypatch.setattr(retrieval_graph, "semantic_enabled", lambda: True)
    monkeypatch.setattr(retrieval_graph, "semantic_search", lambda *a, **k: [])

    assert retrieval_graph.semantic_fallback_node(state_with_warning) == {}


def test_graph_still_compiles():
    """新增节点后主图必须还能编译，且包含 semantic_fallback。"""
    compiled = retrieval_graph.build_knowledge_retrieval_graph()
    nodes = set(compiled.get_graph().nodes)
    assert "semantic_fallback" in nodes
    assert "finalize_retrieval" in nodes


# ---------------- 回复 Agent 侧：语义依据注入 ----------------
def test_semantic_context_disabled(monkeypatch):
    from app.agents import reply_writer

    monkeypatch.setattr(reply_writer, "semantic_enabled", lambda: False)
    assert reply_writer._semantic_context(FAKE_HITS) == ""


def test_semantic_context_enabled_contains_hit(monkeypatch):
    from app.agents import reply_writer

    monkeypatch.setattr(reply_writer, "semantic_enabled", lambda: True)
    text = reply_writer._semantic_context(
        [{"title": "15天质量问题换货", "text": "签收 15 天内可免费换货"}]
    )
    assert "15天质量问题换货" in text
    assert "签收 15 天内可免费换货" in text


def test_semantic_context_limits_size(monkeypatch):
    from app.agents import reply_writer

    monkeypatch.setattr(reply_writer, "semantic_enabled", lambda: True)
    hits = [{"title": f"条款{i}", "text": "内容" * 500} for i in range(5)]
    text = reply_writer._semantic_context(hits)
    assert len(text) <= 800
    assert "条款3" not in text, "最多取前 3 条"


def test_semantic_context_empty(monkeypatch):
    from app.agents import reply_writer

    monkeypatch.setattr(reply_writer, "semantic_enabled", lambda: True)
    assert reply_writer._semantic_context([]) == ""
    assert reply_writer._semantic_context(None) == ""


def test_reply_prompt_contains_semantic_reference_even_with_exact_policy(monkeypatch):
    """混合检索：即使精确政策存在，语义命中也要作为补充参考进入 prompt。"""
    from types import SimpleNamespace

    from app.agents import reply_writer

    monkeypatch.setattr(reply_writer, "semantic_enabled", lambda: True)

    captured: dict[str, str] = {}

    class _FakeLLM:
        available = True

        def chat_json(self, system_prompt, user_prompt, temperature=None):
            captured["prompt"] = user_prompt
            return SimpleNamespace(data={"reply": "好的"}, model="fake-llm")

    monkeypatch.setattr(reply_writer, "llm_client", _FakeLLM())
    result = reply_writer.write_reply(
        {"problem_type": "质量问题"},
        {"product_names": ["无线耳机"]},
        {"ticket_type": "exchange", "freight_payer": "merchant", "policy_ref": "15天质量问题换货", "reason": "测试", "sla_hours": 48},
        "calm",
        knowledge={
            "policy": {"body": "精确政策原文"},
            "scripts": [],
            "semantic": [{"title": "15天质量问题换货", "text": "语义命中条款正文"}],
        },
    )
    assert result["source"] == "llm"
    assert "精确政策原文" in captured["prompt"]
    assert "知识库语义检索补充参考" in captured["prompt"]
    assert "语义命中条款正文" in captured["prompt"]
