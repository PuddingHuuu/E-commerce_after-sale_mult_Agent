---
domain: 物流未收到
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 物流未收到

## 订单尚未发货

- policy_ref: 订单尚未发货
- problem_types: 物流未收到
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

用户描述物流问题，但订单显示尚未发货，信息矛盾。

**处理结论**

转人工核实订单实际发货状态。

## 签收状态存疑

- policy_ref: 签收状态存疑
- problem_types: 物流未收到
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

订单显示已送达，但用户表示没收到，且系统缺少签收时间或凭证。

**处理结论**

转人工核实签收凭证、快递柜记录或派送记录。

## 物流停滞

- policy_ref: 物流停滞
- problem_types: 物流未收到
- ticket_types: logistics
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

已发货，物流超过 3 天没有更新。

**处理结论**

- 先联系承运商催件
- 24 小时内反馈核实结果
- 确认丢件后再补发或退款

## 物流异常→退款

- policy_ref: 物流异常→退款
- problem_types: 物流未收到
- ticket_types: return_refund
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

物流确认丢件、错投无法找回，且用户明确要求退款。

**处理结论**

全额退款，运费由商家承担。

## 物流跟进

- policy_ref: 物流跟进
- problem_types: 物流未收到
- ticket_types: logistics
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

已发货但未送达，物流仍有更新，用户未明确要求退款。

**处理结论**

持续跟进直至送达，24 小时内同步进展。
