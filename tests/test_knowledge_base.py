import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXPECTED_POLICY_REFS = {
    "合规底线",
    "破损·严重",
    "15天质量问题换货",
    "用户诉求不明确",
    "保修规则",
    "超保修期",
    "人为损坏不予保修",
    "订单尚未签收",
    "缺少签收时间",
    "尚未签收",
    "发错货→退货退款",
    "发错货→优先补发",
    "特殊商品不支持退换",
    "超过7天无理由",
    "不满足完好标准",
    "7天无理由",
    "订单尚未发货",
    "签收状态存疑",
    "物流停滞",
    "物流异常→退款",
    "物流跟进",
    "货已发出",
    "催发货",
    "订单修改",
    "未发货退款",
    "履约诉求不明确",
    "发票规则",
    "申请不合规",
    "规则未覆盖",
    "未付款取消",
    "订单状态不允许",
    "需补充信息",
    "用户主动要求转人工",
    "在途退货退款",
    "订单在途",
    "情绪安抚",
}


def test_knowledge_base_covers_all_policy_refs():
    policy_files = sorted((ROOT / "knowledge_base" / "policies").glob("*.md"))
    assert policy_files, "knowledge_base/policies 下没有条款文件"

    found: set[str] = set()
    for path in policy_files:
        text = path.read_text(encoding="utf-8")
        found.update(
            match.strip()
            for match in re.findall(r"^- policy_ref:\s*(.+)$", text, re.MULTILINE)
        )

    missing = EXPECTED_POLICY_REFS - found
    assert not missing, f"以下 policy_ref 缺少知识库条款：{sorted(missing)}"


TICKET_TYPES = {
    "refund_only", "return_refund", "exchange", "repair",
    "logistics", "urge_shipment", "order_modify", "cancel_order",
    "invoice", "reject", "clarify", "comfort", "other",
}
FREIGHT_PAYERS = {"merchant", "buyer", "insurance", "none"}


def test_policy_refs_unique_and_metadata_normalized():
    from app.knowledge.loader import load_knowledge

    data = load_knowledge()
    refs = [doc.policy_ref for doc in data.policies]
    duplicates = sorted({ref for ref in refs if refs.count(ref) > 1})
    assert not duplicates, f"policy_ref 存在重复定义：{duplicates}"

    for doc in data.policies:
        tokens = {
            part.strip()
            for part in str(doc.metadata.get("ticket_types") or "").split("/")
            if part.strip()
        }
        assert tokens, f"{doc.policy_ref} 缺少 ticket_types"
        assert tokens <= TICKET_TYPES, f"{doc.policy_ref} ticket_types 非规范：{sorted(tokens - TICKET_TYPES)}"
        freight = str(doc.metadata.get("freight_payer") or "").strip()
        assert freight in FREIGHT_PAYERS, f"{doc.policy_ref} freight_payer 非规范：{freight}"
        assert "**适用条件**" in doc.body, f"{doc.policy_ref} 缺少适用条件"
        assert "**处理结论**" in doc.body, f"{doc.policy_ref} 缺少处理结论"


def test_scripts_and_compensation_references_exist():
    from app.knowledge.loader import load_knowledge

    data = load_knowledge()
    policy_refs = {doc.policy_ref for doc in data.policies}
    script_ids = [script.script_id for script in data.scripts]
    assert len(script_ids) == len(set(script_ids)), "script_id 存在重复"
    rule_ids = [rule.rule_id for rule in data.compensation]
    assert len(rule_ids) == len(set(rule_ids)), "rule_id 存在重复"

    for script in data.scripts:
        for part in str(script.metadata.get("policy_ref") or "").split("/"):
            ref = part.strip()
            if ref:
                assert ref in policy_refs, f"{script.script_id} 引用未知 policy_ref：{ref}"

    for rule in data.compensation:
        for part in str(rule.data.get("policy_ref") or "").split("/"):
            ref = part.strip()
            if ref:
                assert ref in policy_refs, f"{rule.rule_id} 引用未知 policy_ref：{ref}"
        for script_id in rule.data.get("script_refs") or []:
            assert script_id in set(script_ids), f"{rule.rule_id} 引用未知 script_id：{script_id}"


def test_policy_py_policy_refs_are_documented():
    from app.knowledge.loader import load_knowledge

    policy_refs = {doc.policy_ref for doc in load_knowledge().policies}
    source = (ROOT / "app" / "order_ops" / "policy.py").read_text(encoding="utf-8")
    used = set(re.findall(r'_(?:reject|human)\(\s*"([^"]+)"', source))
    used |= set(
        re.findall(
            r'Decision\(\s*"[^"]+"\s*,\s*"[^"]+"\s*,\s*[\d.]+\s*,\s*(?:True|False)\s*,\s*"([^"]+)"',
            source,
            re.DOTALL,
        )
    )
    assert used, "未能从 policy.py 提取 policy_ref"
    missing = sorted(used - policy_refs)
    assert not missing, f"order_ops/policy.py 引用了知识库不存在的 policy_ref：{missing}"
