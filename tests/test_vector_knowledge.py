from dataclasses import replace
from types import SimpleNamespace

from app.agents import llm_client as llm_module
from app.agents import reply_writer
from app.agents.problem_classifier import classify_problem
from app.core.config import settings
from app.knowledge import semantic
from app.knowledge import indexer
from app.knowledge.chunks import KnowledgeChunk, build_chunks
from app.knowledge.loader import load_knowledge


def _chunk(chunk_id: str, text: str = "text", content_hash: str = "h1") -> KnowledgeChunk:
    return KnowledgeChunk(
        chunk_id=chunk_id,
        doc_type="policy",
        ref_id=chunk_id,
        text=text,
        metadata={"doc_type": "policy", "ref_id": chunk_id},
        content_hash=content_hash,
    )


class FakeCollection:
    def __init__(self, metadata=None):
        self.metadata = metadata or {}
        self.rows = {}
        self.upsert_sizes = []
        self.deleted = []
        self.modified = []

    def get(self, include=None):
        return {
            "ids": list(self.rows),
            "metadatas": [self.rows[chunk_id][2] for chunk_id in self.rows],
        }

    def upsert(self, ids, embeddings, documents, metadatas):
        self.upsert_sizes.append(len(ids))
        for chunk_id, embedding, document, metadata in zip(ids, embeddings, documents, metadatas):
            self.rows[chunk_id] = (embedding, document, metadata)

    def delete(self, ids):
        self.deleted.extend(ids)
        for chunk_id in ids:
            self.rows.pop(chunk_id, None)

    def modify(self, metadata=None):
        self.metadata = metadata or self.metadata
        self.modified.append(metadata)


def test_chunks_cover_all_knowledge_types():
    data = load_knowledge()
    chunks = build_chunks(data)
    by_type = {}
    for chunk in chunks:
        by_type.setdefault(chunk.doc_type, []).append(chunk)
    assert len(chunks) == len({chunk.chunk_id for chunk in chunks})
    assert len(by_type["policy"]) == len(data.policies)
    assert len(by_type["script"]) == len(data.scripts)
    assert len(by_type["product"]) == len(data.product_docs)
    assert len(by_type["product_category"]) == 7

    policy_refs = {chunk.ref_id for chunk in by_type["policy"]}
    assert policy_refs == {doc.policy_ref for doc in data.policies}
    script_ids = {chunk.ref_id for chunk in by_type["script"]}
    assert script_ids == {doc.script_id for doc in data.scripts}

    for chunk in by_type["script"]:
        script = next(doc for doc in data.scripts if doc.script_id == chunk.ref_id)
        assert script.metadata["scene_desc"] in chunk.text
        assert script.metadata["user_phrases"] in chunk.text
    for chunk in by_type["product"]:
        meta = chunk.chroma_metadata()
        assert "price" not in meta and "warranty_months" not in meta
        assert isinstance(meta["product_id"], int)

    rebuilt = build_chunks(data)
    assert [chunk.content_hash for chunk in chunks] == [chunk.content_hash for chunk in rebuilt]


def test_indexer_incremental_upsert_and_delete(monkeypatch):
    monkeypatch.setattr(settings, "embedding_enabled", True)
    monkeypatch.setattr(settings, "embedding_api_key", "test-key")
    monkeypatch.setattr(settings, "embedding_dim", 4)
    monkeypatch.setattr(settings, "embedding_model", "test-model")
    fake = FakeCollection(metadata=indexer.collection_metadata())
    monkeypatch.setattr(indexer, "get_collection", lambda rebuild=False: fake)
    monkeypatch.setattr(
        indexer.embedding_client,
        "embed_documents",
        lambda texts: [[0.1, 0.2, 0.3, 0.4] for _ in texts],
    )

    c1 = _chunk("policy::a", "alpha", "h1")
    c2 = _chunk("policy::b", "beta", "h1")

    first = indexer.rebuild_index(chunks=[c1, c2])
    assert (first["added"], first["updated"], first["skipped"], first["deleted"]) == (2, 0, 0, 0)
    assert set(fake.rows) == {"policy::a", "policy::b"}

    second = indexer.rebuild_index(chunks=[c1, c2])
    assert (second["added"], second["updated"], second["skipped"]) == (0, 0, 2)

    changed = replace(c2, text="beta v2", content_hash="h2")
    third = indexer.rebuild_index(chunks=[c1, changed])
    assert (third["added"], third["updated"], third["skipped"]) == (0, 1, 1)
    assert fake.rows["policy::b"][1] == "beta v2"

    fourth = indexer.rebuild_index(chunks=[c1])
    assert fourth["deleted"] == 1
    assert set(fake.rows) == {"policy::a"}


