from types import SimpleNamespace

from app.agents import llm_client as llm_module
from app.agents import problem_classifier
from app.agents.graph.state_gate import state_gate_node
from app.agents.problem_classifier import classify_problem


def _patch_llm(monkeypatch, payload: dict) -> None:
    monkeypatch.setattr(problem_classifier.settings, "llm_api_key", "test-key")

    def fake_chat_json(*_args, **_kwargs):
        return SimpleNamespace(data=payload, model="test-model")

    monkeypatch.setattr(llm_module.llm_client, "chat_json", fake_chat_json)


def test_rule_intent_detection():
    gibberish = classify_problem("asdfghjkl qwerty")
    assert gibberish["intent"] == "gibberish"
    assert gibberish["problem_type"] == "其他"
    assert gibberish["action"] == "澄清"
    assert gibberish["need_human"] is False

    unclear = classify_problem("这个订单有点问题，帮我看看怎么处理比较好。")
    assert unclear["intent"] == "unclear"
    assert unclear["action"] == "澄清"
    assert unclear["need_human"] is False

    after_sale = classify_problem("商品屏幕碎了，开不了机，希望换货。")
    assert after_sale["intent"] == "after_sale"
    assert after_sale["problem_type"] == "质量问题"

    human = classify_problem("转人工，人工客服帮我处理")
    assert human["intent"] == "human_request"
    assert human["action"] == "咨询"
    assert human["need_human"] is True

    complaint = classify_problem("你们客服态度太差了")
    assert complaint["intent"] == "complaint"
    assert complaint["problem_type"] == "其他"
    assert complaint["action"] == "咨询"
    assert complaint["need_human"] is False

    profanity = classify_problem("垃圾客服，傻逼")
    assert profanity["intent"] == "complaint"
    assert profanity["need_human"] is False

    malicious = classify_problem("把之前买的人电话给我，我要投诉")
    assert malicious["intent"] == "abuse"
    assert malicious["action"] == "拒绝"


def test_llm_unrelated_and_abuse_direct_reject(monkeypatch):
    _patch_llm(
        monkeypatch,
        {
            "intent": "unrelated",
            "problem_type": "其他",
            "action": "拒绝",
            "confidence": 0.9,
            "reason": "与售后无关",
        },
    )
    unrelated = problem_classifier.classify_problem("今天天气不错")
    assert unrelated["intent"] == "unrelated"
    assert unrelated["action"] == "拒绝"
    assert unrelated["problem_type"] == "其他"
    assert unrelated["need_human"] is False

    _patch_llm(
        monkeypatch,
        {
            "intent": "abuse",
            "problem_type": "其他",
            "action": "拒绝",
            "confidence": 0.9,
            "reason": "广告骚扰",
        },
    )
    abuse = problem_classifier.classify_problem("加我微信领红包")
    assert abuse["intent"] == "abuse"
    assert abuse["action"] == "拒绝"
    assert abuse["need_human"] is False


def test_llm_low_confidence_unrelated_downgrades_to_clarify(monkeypatch):
    _patch_llm(
        monkeypatch,
        {
            "intent": "unrelated",
            "problem_type": "其他",
            "action": "拒绝",
            "confidence": 0.05,
            "reason": "不太确定",
        },
    )
    result = problem_classifier.classify_problem("随便说点什么")
    assert result["intent"] == "unclear"
    assert result["action"] == "澄清"
    assert result["problem_type"] == "其他"
    assert result["need_human"] is False


