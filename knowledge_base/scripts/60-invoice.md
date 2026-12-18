---
doc_type: script
domain: 发票与凭证
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 发票话术

引用政策：`knowledge_base/policies/60-invoice.md`。

## 开票受理

- script_id: SCR-INV-SUCCESS-001
- doc_type: script
- scene: 发票与凭证 / invoice / 建议阶段
- scene_desc: 用户申请开发票且信息合规，登记开票并告知电子发票发送时间和整体处理时限
- user_phrases: 开发票；补开发票；改抬头；开票信息；开电子发票
- emotion: calm
- policy_ref: 发票规则
- variables: order_no, invoice_email, sla_hours
- tone: 简洁、说明时间
- max_length: 120
- forbidden: 承诺开票金额；承诺即时开出

**模板**

```text
亲，已收到您对订单 {order_no} 的开票申请。我们已按您提供的信息登记开票，
电子发票预计 24 小时内发送到 {invoice_email}，整体处理时间不超过 {sla_hours} 小时。
```

## 发票违规驳回

- script_id: SCR-INV-REJECT-001
- doc_type: script
- scene: 发票与凭证 / reject / 已驳回
- scene_desc: 要求虚开发票或按不实金额开票违反合规底线，明确驳回并解释只能按实际交易金额开具
- user_phrases: 发票金额能开高点吗；多开点发票；虚开发票；按我说的金额开
- emotion: calm / angry
- policy_ref: 合规底线
- variables: none
- tone: 明确、拒绝但不激化
- max_length: 120
- forbidden: 解释如何规避规则；承诺破例

**模板**

```text
很抱歉，按平台和税务规则，发票只能按实际交易金额开具，无法按您要求的金额调整。
本次申请已打回，如仍有疑问，可以联系人工客服进一步咨询。
```