def test_indexer_rebuilds_when_embedding_model_changes(monkeypatch):
    monkeypatch.setattr(settings, "embedding_enabled", True)
    monkeypatch.setattr(settings, "embedding_api_key", "test-key")
    monkeypatch.setattr(settings, "embedding_dim", 4)
    monkeypatch.setattr(settings, "embedding_model", "new-model")
    fake = FakeCollection(
        metadata={
            "hnsw:space": "cosine",
            "embedding_model": "old-model",
            "embedding_dim": "4",
            "schema_version": indexer.INDEX_SCHEMA_VERSION,
        }
    )
    fake.rows["policy::a"] = ([0.0] * 4, "alpha", {"content_hash": "h1"})
    monkeypatch.setattr(indexer, "get_collection", lambda rebuild=False: fake)
    monkeypatch.setattr(
        indexer.embedding_client,
        "embed_documents",
        lambda texts: [[0.1, 0.2, 0.3, 0.4] for _ in texts],
    )

    report = indexer.rebuild_index(chunks=[_chunk("policy::a", "alpha", "h1")])
    assert report["updated"] == 1
    assert fake.modified
    assert fake.metadata["embedding_model"] == "new-model"


def test_indexer_dry_run_does_not_need_embedding(monkeypatch):
    monkeypatch.setattr(settings, "embedding_enabled", False)
    monkeypatch.setattr(settings, "embedding_api_key", "")
    report = indexer.rebuild_index(dry_run=True, chunks=[_chunk("policy::a")])
    assert report["chunks"] == 1
    assert report["added"] == 0


class FakeQueryCollection:
    def __init__(self, result):
        self.result = result
        self.last_kwargs = None

    def query(self, **kwargs):
        self.last_kwargs = kwargs
        return self.result


def _semantic_settings(monkeypatch):
    monkeypatch.setattr(settings, "chroma_enabled", True)
    monkeypatch.setattr(settings, "embedding_enabled", True)
    monkeypatch.setattr(settings, "embedding_api_key", "test-key")
    monkeypatch.setattr(settings, "embedding_dim", 4)
    monkeypatch.setattr(settings, "embedding_model", "test-model")
    monkeypatch.setattr(settings, "semantic_min_score", 0.35)
    monkeypatch.setattr(semantic.embedding_client, "embed_query", lambda text: [0.1] * 4)


def test_semantic_search_filters_and_threshold(monkeypatch):
    _semantic_settings(monkeypatch)
    result = {
        "ids": [["policy::a", "policy::b", "policy::c"]],
        "metadatas": [[
            {"doc_type": "policy", "policy_ref": "a", "problem_types": "质量问题", "ticket_types": "exchange"},
            {"doc_type": "policy", "policy_ref": "b", "problem_types": "退换货申请", "ticket_types": "exchange"},
            {"doc_type": "policy", "policy_ref": "c", "problem_types": "质量问题", "ticket_types": "return_refund"},
        ]],
        "documents": [["doc a", "doc b", "doc c"]],
        "distances": [[0.1, 0.2, 0.5]],
    }
    fake = FakeQueryCollection(result)
    monkeypatch.setattr(semantic, "_collection_ready", lambda: fake)

    hits = semantic.search_policies("坏了能换吗", problem_type="质量问题", ticket_type="exchange")
    assert [hit.ref_id for hit in hits] == ["a"]
    assert hits[0].score > 0.8
    assert fake.last_kwargs["where"] == {"doc_type": "policy"}

    # 阈值过滤掉 c（cosine distance 0.5 -> score 0.5 仍 > 0.35），只留下匹配项
    hits_all = semantic.search_policies("坏了能换吗")
    assert [hit.ref_id for hit in hits_all] == ["a", "b", "c"]


