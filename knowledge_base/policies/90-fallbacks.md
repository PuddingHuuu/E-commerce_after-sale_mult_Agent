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
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

问题类型未命中任何规则分支，且不属于明确的违规打回场景。

**处理结论**

转人工研判，保留 AI 已给出的分类和事实供客服参考。

## 用户主动要求转人工

- policy_ref: 用户主动要求转人工
- problem_types: 全部
- ticket_types: other
- freight_payer: none
- sla_hours: 0
- need_human: true

**适用条件**

用户明确说「转人工」「人工客服」「不要 AI」，无论问题类型是什么。

**处理结论**

- 分类结果标记为需要人工
- 由人工接手处理
- 不因为置信度低而自动打回

**话术要点**

- 告知已为用户转接人工客服
- 不暴露内部置信度、规则编号或分类过程

## 订单状态不允许

- policy_ref: 订单状态不允许
- problem_types: 全部
- ticket_types: reject
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

当前订单状态与用户诉求矛盾，例如：

- 未付款订单要求退款
- 未发货/未签收订单要求质量问题售后
- 已签收订单要求直接取消
- 已完成订单要求无理由退换
- 退款处理中重复申请售后

**处理结论**

- 直接驳回，不进入人工
- 回复说明当前订单状态不支持该诉求
- 订单不产生任何变更

## 需补充信息

- policy_ref: 需补充信息
- problem_types: 全部
- ticket_types: clarify
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

用户表达的是售后诉求，但缺少判断所需的关键信息，例如：

- 只描述“有问题”“不想要了”，没有说清商品问题或诉求
- 质量/物流问题缺少照片、故障表现、物流单号等
- 无法判断是换货、退货还是维修

**处理结论**

- 先向用户提出一个具体、可回答的追问
- 不直接打回，也不占用人工
- 用户补充信息后重新进入分类 → 知识检索 → 回复流程
- 超过澄清轮次仍无法判断时转人工

## 商品不匹配

- policy_ref: 商品不匹配
- problem_types: 全部
- ticket_types: reject
- freight_payer: none
- sla_hours: 0
- need_human: false

**适用条件**

- 描述中明确提到的商品与本次工单勾选/订单中的商品不一致
- 提到未勾选商品，或文本中的商品不在当前订单中
- 补充信息无法修改已勾选的商品范围

**处理结论**

- 本次工单直接驳回并结案，不进入人工
- 告知用户描述商品与勾选商品不一致
- 引导用户重新发起工单并勾选正确的商品后再提交
