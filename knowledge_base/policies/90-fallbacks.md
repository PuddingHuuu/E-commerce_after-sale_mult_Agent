---
domain: 兜底与转人工
version: 1.0
effective_date: 2026-12-01
doc_type: policy
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 兜底与转人工

## 申请不合规

- policy_ref: 申请不合规
- problem_types: 其他
- ticket_types: reject
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

- 内容无法识别、乱码、与售后无关
- 不属于售后申请范围，或用户明确要求拒绝的诉求

**处理结论**

直接打回并结案，不占用人工；提示可联系人工客服咨询。

## 规则未覆盖

- policy_ref: 规则未覆盖
- problem_types: 其他
- ticket_types: 转人工
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

问题类型未命中任何规则分支，且不属于明确的违规打回场景。

**处理结论**

转人工研判，保留 AI 已给出的分类和事实供客服参考。

## 用户主动要求转人工

用户明确说「转人工」「人工客服」「不要 AI」时：

- 分类结果标记为需要人工
- 由人工接手处理
- 不因为置信度低而自动打回
