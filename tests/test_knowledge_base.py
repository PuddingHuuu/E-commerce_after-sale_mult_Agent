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
