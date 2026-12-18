from app.knowledge.loader import load_knowledge
from app.knowledge.retriever import get_retriever
from tests.data_counts import POLICY_REF_COUNT, PRODUCT_COUNT


def test_knowledge_index_counts():
    data = load_knowledge()
    assert len({doc.policy_ref for doc in data.policies}) == POLICY_REF_COUNT
    assert len(data.scripts) == 46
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

    gate_reject = retriever.get_script(
        "质量问题",
        "reject",
        resolution="rejected",
        policy_ref="订单状态不允许",
        gate_verdict="reject",
    )
    assert gate_reject["script_id"] == "SCR-GATE-STATE-REJECT-001"

    gate_clarify = retriever.get_script(
        "其他",
        "clarify",
        policy_ref="需补充信息",
        gate_verdict="clarify",
    )
    assert gate_clarify["script_id"] == "SCR-COM-CLARIFY-001"

    gate_human = retriever.get_script(
        "其他",
        "other",
        resolution="closed",
        policy_ref="规则未覆盖",
        gate_verdict="human",
    )
    assert gate_human["script_id"] == "SCR-REJ-HANDOFF-001"

    scope_reject = retriever.get_script(
        "质量问题",
        "reject",
        resolution="rejected",
        policy_ref="商品不匹配",
    )
    assert scope_reject["script_id"] == "SCR-REJ-SCOPE-001"
    assert retriever.get_policy("商品不匹配") is not None

    gate_alternative = retriever.get_script(
        "退换货申请",
        "return_refund",
        resolution="refunded",
        policy_ref="在途退货退款",
        gate_verdict="alternative",
    )
    assert gate_alternative["script_id"] == "SCR-GATE-ALTERNATIVE-001"

    comfort = retriever.get_script_by_id("SCR-COMFORT-001")
    assert comfort is not None
    assert comfort["metadata"]["gate_verdict"] == "comfort"
    comfort_scripts = retriever.get_comfort_scripts()
    assert "SCR-COMFORT-OPEN-ANGRY-001" in comfort_scripts
    assert "SCR-COMFORT-REASSURE-SERVICE-001" in comfort_scripts
    assert retriever.get_policy("情绪安抚") is not None

    compensation = retriever.get_compensation(ticket_type="repair", policy_ref="保修规则")
    assert compensation["rule_id"] == "COMP-QLTY-REPAIR-001"
    assert retriever.get_compensation(ticket_type="reject", policy_ref="申请不合规") is None

    product_docs = retriever.get_product_docs([1001])
    assert len(product_docs) == 1
    assert product_docs[0]["product_id"] == 1001
