---
doc_type: compensation
domain: 质量赔付
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 质量赔付

## 严重破损

```yaml
rule_id: COMP-QLTY-DAMAGE-001
doc_type: compensation
scene: quality_damage
status: active
policy_ref: 破损·严重
conditions:
  - 已签收
  - 商品严重破损、碎裂、断裂或完全无法使用
  - 非疑似人为损坏
amount:
  type: disposal_first
  note: 优先换货或全额退款，不以现金补偿替代主处置
freight_payer: merchant
approval:
  auto: true
  extra_compensation: human
evidence:
  - 商品照片/视频
  - 快递外包装照片
script_refs:
  - SCR-QLTY-EXCHANGE-001
  - SCR-QLTY-RETURN-001
```

**说明**

- 严重破损优先补发/换货或退货退款，运费由商家承担。
- 如需额外安抚补偿，必须转人工，金额不超过 20 元。
- 疑似人为损坏按「人为损坏不予保修」处理。

## 保修维修运费

```yaml
rule_id: COMP-QLTY-REPAIR-001
doc_type: compensation
scene: quality_repair
status: active
policy_ref: 保修规则
conditions:
  - 签收超过 15 天
  - 仍在保修期内
  - 非人为损坏
amount:
  type: freight
  freight_payer: merchant
  note: 承担往返运费，不额外现金赔付
approval:
  auto: true
evidence:
  - 故障描述
  - 商品照片/视频
  - 检测记录
script_refs:
  - SCR-QLTY-REPAIR-001
```

## 超保修 / 人为损坏

```yaml
rule_id: COMP-QLTY-REJECT-001
doc_type: compensation
scene: quality_out_of_warranty
status: active
policy_ref: 超保修期 / 人为损坏不予保修
conditions:
  - 超过保修期，或疑似人为损坏
amount:
  type: none
  note: 不提供免费维修或赔付，可提供付费维修
freight_payer: buyer
approval:
  auto: true
evidence:
  - 签收时间
  - 故障照片
script_refs:
  - SCR-QLTY-REJECT-001
```

## 质量问题时间边界

```yaml
rule_id: COMP-QLTY-WINDOW-001
doc_type: compensation
scene: quality_window
status: active
policy_ref: 15天质量问题换货
conditions:
  - 签收 <= 15 天：按质量问题换货/退货退款
  - 签收 > 15 天且在保修期内：维修
  - 超出保修期：付费维修
amount:
  type: none
  note: 时间边界只决定处置方式，不直接产生赔付
approval:
  auto: true
```