def test_semantic_script_filter_excludes_comfort_and_gate_mismatch(monkeypatch):
    _semantic_settings(monkeypatch)
    result = {
        "ids": [["script::comfort", "script::gate-reject", "script::ok"]],
        "metadatas": [[
            {"doc_type": "script", "script_id": "comfort", "comfort_role": "skeleton", "gate_verdict": "comfort"},
            {"doc_type": "script", "script_id": "gate-reject", "gate_verdict": "reject", "problem_type": "通用", "ticket_type": "reject"},
            {"doc_type": "script", "script_id": "ok", "problem_type": "质量问题", "ticket_type": "exchange"},
        ]],
        "documents": [["", "", ""]],
        "distances": [[0.1, 0.1, 0.2]],
    }
    fake = FakeQueryCollection(result)
    monkeypatch.setattr(semantic, "_collection_ready", lambda: fake)

    hits = semantic.search_scripts("东西坏了想换", problem_type="质量问题", ticket_type="exchange")
    assert [hit.ref_id for hit in hits] == ["ok"]


def test_semantic_degrades_on_error(monkeypatch):
    _semantic_settings(monkeypatch)
    monkeypatch.setattr(semantic, "_collection_ready", lambda: None)
    assert semantic.search_policies("任意") == []

    class BrokenCollection:
        def query(self, **kwargs):
            raise RuntimeError("chroma down")

    monkeypatch.setattr(semantic, "_collection_ready", lambda: BrokenCollection())
    assert semantic.search_scripts("坏了") == []


def test_semantic_skips_when_embedding_model_mismatch(monkeypatch):
    monkeypatch.setattr(settings, "chroma_enabled", True)
    monkeypatch.setattr(settings, "embedding_enabled", True)
    monkeypatch.setattr(settings, "embedding_api_key", "test-key")
    monkeypatch.setattr(settings, "embedding_dim", 4)
    monkeypatch.setattr(settings, "embedding_model", "new-model")

    class MismatchCollection:
        metadata = {"embedding_model": "old-model", "embedding_dim": "4"}

    class FakeClient:
        def get_collection(self, name):
            return MismatchCollection()

    monkeypatch.setattr(semantic, "get_chroma_client", lambda: FakeClient())
    assert semantic._collection_ready() is None


def test_format_policy_context_truncates():
    hits = [
        semantic.SemanticHit(
            chunk_id="policy::a",
            doc_type="policy",
            ref_id="a",
            score=0.9,
            metadata={"policy_ref": "a"},
            text="很长" * 200,
        )
    ]
    text = semantic.format_policy_context(hits, max_chars=1200, per_hit_chars=50)
    assert text.startswith("- [a] ")
    assert len(text) <= 60
    assert text.endswith("…")