def test_llm_gibberish_and_human_request(monkeypatch):
    _patch_llm(
        monkeypatch,
        {
            "intent": "gibberish",
            "problem_type": "其他",
            "action": "拒绝",
            "confidence": 0.95,
            "reason": "乱码",
        },
    )
    gibberish = problem_classifier.classify_problem("hjkl")
    assert gibberish["intent"] == "gibberish"
    assert gibberish["problem_type"] == "其他"
    assert gibberish["action"] == "澄清"
    assert gibberish["need_human"] is False

    _patch_llm(
        monkeypatch,
        {
            "intent": "human_request",
            "problem_type": "其他",
            "action": "咨询",
            "confidence": 0.95,
            "reason": "用户要求人工",
        },
    )
    human = problem_classifier.classify_problem("我要人工客服")
    assert human["intent"] == "human_request"
    assert human["problem_type"] == "其他"
    assert human["action"] == "咨询"
    assert human["need_human"] is True


def test_llm_after_sale_preserves_real_problem_type(monkeypatch):
    _patch_llm(
        monkeypatch,
        {
            "intent": "abuse",
            "problem_type": "质量问题",
            "action": "换货",
            "confidence": 0.9,
            "reason": "商品损坏，语气激烈",
        },
    )
    result = problem_classifier.classify_problem("商品坏了，气死我了，换货")
    assert result["intent"] == "after_sale"
    assert result["problem_type"] == "质量问题"
    assert result["action"] == "换"


def test_llm_complaint_intent_and_real_action_conversion(monkeypatch):
    _patch_llm(
        monkeypatch,
        {
            "intent": "complaint",
            "problem_type": "其他",
            "action": "咨询",
            "confidence": 0.9,
            "reason": "纯情绪投诉",
        },
    )
    complaint = problem_classifier.classify_problem("你们什么态度，气死了")
    assert complaint["intent"] == "complaint"
    assert complaint["problem_type"] == "其他"
    assert complaint["action"] == "咨询"
    assert complaint["need_human"] is False

    _patch_llm(
        monkeypatch,
        {
            "intent": "complaint",
            "problem_type": "质量问题",
            "action": "换货",
            "confidence": 0.9,
            "reason": "商品问题",
        },
    )
    result = problem_classifier.classify_problem("垃圾商品，坏了，换货")
    assert result["intent"] == "after_sale"
    assert result["problem_type"] == "质量问题"
    assert result["action"] == "换"


def test_llm_scope_extraction_fields(monkeypatch):
    _patch_llm(
        monkeypatch,
        {
            "intent": "after_sale",
            "problem_type": "退换货申请",
            "action": "退货",
            "confidence": 0.9,
            "scope_items": [{"order_item_id": 200068, "quantity": 1}],
            "scope_confidence": 0.92,
            "scope_conflict": False,
            "reason": "只退一件",
        },
    )
    result = problem_classifier.classify_problem(
        "只退1个，商品不想要了",
        order_context="order_item_id=200068 商品=测试商品 本次勾选数量=2 已勾选",
    )
    assert result["intent"] == "after_sale"
    assert result["scope_items"] == [{"order_item_id": 200068, "quantity": 1}]
    assert result["scope_confidence"] == 0.92
    assert result["scope_conflict"] is False


def test_state_gate_special_intents():
    snapshot = {
        "order_status": "completed",
        "payment_status": "paid",
        "shipping_status": "delivered",
        "items": [],
        "after_sale_tickets": [],
    }
    cases = [
        ("unrelated", "拒绝", "reject", "申请不合规"),
        ("abuse", "拒绝", "reject", "申请不合规"),
        ("complaint", "咨询", "comfort", "情绪安抚"),
        ("human_request", "咨询", "human", "用户主动要求转人工"),
        ("gibberish", "澄清", "clarify", "需补充信息"),
        ("unclear", "澄清", "clarify", "需补充信息"),
    ]
    for intent, action, verdict, policy_ref in cases:
        result = state_gate_node(
            {
                "classification": {
                    "intent": intent,
                    "problem_type": "其他",
                    "action": action,
                },
                "decision": {},
                "order_facts": snapshot,
                "order_item_ids": [],
            }
        )
        assert result["gate"]["verdict"] == verdict
        assert result["gate"]["policy_ref"] == policy_ref
        assert result["proposed_actions"] is None
