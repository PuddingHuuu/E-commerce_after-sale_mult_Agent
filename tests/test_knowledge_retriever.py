from app.knowledge.loader import load_knowledge
from app.knowledge.retriever import get_retriever
from tests.data_counts import POLICY_REF_COUNT, PRODUCT_COUNT


def test_knowledge_index_counts():
    data = load_knowledge()
    assert len({doc.policy_ref for doc in data.policies}) == POLICY_REF_COUNT
    assert len(data.scripts) == 33
    assert len(data.compensation) == 10
    assert len(data.product_docs) == PRODUCT_COUNT


def test_exact_and_keyword_retrieval():
    retriever = get_retriever()

    policy = retriever.get_policy("保修规则")
    assert policy is not None
    assert policy["path"] == "policies/10-quality.md"

    results = retriever.search_policies("保修 维修")
    assert any(item["policy_ref"] == "保修规则" for item in results)

    script = retriever.get_script("质量问题", "repair", policy_ref="保修规则")
    assert script["script_id"] == "SCR-QLTY-REPAIR-001"

    vague = retriever.get_script("其他", "reject", policy_ref="申请不合规")
    assert vague["script_id"] == "SCR-REJ-VAGUE-001"

    compensation = retriever.get_compensation(ticket_type="repair", policy_ref="保修规则")
    assert compensation["rule_id"] == "COMP-QLTY-REPAIR-001"
    assert retriever.get_compensation(ticket_type="reject", policy_ref="申请不合规") is None

    product_docs = retriever.get_product_docs([1001])
    assert len(product_docs) == 1
    assert product_docs[0]["product_id"] == 1001
