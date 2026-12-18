---
doc_type: script
domain: 退换货申请
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 退换货话术

引用政策：`knowledge_base/policies/30-return-exchange.md`。

## 7 天无理由 · 换货

- script_id: SCR-RET-EXCHANGE-001
- doc_type: script
- scene: 退换货申请 / exchange / 建议阶段
- scene_desc: 签收7天内商品完好且非特殊类目，支持7天无理由换货，退回运费买家承担或有运费险
- user_phrases: 不喜欢想换个颜色；尺码不合适想换货；七天无理由换一个；买错了想换尺码
- emotion: calm
- policy_ref: 7天无理由
- variables: order_no, product_name, days_since_sign, sla_hours, freight_text
- tone: 清楚说明条件和运费
- max_length: 150
- forbidden: 承诺免费退回；隐瞒运费归属

**模板**

```text
亲，已核实您的订单 {order_no}，「{product_name}」签收第 {days_since_sign} 天，符合 7 天无理由换货条件。
可以为您登记换货，{freight_text}，预计 {sla_hours} 小时内处理完成。请保持商品和包装完好。
```

## 7 天无理由 · 退货退款

- script_id: SCR-RET-RETURN-001
- doc_type: script
- scene: 退换货申请 / return_refund / 建议阶段
- scene_desc: 签收7天内商品完好且非特殊类目，支持7天无理由退货退款，退回运费买家承担或有运费险
- user_phrases: 不想要了想退货；买错了想退；七天无理由退货；不合适退掉
- emotion: calm
- policy_ref: 7天无理由
- variables: order_no, product_name, days_since_sign, sla_hours, freight_text
- tone: 清楚说明条件和运费
- max_length: 150
- forbidden: 承诺免费退回；隐瞒运费归属

**模板**

```text
亲，已核实您的订单 {order_no}，「{product_name}」签收第 {days_since_sign} 天，符合 7 天无理由退货条件。
可以为您登记退货退款，{freight_text}，预计 {sla_hours} 小时内处理完成。请保持商品和包装完好。
```

## 特殊商品 · 不支持无理由退换

- script_id: SCR-RET-REJECT-SPECIAL-001
- doc_type: script
- scene: 退换货申请 / reject / 已驳回
- scene_desc: 食品、贴身衣物、定制、虚拟等特殊类目非质量问题不支持无理由退换，引导质量诉求另行处理
- user_phrases: 食品不喜欢能退吗；内衣不合适能退吗；定制的不想要了；虚拟商品想退款
- emotion: calm / angry
- policy_ref: 特殊商品不支持退换
- variables: product_name, category, alternative
- tone: 抱歉、解释规则、给替代方案
- max_length: 150
- forbidden: 承诺破例；指责用户

**模板**

```text
很抱歉，「{product_name}」属于{category}类商品，按平台规则，非质量问题不支持无理由退换。
如果是商品本身存在质量问题，我们可以继续为您核实处理{alternative}。
```

## 超过 7 天 / 商品不完好 · 不受理

- script_id: SCR-RET-REJECT-OVER-001
- doc_type: script
- scene: 退换货申请 / reject / 已驳回
- scene_desc: 超过7天无理由期限或商品已拆封使用不完好，不予受理无理由退换，提示质量问题可另行处理
- user_phrases: 买了一个月还能退吗；拆封了还能退吗；超过七天了；用过之后不想要了
- emotion: calm / angry
- policy_ref: 超过7天无理由 / 不满足完好标准
- variables: product_name, reject_reason
- tone: 抱歉、说明依据
- max_length: 150
- forbidden: 承诺破例；泄露内部审核细节

**模板**

```text
很抱歉，按平台 7 天无理由规则，本次申请暂时无法受理（{reject_reason}）。
如果商品存在质量问题，您可以补充照片或视频，我们会按质量问题继续为您处理。
```
