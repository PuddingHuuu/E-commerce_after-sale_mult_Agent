---
doc_type: script
domain: 质量问题
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 质量问题话术

引用政策：`knowledge_base/policies/10-quality.md`。

## 质量问题 · 换货

- script_id: SCR-QLTY-EXCHANGE-001
- doc_type: script
- scene: 质量问题 / exchange / 建议阶段
- emotion: calm / angry / anxious
- policy_ref: 15天质量问题换货
- variables: order_no, product_name, days_since_sign, sla_hours, freight_text
- tone: 先安抚，再给结论
- max_length: 150
- forbidden: 承诺额外赔偿；承诺具体到货时间

**模板**

```text
亲，已核实您的订单 {order_no}，商品是「{product_name}」，签收第 {days_since_sign} 天。
该情况属于质量问题，符合换货条件，可以为您安排换货，{freight_text}，预计 {sla_hours} 小时内处理完成。
```

## 质量问题 · 退货退款

- script_id: SCR-QLTY-RETURN-001
- doc_type: script
- scene: 质量问题 / return_refund / 建议阶段
- emotion: calm / angry / anxious
- policy_ref: 15天质量问题换货
- variables: order_no, product_name, days_since_sign, sla_hours, freight_text
- tone: 明确、负责任
- max_length: 150
- forbidden: 承诺政策之外的补偿

**模板**

```text
亲，已核实您的订单 {order_no}，商品是「{product_name}」，签收第 {days_since_sign} 天。
该情况属于质量问题，符合退货退款条件，可以为您登记，{freight_text}，预计 {sla_hours} 小时内处理完成。
```

## 质量问题 · 保修维修

- script_id: SCR-QLTY-REPAIR-001
- doc_type: script
- scene: 质量问题 / repair / 建议阶段
- emotion: calm / anxious
- policy_ref: 保修规则
- variables: order_no, product_name, sla_hours, freight_text
- tone: 专业、说明流程
- max_length: 150
- forbidden: 承诺维修一定成功；承诺免费更换新机

**模板**

```text
亲，已核实您的订单 {order_no}，「{product_name}」目前仍在保修期内。
我们可以为您安排维修，{freight_text}，预计 {sla_hours} 小时内给出检测和处理方案。
```

## 质量问题 · 超保修 / 人为损坏

- script_id: SCR-QLTY-REJECT-001
- doc_type: script
- scene: 质量问题 / reject / 已驳回
- emotion: calm / angry
- policy_ref: 超保修期 / 人为损坏不予保修
- variables: product_name
- tone: 抱歉、给出替代方案
- max_length: 150
- forbidden: 承诺免费维修；指责用户

**模板**

```text
很抱歉，「{product_name}」的情况已超出免费保修范围。按平台规则，我们可以为您提供付费维修方案，具体费用需要检测后确认。如果您愿意，也可以帮您转接人工客服进一步沟通。
```

## 质量问题 · 信息不足转人工

- script_id: SCR-QLTY-HUMAN-001
- doc_type: script
- scene: 质量问题 / other / 转人工
- emotion: any
- policy_ref: 缺少签收时间 / 用户诉求不明确
- variables: none
- tone: 安抚、说明需要核实
- max_length: 100
- forbidden: 暴露内部判断逻辑

**模板**

```text
您反馈的情况需要进一步核实签收时间和商品状态，这边已为您转接人工客服，请稍等。
```
