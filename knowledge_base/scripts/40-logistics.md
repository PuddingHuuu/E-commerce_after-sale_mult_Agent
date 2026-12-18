---
doc_type: script
domain: 物流未收到
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 物流话术

引用政策：`knowledge_base/policies/40-logistics.md`。

## 物流停滞 · 催件

- script_id: SCR-LOG-STALE-001
- doc_type: script
- scene: 物流未收到 / logistics / 建议阶段
- scene_desc: 已发货物流停滞超过3天，联系承运商催件并在24小时内反馈核实结果
- user_phrases: 快递不动了；物流好几天没更新；包裹卡在中转站；物流一直停滞
- emotion: anxious / angry
- policy_ref: 物流停滞
- variables: order_no, logistics_company, tracking_no, stale_days, sla_hours
- tone: 共情、给出明确动作
- max_length: 150
- forbidden: 承诺具体送达时间；承诺赔偿金额

**模板**

```text
亲，让您久等了。已核实订单 {order_no} 由{logistics_company}承运（运单号 {tracking_no}），物流已停滞 {stale_days} 天。
可以为您联系承运商催件，预计 {sla_hours} 小时内给您核实结果。
```

## 物流异常 · 丢件退款

- script_id: SCR-LOG-LOST-001
- doc_type: script
- scene: 物流未收到 / return_refund / 建议阶段
- scene_desc: 物流确认丢件或无法找回，用户要求退款，登记全额退款
- user_phrases: 快递丢件了退款；包裹找不到了；确认丢件了；物流显示丢失
- emotion: anxious / angry
- policy_ref: 物流异常→退款
- variables: order_no, product_name, refund_amount, sla_hours
- tone: 负责任、明确退款
- max_length: 150
- forbidden: 承诺具体到账时间；要求用户自行联系快递

**模板**

```text
亲，非常抱歉。已核实订单 {order_no} 的「{product_name}」确认丢件，可以为您登记全额退款（{refund_amount} 元），预计 {sla_hours} 小时内处理完成。
```

## 物流持续跟进

- script_id: SCR-LOG-TRACK-001
- doc_type: script
- scene: 物流未收到 / logistics / 建议阶段
- scene_desc: 已发货未送达但物流仍在更新，持续跟进物流并同步最新进展
- user_phrases: 帮我查物流；快递到哪了；物流一直没送到；包裹还在路上吗
- emotion: calm / anxious
- policy_ref: 物流跟进
- variables: order_no, logistics_company, tracking_no, sla_hours
- tone: 稳重、持续反馈
- max_length: 120
- forbidden: 承诺一定送达时间

**模板**

```text
亲，已为您核实订单 {order_no} 的物流（{logistics_company}，运单号 {tracking_no}）。
包裹仍在运输途中，我们会持续跟进，预计 {sla_hours} 小时内同步最新进展。
```

## 物流信息矛盾 · 转人工

- script_id: SCR-LOG-HUMAN-001
- doc_type: script
- scene: 物流未收到 / other / 转人工
- scene_desc: 订单显示未发货却反馈物流问题，或显示签收但签收状态存疑，需人工核实
- user_phrases: 显示没发货怎么有物流；显示签收了但我没收到；物流信息对不上
- emotion: any
- policy_ref: 订单尚未发货 / 签收状态存疑
- variables: none
- tone: 礼貌、说明需核实
- max_length: 100
- forbidden: 提前下结论

**模板**

```text
您反馈的物流情况需要人工核实发货和签收记录，这边已为您转接人工客服，请稍等。
```
