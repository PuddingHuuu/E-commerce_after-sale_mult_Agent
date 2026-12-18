---
doc_type: script
domain: 发错货
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 发错货话术

引用政策：`knowledge_base/policies/20-wrong-item.md`。

## 发错货 · 优先补发

- script_id: SCR-WRONG-EXCHANGE-001
- doc_type: script
- scene: 发错货 / exchange / 建议阶段
- scene_desc: 已签收发现发错货，优先补发正确商品，运费商家承担
- user_phrases: 发错货了要补发；颜色发错了；型号发错了；发的不是我买的；少发漏发了
- emotion: calm / angry
- policy_ref: 发错货→优先补发
- variables: order_no, product_name, sku_spec, sla_hours, freight_text
- tone: 认错、尽快解决
- max_length: 150
- forbidden: 推卸责任；承诺具体物流时效

**模板**

```text
亲，非常抱歉，核实到您的订单 {order_no} 确实发错了商品（订单为「{product_name} / {sku_spec}」）。
可以为您安排补发正确商品，{freight_text}，预计 {sla_hours} 小时内发出，请您留意物流信息。
```

## 发错货 · 退货退款

- script_id: SCR-WRONG-RETURN-001
- doc_type: script
- scene: 发错货 / return_refund / 建议阶段
- scene_desc: 已签收发现发错货，用户要求退货退款，运费商家承担
- user_phrases: 发错货了要退货退款；收到的东西不是我买的想退；寄错商品了要退
- emotion: calm / angry
- policy_ref: 发错货→退货退款
- variables: order_no, product_name, sla_hours, freight_text
- tone: 认错、承担运费
- max_length: 150
- forbidden: 让用户承担退回运费

**模板**

```text
亲，非常抱歉，核实到订单 {order_no} 的商品「{product_name}」发错了。
可以为您登记退货退款，{freight_text}，预计 {sla_hours} 小时内处理完成。给您带来不便，实在抱歉。
```

## 发错货 · 未签收核实

- script_id: SCR-WRONG-HUMAN-001
- doc_type: script
- scene: 发错货 / other / 转人工
- scene_desc: 用户反馈发错货但订单尚未签收，需人工核实物流和包裹状态
- user_phrases: 还没收到就说发错货了；发错货但物流没签收；包裹还没到说发错了
- emotion: any
- policy_ref: 尚未签收
- variables: none
- tone: 礼貌、说明需核实
- max_length: 100
- forbidden: 提前认定发错货

**模板**

```text
您反馈的发错货问题需要先核实物流和包裹状态，这边已为您转接人工客服，请稍等。
```
