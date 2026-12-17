from app.agents.clarify import build_clarify_reply, normalize_needed_info
from app.agents.reply_writer import write_reply


def test_build_clarify_reply_states_info_and_submit_form():
    reply = build_clarify_reply("请提供新的收货地址，包含省市区和详细地址")
    assert "请提供新的收货地址，包含省市区和详细地址" in reply
    assert "补充信息" in reply
    assert "提交补充信息" in reply


def test_build_clarify_reply_ignores_template_without_placeholder():
    reply = build_clarify_reply(
        "请说明具体要退的商品和数量",
        "亲，已核实订单还未付款，请确认取消还是继续支付。",
    )
    assert "请说明具体要退的商品和数量" in reply
    assert "补充信息" in reply
    assert "提交补充信息" in reply


def test_normalize_needed_info_falls_back_for_generic_placeholder():
    assert normalize_needed_info("需补充信息") == normalize_needed_info("")
    assert normalize_needed_info("请补充地址。") == "请补充地址"


def test_write_reply_clarify_uses_deterministic_template():
    result = write_reply(
        {"problem_type": "订单履约"},
        {"shipping_status": "unshipped"},
        {
            "ticket_type": "clarify",
            "policy_ref": "需补充信息",
            "reason": "请提供新的收货地址，包含省市区、详细地址，最好同时提供收货人和电话。",
            "freight_payer": "none",
            "sla_hours": 0,
            "need_human": False,
        },
        knowledge={
            "scripts": [
                {
                    "script_id": "SCR-COM-CLARIFY-001",
                    "template": (
                        "为了更准确地帮您处理，请在页面下方「补充信息」中补充说明：{needed_info}。"
                        "填写后点击「提交补充信息」，系统会继续为您处理。"
                    ),
                }
            ]
        },
    )
    assert result["source"] == "template"
    assert result["model"] == "clarify-template"
    assert "收货地址" in result["reply"]
    assert "提交补充信息" in result["reply"]
