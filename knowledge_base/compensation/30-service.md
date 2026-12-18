---
doc_type: compensation
domain: 服务体验赔付
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 服务体验赔付

> 本文件为草稿，当前版本不自动执行。服务体验类补偿统一转人工评估。

## 服务体验补偿

```yaml
rule_id: COMP-SRV-001
doc_type: compensation
scene: service_experience
status: draft
policy_ref: 规则未覆盖
conditions:
  - 平台或商家服务存在明显延迟、态度问题或流程失误
  - 用户因此产生实际损失或强烈不满
amount:
  type: manual
  suggested_min: 5
  suggested_max: 20
  order_cap: paid_amount
approval:
  auto: false
  human_ratio: 0.30
  human_abs: 200
evidence:
  - 聊天记录
  - 处理时效记录
script_refs:
  - SCR-REJ-HANDOFF-001
```

**说明**

- 服务体验补偿没有明确政策依据时，不自动承诺。
- 由人工判断责任和金额，最高不超过 20 元。
- 不得用补偿换取用户撤销投诉或删除差评。

## 重复赔付校验

```yaml
rule_id: COMP-SRV-002
doc_type: compensation
scene: duplicate_check
status: active
conditions:
  - 同一订单、同一问题、同一用户
amount:
  type: none
approval:
  auto: true
  rule: 已赔付过同一问题则不再重复赔付
```

**说明**

- 赔付前必须查询订单售后历史和已有补偿记录。
- 订单操作模块的备注、工单处理结果和会话记录都可作为校验依据。
