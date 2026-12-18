---
domain: 质量问题
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 质量问题与保修

## 破损·严重

- policy_ref: 破损·严重
- problem_types: 质量问题
- ticket_types: exchange / return_refund
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

商品在签收时或签收后短时间内出现严重破损、碎裂、断裂、完全无法使用，且订单已送达。

**处理结论**

- 用户要求换：换货
- 用户要求退或未明确：退货退款
- 运费由商家承担，24 小时内给出处理方案

**话术要点**

- 先安抚，再说明已核实到商品严重破损
- 明确补发或全额退款，运费商家承担

**例外边界**

- 疑似用户人为损坏的，转入「人为损坏不予保修」判定
- 轻微划痕、掉漆不属于严重破损，按普通质量问题处理

## 15天质量问题换货

- policy_ref: 15天质量问题换货
- problem_types: 质量问题
- ticket_types: exchange / return_refund
- freight_payer: merchant
- sla_hours: 24
- need_human: false

**适用条件**

签收后 15 天内出现质量问题，且用户明确表达换货或退货诉求。

**处理结论**

- 诉求为换：换货
- 诉求为退：退货退款
- 运费由商家承担，24 小时内处理

**话术要点**

- 说明已核实签收时间和商品问题
- 按用户诉求给出换货或退货退款方案

**例外边界**

- 定制商品印错、做错属于制作缺陷，仍按质量问题处理，不属于发错货
- 用户只问「能不能修」「怎么修」，按保修规则处理

## 用户诉求不明确

- policy_ref: 用户诉求不明确
- problem_types: 质量问题
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

质量问题成立且仍在 15 天内，但用户没有说明是要换货还是退货。

**处理结论**

转人工确认用户诉求，不替用户猜测处置方式。

## 保修规则

- policy_ref: 保修规则
- problem_types: 质量问题
- ticket_types: repair
- freight_payer: merchant
- sla_hours: 48
- need_human: false

**适用条件**

签收超过 15 天，但仍在保修期内；类目默认保修期见 `order_ops/policy.py` 的 `DEFAULT_WARRANTY_MONTHS`。

**处理结论**

- 安排维修
- 往返运费由商家承担
- 48 小时内处理

**话术要点**

- 说明已核实订单在保修期内
- 引导用户寄修或安排上门维修

## 超保修期

- policy_ref: 超保修期
- problem_types: 质量问题
- ticket_types: reject
- freight_payer: buyer
- sla_hours: 0
- need_human: false

**适用条件**

签收超过 15 天，且已超出类目默认保修期。

**处理结论**

- 不在免费保修范围，可提供付费维修
- 运费由用户承担

**话术要点**

- 使用「很抱歉」「按平台规则」等表述
- 给出付费维修这一替代方案

## 人为损坏不予保修

- policy_ref: 人为损坏不予保修
- problem_types: 质量问题
- ticket_types: reject
- freight_payer: buyer
- sla_hours: 0
- need_human: false

**适用条件**

用户自述或文本信号表明商品为摔坏、进水、自行拆修等人为损坏。

**处理结论**

- 免费保修不适用，可付费维修
- 运费由用户承担

**例外边界**

- 「不是我摔的」「收到就坏了」等否定表达不算人为损坏
- 无法确认时可转人工核实凭证

## 订单尚未签收

- policy_ref: 订单尚未签收
- problem_types: 质量问题 / 退换货申请
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

用户描述质量问题或提交退换货申请，但订单物流状态仍不是已送达/已签收，无法确认商品实际状态，7 天无理由也无法起算。

**处理结论**

转人工核实是否提前损坏或物流异常；提醒用户签收后再申请，或核实是否提前损坏。

**话术要点**

- 说明订单尚未签收，暂时无法判断商品情况或起算售后期
- 告知签收后可再次申请，或由人工客服进一步核实

## 缺少签收时间

- policy_ref: 缺少签收时间
- problem_types: 质量问题 / 退换货申请
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

订单显示已送达，但没有记录签收时间，无法判断是否在 15 天、7 天或保修期内。

**处理结论**

转人工核实签收凭证和实际签收日期。

**话术要点**

- 说明系统缺少签收时间记录
- 告知将由人工客服核实签收凭证，请用户配合提供
