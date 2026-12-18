---
doc_type: script
domain: 通用话术
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 通用话术

所有场景共用的话术块。其他脚本可以引用这里的开场、转人工和结束语。

## 通用开场安抚

- script_id: SCR-COM-OPEN-001
- doc_type: script
- scene: 通用 / any / 建议阶段
- emotion: calm / angry / anxious
- variables: product_name
- tone: 亲切、简洁、不谄媚
- max_length: 60
- forbidden: 承诺政策之外的补偿；过度道歉

**模板**

```text
亲，您好！已收到您关于「{product_name}」的售后反馈，非常抱歉给您带来不便。
```

**情绪变体**

- `calm`：亲，您好！已收到您关于「{product_name}」的售后反馈。
- `angry`：非常抱歉给您带来了不好的体验，已收到您关于「{product_name}」的反馈。
- `anxious`：让您久等了，非常抱歉，已收到您关于「{product_name}」的反馈。

## 核实中告知

- script_id: SCR-COM-VERIFY-001
- doc_type: script
- scene: 通用 / any / 建议阶段
- emotion: any
- variables: sla_hours
- tone: 稳重、给明确时限
- max_length: 80
- forbidden: 承诺具体退款到账时间

**模板**

```text
这边正在为您核实订单和商品情况，预计 {sla_hours} 小时内给出处理方案，请您稍等。
```

## 转人工告知

- script_id: SCR-COM-HANDOFF-001
- doc_type: script
- scene: 通用 / handoff / 转人工
- emotion: any
- variables: operator_name
- tone: 安抚、说明原因
- max_length: 100
- forbidden: 暴露内部置信度、规则编号

**模板**

```text
您反馈的情况需要人工客服进一步核实，这边已经为您转接{operator_name}，客服会尽快与您联系，请稍等。
```

## 需补充信息

- script_id: SCR-COM-CLARIFY-001
- doc_type: script
- scene: 通用 / clarify / 需澄清
- emotion: any
- gate_verdict: clarify
- variables: needed_info
- tone: 礼貌、具体
- max_length: 160
- forbidden: 一次索要过多信息；只给模糊提示不说明补充方式

**模板**

```text
为了更准确地帮您处理，请在页面下方「补充信息」中补充说明：{needed_info}。填写后点击「提交补充信息」，系统会继续为您处理。
```

## 结束语与满意确认

- script_id: SCR-COM-CLOSE-001
- doc_type: script
- scene: 通用 / resolved / 已解决
- emotion: any
- variables: none
- tone: 简洁、不诱导好评
- max_length: 60
- forbidden: 要求用户给好评；承诺额外补偿

**模板**

```text
问题已经为您处理完成。如果后续还有疑问，可以随时联系我们，感谢您的理解与支持。
```
