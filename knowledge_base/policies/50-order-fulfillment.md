---
domain: 订单履约
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 订单履约（未发货阶段）

## 货已发出

- policy_ref: 货已发出
- problem_types: 订单履约
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

用户提出改地址、取消等履约诉求，但订单已经发货。

**处理结论**

转人工/物流处理；已发货后的拦截、改地址需要人工核实可行性。

## 催发货

- policy_ref: 催发货
- problem_types: 订单履约
- ticket_types: urge_shipment
- freight_payer: none
- sla_hours: 24
- need_human: false

**适用条件**

订单尚未发货，用户催促尽快发货。

**处理结论**

- 通知仓库加急
- 24 小时内回复预计发货时间
- 跟踪是否按时发出

## 订单修改

- policy_ref: 订单修改
- problem_types: 订单履约
- ticket_types: order_modify
- freight_payer: none
- sla_hours: 12
- need_human: true

**适用条件**

订单尚未发货，用户需要修改收货地址、收货人或商品规格。

**处理结论**

- 人工拦截订单并修改
- 12 小时内确认修改结果
- 「换颜色」「换尺码」在未发货阶段属于改规格，不是售后换货

## 未发货退款

- policy_ref: 未发货退款
- problem_types: 订单履约
- ticket_types: refund_only
- freight_payer: none
- sla_hours: 24
- need_human: false

**适用条件**

订单尚未发货，用户要求取消订单或退款。

**处理结论**

- 取消订单并原路退款
- 24 小时内完成

## 履约诉求不明确

- policy_ref: 履约诉求不明确
- problem_types: 订单履约
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

订单尚未发货，用户表达了对订单的不满，但没有说明是催发货、改信息还是取消。

**处理结论**

转人工确认具体诉求，不替用户猜测。

## 未付款取消

- policy_ref: 未付款取消
- problem_types: 订单履约
- ticket_types: cancel_order
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

订单处于待付款状态，用户明确表示不想要了、要取消或退单。

**处理结论**

- 取消订单，订单状态改为已取消
- 支付状态改为已关闭
- 不产生退款，退款金额保持 0
- 不影响库存出库（未付款不会进入发货流程）

**例外边界**

- 已付款未发货订单走「未发货退款」，不适用本条款
- 未付款订单要求改地址/规格，走「订单修改」，需要人工确认
