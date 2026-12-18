---
doc_type: script
domain: 驳回与转人工
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 驳回与转人工话术

引用政策：`knowledge_base/policies/00-compliance.md`、`90-fallbacks.md`。

## 合规驳回

- script_id: SCR-REJ-COMPLIANCE-001
- doc_type: script
- scene: 其他 / reject / 已驳回
- scene_desc: 命中合规底线，如索要他人隐私、超额索赔、要求违规操作，直接驳回并保留人工咨询入口
- user_phrases: 把别人的电话给我；多赔一点；要求超出实际损失的赔偿；帮我违规操作
- emotion: calm / angry
- policy_ref: 合规底线
- gate_verdict: reject
- resolution: rejected
- variables: none
- tone: 明确、不纠缠
- max_length: 120
- forbidden: 指责用户；解释规避方法

**模板**

```text
很抱歉，您的申请原因不符合平台售后规则，本次申请已打回。
涉及他人个人信息或超出实际损失的诉求我们无法处理。如仍有疑问，可以联系人工客服进一步咨询。
```

## 无法识别 / 不合规驳回

- script_id: SCR-REJ-VAGUE-001
- doc_type: script
- scene: 其他 / reject / 已驳回
- scene_desc: 用户提交内容无法识别、乱码或与售后无关，驳回并提示补充具体问题或联系人工
- user_phrases: asdfghjkl；乱码乱敲的内容；问天气；和售后无关的话题
- emotion: calm / angry
- policy_ref: 申请不合规
- gate_verdict: reject
- resolution: rejected
- variables: none
- tone: 简短、留出人工入口
- max_length: 100
- forbidden: 猜测用户意图

**模板**

```text
很抱歉，您提交的内容暂时无法识别为有效的售后申请，本次申请已打回。
您可以补充具体的问题描述和诉求，或联系人工客服进一步咨询。
```

## 人工研判转接

- script_id: SCR-REJ-HANDOFF-001
- doc_type: script
- scene: 其他 / other / 转人工
- scene_desc: 问题类型未命中任何规则或需要人工研判，转接人工客服处理
- user_phrases: 规则没覆盖我的情况；这个问题不知道找谁；帮我转人工研判
- emotion: any
- policy_ref: 规则未覆盖
- gate_verdict: human
- resolution: closed
- variables: none
- tone: 安抚、说明已转接
- max_length: 100
- forbidden: 暴露内部规则编号

**模板**

```text
您反馈的情况需要人工客服进一步研判，这边已为您转接，客服会尽快与您联系，请稍等。
```

## 用户主动要求人工

- script_id: SCR-REJ-USER-REQUEST-001
- doc_type: script
- scene: 其他 / other / 转人工
- scene_desc: 用户主动明确要求转人工客服，尊重诉求直接转接，不反复追问
- user_phrases: 转人工；我要人工客服；不要AI；找真人
- emotion: angry / anxious
- policy_ref: 用户主动要求转人工
- gate_verdict: human
- resolution: closed
- variables: none
- tone: 尊重、不劝阻
- max_length: 80
- forbidden: 反复让用户描述问题

**模板**

```text
好的，已为您转接人工客服，请稍等，客服会尽快为您处理。
```

## 商品与勾选不匹配驳回

- script_id: SCR-REJ-SCOPE-001
- doc_type: script
- scene: 通用 / reject / 已驳回
- scene_desc: 描述中的商品与本次工单勾选/订单商品不一致，驳回并引导重新发起工单重新勾选
- user_phrases: 描述的商品和勾选商品不一样；我要退另一个商品；勾错了商品
- emotion: calm / angry
- policy_ref: 商品不匹配
- gate_verdict: reject
- resolution: rejected
- variables: none
- tone: 明确、引导
- max_length: 140
- forbidden: 指责用户；声称已修改勾选范围

**模板**

```text
您描述的商品与本次勾选的商品不一致，本次申请无法受理。
请重新发起工单并勾选需要处理的商品后再提交。
```
