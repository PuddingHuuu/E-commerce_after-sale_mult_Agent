---
doc_type: script
domain: 订单履约
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 订单履约话术

引用政策：`knowledge_base/policies/50-order-fulfillment.md`。

## 催发货

- script_id: SCR-FUL-URGE-001
- doc_type: script
- scene: 订单履约 / urge_shipment / 建议阶段
- scene_desc: 订单尚未发货，用户催促尽快发货，通知仓库加急并回复预计发货时间
- user_phrases: 什么时候发货；催发货；快点发；怎么还没发；赶紧发货
- emotion: anxious / angry
- policy_ref: 催发货
- variables: order_no, product_name, estimate_ship_time, sla_hours
- tone: 共情、给出预计时间
- max_length: 120
- forbidden: 承诺具体物流时效；承诺赔偿

**模板**

```text
亲，让您久等了。已核实订单 {order_no} 的「{product_name}」还未发出，可以通知仓库加急处理，
预计 {estimate_ship_time} 前发出，{sla_hours} 小时内会同步发货进展。
```

## 订单修改 · 人工核实

- script_id: SCR-FUL-MODIFY-001
- doc_type: script
- scene: 订单履约 / order_modify / 建议阶段
- scene_desc: 未发货订单需要修改收货地址、收货人或商品规格，需人工拦截核实后确认
- user_phrases: 改地址；换成别的颜色尺码；改收货人；地址写错了；想改规格
- emotion: anxious
- policy_ref: 订单修改
- variables: order_no, modify_content, sla_hours
- tone: 稳重、说明拦截风险
- max_length: 120
- forbidden: 承诺一定修改成功

**模板**

```text
亲，已收到您修改订单 {order_no} 的需求（{modify_content}）。
由于订单需要人工拦截核实，这边已为您转接处理，预计 {sla_hours} 小时内确认修改结果。
```

## 未发货退款

- script_id: SCR-FUL-CANCEL-001
- doc_type: script
- scene: 订单履约 / refund_only / 建议阶段
- scene_desc: 订单已付款但尚未发货，用户要求取消订单并原路退款
- user_phrases: 还没发货不想要了退款；未发货取消；申请退款；不要了取消订单
- emotion: calm / angry
- policy_ref: 未发货退款
- variables: order_no, product_name, refund_amount, sla_hours
- tone: 干脆、明确
- max_length: 120
- forbidden: 承诺具体到账时间

**模板**

```text
亲，已核实订单 {order_no} 的「{product_name}」尚未发出。
可以为您取消订单并登记原路退款（{refund_amount} 元），预计 {sla_hours} 小时内处理完成。
```

## 未付款取消

- script_id: SCR-FUL-CANCEL-UNPAID-001
- doc_type: script
- scene: 订单履约 / cancel_order / 建议阶段
- scene_desc: 订单处于未付款状态，用户明确要求取消订单，不产生退款和扣款
- user_phrases: 没付款不想要了取消；订单还没付取消；不要了不付款了
- emotion: calm / angry
- policy_ref: 未付款取消
- variables: order_no, product_name
- tone: 干脆、明确
- max_length: 120
- forbidden: 承诺退款；承诺具体到账时间

**模板**

```text
亲，已核实订单 {order_no} 的「{product_name}」尚未付款。本次取消不会产生任何扣款，
可以为您取消订单，确认后订单将关闭，您可以重新下单。
```

## 未付款待确认

- script_id: SCR-FUL-CLARIFY-UNPAID-001
- doc_type: script
- scene: 订单履约 / clarify / 需澄清
- scene_desc: 订单未付款且用户表达不明确，引导确认是取消订单还是继续支付
- user_phrases: 这个未付款订单怎么办；没付款的订单怎么处理
- emotion: any
- policy_ref: 需补充信息
- variables: order_no, product_name
- tone: 礼貌、给两个明确选项
- max_length: 120
- forbidden: 替用户猜测；承诺退款

**模板**

```text
亲，已核实订单 {order_no} 的「{product_name}」目前还未付款。
请确认您是要取消订单，还是完成支付后继续发货？收到回复后我们会尽快为您处理。
```

## 已发货或诉求不明 · 转人工

- script_id: SCR-FUL-HUMAN-001
- doc_type: script
- scene: 订单履约 / other / 转人工
- scene_desc: 订单已发货后的修改或取消诉求，或未发货但诉求不明确，转人工确认
- user_phrases: 已经发货了想改地址；发货了还能取消吗；订单需求没说清；帮我人工确认一下
- emotion: any
- policy_ref: 货已发出 / 履约诉求不明确
- variables: none
- tone: 礼貌、说明需要确认
- max_length: 100
- forbidden: 替用户猜测诉求

**模板**

```text
您反馈的订单需求需要人工进一步确认，这边已为您转接人工客服，请稍等。
```
