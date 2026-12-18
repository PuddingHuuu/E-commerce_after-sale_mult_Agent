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
