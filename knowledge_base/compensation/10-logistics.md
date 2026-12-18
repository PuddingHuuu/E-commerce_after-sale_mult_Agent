---
doc_type: compensation
domain: 物流赔付
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 物流赔付

## 物流停滞补偿

```yaml
rule_id: COMP-LOG-STALE-001
doc_type: compensation
scene: logistics_stale
status: active
policy_ref: 物流停滞
conditions:
  - 订单已发货
  - 物流连续停滞 >= 3 天
amount:
  type: fixed_range
  min: 5
  max: 20
  ratio_cap: 0.10
  order_cap: paid_amount
approval:
  auto_max: 20
  human_ratio: 0.30
  human_abs: 200
evidence:
  - 物流轨迹截图
  - 承运商核实记录
script_refs:
  - SCR-LOG-STALE-001
```

**说明**

- 先催件，确认物流恢复后再决定是否补偿。
- 自动补偿上限 20 元；超过上限转人工。
- 消费者侧只展示最终补偿金额和到账说明。

## 丢件退款

```yaml
rule_id: COMP-LOG-LOST-001
doc_type: compensation
scene: logistics_lost
status: active
policy_ref: 物流异常→退款
conditions:
  - 承运商确认丢件或包裹无法找回
amount:
  type: full_refund
  order_cap: paid_amount
freight_payer: merchant
approval:
  auto: true
evidence:
  - 承运商丢件证明
  - 物流轨迹
script_refs:
  - SCR-LOG-LOST-001
```

**说明**

- 丢件按全额退款处理，不再额外叠加现金补偿。
- 退款后订单支付状态改为已退款，售后状态完成。

## 物流超时未发货

```yaml
rule_id: COMP-FUL-DELAY-001
doc_type: compensation
scene: shipment_delay
status: draft
policy_ref: 催发货
conditions:
  - 订单未发货
  - 超过承诺发货时间
amount:
  type: manual
approval:
  auto: false
  note: 当前版本暂不自动赔付，转人工评估
evidence:
  - 订单发货承诺时间
```

**说明**

- 当前规则为草稿，暂不自动执行。
- 催发货场景优先回复预计发货时间，赔付需人工确认。
