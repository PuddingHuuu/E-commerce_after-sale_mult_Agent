---
domain: 发错货
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 发错货

## 尚未签收

- policy_ref: 尚未签收
- problem_types: 发错货
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

用户反馈发错货，但订单尚未签收/送达，无法确认实际收到的商品。

**处理结论**

转人工核实物流状态和包裹内容。

## 发错货→退货退款

- policy_ref: 发错货→退货退款
- problem_types: 发错货
- ticket_types: return_refund
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

已签收，确认收到的商品与订单不一致（SKU、颜色、规格、数量错误），用户要求退货退款。

**处理结论**

- 退货退款
- 运费由商家承担
- 24 小时内处理

**话术要点**

- 承认发错货给用户带来不便
- 说明退回运费由商家承担

## 发错货→优先补发

- policy_ref: 发错货→优先补发
- problem_types: 发错货
- ticket_types: exchange
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

已签收，确认发错货，用户未明确要求退款，或希望尽快收到正确商品。

**处理结论**

- 优先补发正确商品
- 24 小时内发出
- 运费由商家承担

**例外边界**

- 定制商品印错字、图案或尺寸做错，属于质量问题，不是发错货
- 用户自己选错尺码/颜色，属于退换货申请，不是发错货