def test_classify_problem_injects_policy_context(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    captured = {}

    def fake_chat_json(system_prompt, user_prompt, temperature=None):
        captured["system"] = system_prompt
        captured["user"] = user_prompt
        return SimpleNamespace(
            data={
                "intent": "after_sale",
                "problem_type": "质量问题",
                "action": "换货",
                "confidence": 0.9,
                "human_damage": None,
                "severity": None,
                "target_spec": None,
                "scope_items": [],
                "scope_confidence": 0,
                "scope_conflict": False,
                "reason": "质量问题换货",
            },
            model="test-model",
            prompt_tokens=10,
            completion_tokens=5,
            duration_ms=3,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)
    result = classify_problem(
        "东西用两天就坏了想换一个",
        policy_context="- [15天质量问题换货] 签收15天内质量问题可换货",
    )
    assert result["problem_type"] == "质量问题"
    assert "知识库条款参考" in captured["user"]
    assert "15天质量问题换货" in captured["user"]


def test_classify_node_recalls_and_records_policy_refs(monkeypatch):
    from app.agents.classification import graph as classification_graph

    hit = semantic.SemanticHit(
        chunk_id="policy::15天质量问题换货",
        doc_type="policy",
        ref_id="15天质量问题换货",
        score=0.88,
        metadata={"policy_ref": "15天质量问题换货"},
        text="政策条款：15天质量问题换货 ...",
    )
    monkeypatch.setattr(semantic, "search_policies", lambda query: [hit])
    monkeypatch.setattr(
        semantic,
        "format_policy_context",
        lambda hits: "- [15天质量问题换货] 摘要",
    )
    captured = {}

    def fake_classify(description, expected_resolution=None, order_context=None, policy_context=None):
        captured["policy_context"] = policy_context
        return {
            "intent": "after_sale",
            "problem_type": "质量问题",
            "action": "换货",
            "confidence": 0.9,
            "source": "llm",
            "scope_items": [],
            "scope_confidence": 0,
            "scope_conflict": False,
            "llm_usage": [],
        }

    monkeypatch.setattr(classification_graph, "classify_problem", fake_classify)
    state = {
        "description": "刚收到就坏了能换吗",
        "expected_resolution": "换货",
        "order_facts": None,
    }
    result = classification_graph.classify_node(state)
    assert captured["policy_context"] == "- [15天质量问题换货] 摘要"
    assert result["classification"]["recalled_policy_refs"] == ["15天质量问题换货"]


def test_scripts_node_semantic_fallback_and_related(monkeypatch):
    from app.agents.retrieval import graph as retrieval_graph
    from app.knowledge.retriever import KnowledgeRetriever

    hits = [
        semantic.SemanticHit(
            chunk_id="script::SCR-QLTY-EXCHANGE-001",
            doc_type="script",
            ref_id="SCR-QLTY-EXCHANGE-001",
            score=0.82,
            metadata={"script_id": "SCR-QLTY-EXCHANGE-001"},
        ),
        semantic.SemanticHit(
            chunk_id="script::SCR-QLTY-RETURN-001",
            doc_type="script",
            ref_id="SCR-QLTY-RETURN-001",
            score=0.7,
            metadata={"script_id": "SCR-QLTY-RETURN-001"},
        ),
    ]
    monkeypatch.setattr(semantic, "search_scripts", lambda *args, **kwargs: hits)
    monkeypatch.setattr(KnowledgeRetriever, "get_script", lambda self, *args, **kwargs: None)

    state = {
        "description": "东西用两天就坏了想换一个",
        "expected_resolution": "换货",
        "emotion": "angry",
        "classification": {
            "problem_type": "质量问题",
            "ticket_type": "exchange",
            "policy_ref": "15天质量问题换货",
        },
        "gate": {"verdict": "allow"},
    }
    result = retrieval_graph.scripts_node(state)
    knowledge = result["knowledge"]
    assert knowledge["scripts"][0]["script_id"] == "SCR-QLTY-EXCHANGE-001"
    assert knowledge["script_fallback"]["script_id"] == "SCR-QLTY-EXCHANGE-001"
    assert knowledge["related_scripts"][0]["script_id"] == "SCR-QLTY-RETURN-001"


def test_reply_writer_uses_description_and_related_styles(monkeypatch):
    monkeypatch.setattr(settings, "llm_api_key", "test-key")
    captured = {}

    def fake_chat_json(system_prompt, user_prompt, temperature=None):
        captured["user"] = user_prompt
        return SimpleNamespace(
            data={"reply": "已收到您的反馈，我们马上帮您核实处理。"},
            model="test-model",
            prompt_tokens=10,
            completion_tokens=5,
            duration_ms=3,
        )

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)
    knowledge = {
        "policy": {"body": "政策正文"},
        "scripts": [
            {
                "script_id": "SCR-QLTY-EXCHANGE-001",
                "title": "质量问题 · 换货",
                "template": "亲，已核实...",
                "metadata": {
                    "scene_desc": "签收15天内质量问题换货",
                    "tone": "先安抚，再给结论",
                },
            }
        ],
        "related_scripts": [
            {
                "script_id": "SCR-QLTY-RETURN-001",
                "title": "质量问题 · 退货退款",
                "scene_desc": "签收15天内质量问题退货退款",
                "tone": "明确、负责任",
            }
        ],
    }
    result = reply_writer.write_reply(
        {"problem_type": "质量问题"},
        {"shipping_status": "delivered", "product_names": ["无线耳机"]},
        {
            "ticket_type": "exchange",
            "freight_payer": "merchant",
            "sla_hours": 24,
            "need_human": False,
            "policy_ref": "15天质量问题换货",
            "reason": "质量问题换货",
        },
        emotion="angry",
        knowledge=knowledge,
        description="刚收到耳机就坏了，想换一个新的",
    )
    assert result["source"] == "llm"
    prompt = captured["user"]
    assert "用户原话：刚收到耳机就坏了，想换一个新的" in prompt
    assert "话术风格要求" in prompt
    assert "签收15天内质量问题换货" in prompt
    assert "同类场景表达参考" in prompt
    assert "SCR-QLTY-RETURN-001" not in prompt
    assert "用户比较生气" in prompt
