---
domain: 退换货申请
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 退换货申请（无理由）

## 7天无理由

- policy_ref: 7天无理由
- problem_types: 退换货申请
- ticket_types: return_refund / exchange
- freight_payer: buyer（有运费险走 insurance）
- sla_hours: 48
- need_human: false

**适用条件**

- 商品没有质量问题，用户不喜欢、不合适、买错
- 签收后 7 天内
- 商品完好，不影响二次销售
- 不属于食品、贴身衣物、定制、虚拟等特殊类目

**处理结论**

- 诉求为换：换货
- 诉求为退：退货退款
- 退回运费由买家承担；有运费险时走运费险
- 48 小时内处理

**话术要点**

- 说明 7 天无理由的起算时间和商品完好要求
- 说明退回运费归属

## 特殊商品不支持退换

- policy_ref: 特殊商品不支持退换
- problem_types: 退换货申请
- ticket_types: reject
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

食品、贴身衣物、定制、虚拟类商品，且**非质量问题**的无理由退换。

**处理结论**

不予受理，直接结案。

**例外边界**

- 食品变质、有异物，贴身衣物有质量缺陷，定制商品做错，仍按质量问题处理
- 特殊类目只是口味/主观不喜欢，仍归退换货申请，由本条规则打回

## 超过7天无理由

- policy_ref: 超过7天无理由
- problem_types: 退换货申请
- ticket_types: reject
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

签收超过 7 天，且不是质量问题。

**处理结论**

不予受理；如商品确有质量问题，应改走质量问题/保修流程。

## 不满足完好标准

- policy_ref: 不满足完好标准
- problem_types: 退换货申请
- ticket_types: reject
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

商品已拆封、使用、清洗或损坏，影响二次销售。

**处理结论**

不予受理；如存在质量问题，按质量问题流程处理。

## 在途退货退款

- policy_ref: 在途退货退款
- problem_types: 退换货申请 / 订单履约
- ticket_types: return_refund
- freight_payer: merchant
- sla_hours: 48
- need_human: false

**适用条件**

- 订单已付款、已发货、尚未签收
- 用户不想要了，申请退货退款

**处理结论**

- 优先通知商家拦截快递；拦截成功或用户拒收后，货物退回商家
- 商家确认收到退货后自动原路退款
- 拦截失败时提示用户拒收
- 特殊类目在途同样允许拦截退款；签收后仍按类目规则处理

## 订单尚未签收

- policy_ref: 订单尚未签收
- problem_types: 退换货申请
- ticket_types: 转人工
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

用户提交退换货申请，但订单尚未签收，7 天无理由无法起算。

**处理结论**

转人工核实；提醒用户签收后再申请，或核实是否提前损坏。

## 缺少签收时间

- policy_ref: 缺少签收时间
- problem_types: 退换货申请
- ticket_types: 转人工
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

订单显示已送达，但没有签收时间，无法判断是否超过 7 天。

**处理结论**

转人工核实签收凭证。
