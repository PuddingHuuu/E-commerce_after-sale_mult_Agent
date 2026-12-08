---
domain: 发票与凭证
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 发票与凭证

## 发票规则

- policy_ref: 发票规则
- problem_types: 发票与凭证
- ticket_types: invoice
- freight_payer: none
- sla_hours: 48
- need_human: false

**适用条件**

用户要求开发票、补开、重开、修改抬头或提供开票凭证，且诉求合规。

**处理结论**

- 收集开票信息（抬头、税号、邮箱等）
- 按实际交易金额开具
- 电子发票 24 小时内发送，整体 48 小时内完成

**话术要点**

- 说明开票信息已登记
- 说明电子发票发送时间

**例外边界**

- 要求开高金额、虚开、开具与实际交易不符的发票，命中「合规底线」，直接打回
- 发票开错、需要重开，仍属于正常发票诉求
