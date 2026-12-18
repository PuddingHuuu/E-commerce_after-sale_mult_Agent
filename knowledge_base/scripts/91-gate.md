---
doc_type: script
domain: 门禁与替代方案
version: 1.0
effective_date: 2026-12-13
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 门禁与替代方案话术

## 订单状态不允许驳回

- script_id: SCR-GATE-STATE-REJECT-001
- doc_type: script
- scene: 通用 / reject / 已驳回
- emotion: any
- policy_ref: 订单状态不允许
- gate_verdict: reject
- resolution: rejected
- variables: reason
- tone: 明确、简洁
- max_length: 160
- forbidden: 指责用户；承诺额外补偿

**模板**

```text
当前订单状态不支持该售后申请：{reason}。如仍有疑问，可以联系人工客服。
```

## 替代方案引导

- script_id: SCR-GATE-ALTERNATIVE-001
- doc_type: script
- scene: 通用 / any / 建议阶段
- emotion: any
- gate_verdict: alternative
- variables: intro, options
- tone: 平和、说明可选方案
- max_length: 600
- forbidden: 擅自增删方案；改变方案 key 或票种

**模板**

```text
{intro}
{options}
请选择要执行的处理方式，选择后系统会按对应方案继续处理。
```
