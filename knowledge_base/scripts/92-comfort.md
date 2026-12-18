---
doc_type: script
domain: 情绪安抚
version: 1.0
effective_date: 2026-12-18
owner: 平台售后
source: 平台售后规则（课程示例）
---

# 情绪安抚话术

用于“纯情绪 / 投诉 / 抱怨 / 纯辱骂但没有具体售后动作”的场景。
由确定性渲染器按：情绪开头 → 对象安抚 → 条件化可选操作 → 收尾 拼装。

## 情绪安抚回复骨架

- script_id: SCR-COMFORT-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 纯情绪、投诉、抱怨但没有明确售后动作时的安抚回复骨架，由情绪开头、安抚说明、可选操作和收尾拼装
- user_phrases: 客服态度太差；气死了；我要投诉；什么破东西；垃圾服务
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: skeleton
- variables: empathy, reassure, options, closing
- tone: 真诚、克制、不推诿
- max_length: 800
- forbidden: 虚假宣传；承诺政策外补偿；声称已执行退款/换货；无条件承诺七天无理由

**模板**

```text
亲，您好！{empathy}

{reassure}

您也可以考虑以下处理方式：
{options}

{closing}
```

## 愤怒情绪安抚开头

- script_id: SCR-COMFORT-OPEN-ANGRY-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户愤怒时的话术开头，先共情道歉、不辩解
- user_phrases: 气死了；太差了；垃圾服务；你们的服务让人愤怒
- emotion: angry
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: open
- variables: none
- tone: 先共情道歉、不辩解
- max_length: 80
- forbidden: 指责用户；推卸责任

**模板**

```text
非常抱歉给您带来了不好的体验，您的感受我们非常重视，也感谢您愿意把问题反馈给我们。
```

## 焦急情绪安抚开头

- script_id: SCR-COMFORT-OPEN-ANXIOUS-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户焦急时的话术开头，致歉并安抚等待情绪
- user_phrases: 等很久了；怎么还没处理；心里着急；一直没人管
- emotion: anxious
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: open
- variables: none
- tone: 致歉、安抚等待情绪
- max_length: 80
- forbidden: 抱怨用户催促；空泛承诺

**模板**

```text
让您久等了，非常抱歉。您的着急我们非常理解，也感谢您及时反馈。
```

## 平静情绪安抚开头

- script_id: SCR-COMFORT-OPEN-CALM-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户情绪平静时的话术开头，温和感谢反馈
- user_phrases: 我想反馈一下；跟你们说个事；有点不满想提一下
- emotion: calm
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: open
- variables: none
- tone: 温和、感谢反馈
- max_length: 80
- forbidden: 过度道歉；忽略用户感受

**模板**

```text
感谢您的反馈，给您带来不便非常抱歉，您的感受我们很重视。
```

## 投诉客服安抚说明

- script_id: SCR-COMFORT-REASSURE-SERVICE-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户投诉平台客服态度或服务时，诚恳说明会按规则核实并持续改进服务
- user_phrases: 客服态度差；客服不理人；客服敷衍我
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: reassure
- comfort_target: service
- variables: none
- tone: 诚恳、承认服务需要改进
- max_length: 120
- forbidden: 推诿；承诺具体赔偿

**模板**

```text
平台客服会按照售后规则认真核实您反馈的问题，也会持续改进服务体验，争取给您更顺畅的处理体验。
```

## 投诉商家安抚说明

- script_id: SCR-COMFORT-REASSURE-MERCHANT-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户投诉商家或商家处理方式时，客观说明平台对入驻商家的约束与保障
- user_phrases: 商家太敷衍；商家不处理；商家态度差；商家不回复
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: reassure
- comfort_target: merchant
- variables: none
- tone: 客观说明平台约束与保障
- max_length: 120
- forbidden: 编造商家评分/销量；保证商家一定满足诉求

**模板**

```text
该订单商家是平台入驻商家，需要遵守平台规则并配合平台处理售后，平台也会持续跟进，保障您的售后权益。
```

## 投诉商品/购物体验安抚说明

- script_id: SCR-COMFORT-REASSURE-PRODUCT-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户投诉商品或购物体验时，客观介绍商品类目与售后保障，不虚假宣传
- user_phrases: 商品太垃圾；东西不好用；购物体验太差；买的商品让人失望
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: reassure
- comfort_target: product
- variables: product_name, category
- tone: 客观介绍商品信息与售后保障
- max_length: 150
- forbidden: 虚假宣传；编造商品优点或优惠

**模板**

```text
您购买的「{product_name}」是平台在售商品，商品类目为{category}，商品规格与售后说明可以在订单和商品页查看，我们会按平台售后规则认真为您核实。
```

## 投诉物流安抚说明

- script_id: SCR-COMFORT-REASSURE-LOGISTICS-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 用户投诉物流体验时，说明物流状态可查及平台会协助核实跟进
- user_phrases: 物流太慢；快递态度差；物流一直不送；配送体验差
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: reassure
- comfort_target: logistics
- variables: none
- tone: 说明物流跟踪与协助核实
- max_length: 120
- forbidden: 承诺具体送达时间

**模板**

```text
包裹物流状态会同步更新在订单中，平台会按照物流规则协助核实；如出现停滞或异常，我们会持续跟进处理。
```

## 通用安抚说明

- script_id: SCR-COMFORT-REASSURE-GENERAL-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 无法判断用户投诉对象时的通用安抚说明，说明平台重视体验并按规则处理
- user_phrases: 体验太差了；对平台不满；说不上哪里不好就是不满意
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: reassure
- comfort_target: general
- variables: none
- tone: 重视体验、说明平台保障
- max_length: 120
- forbidden: 虚假宣传；空泛承诺

**模板**

```text
平台一直重视每一位用户的购物体验，您的订单和商品信息都可以在订单详情中核对，我们也会按平台售后规则认真处理您的反馈。
```

## 安抚收尾与转人工出口

- script_id: SCR-COMFORT-CLOSE-001
- doc_type: script
- scene: 其他 / comfort / 安抚阶段
- scene_desc: 安抚回复收尾，说明用户可结合订单情况选择处理方式，并保留继续沟通或转人工出口
- user_phrases: 还有什么办法吗；不想就这样算了；然后呢
- emotion: any
- policy_ref: 情绪安抚
- gate_verdict: comfort
- comfort_role: closing
- variables: none
- tone: 留出选择空间、不强迫
- max_length: 100
- forbidden: 阻拦用户转人工

**模板**

```text
您可以结合订单实际情况选择合适的方式；如果还需要其他帮助，也可以直接说明具体情况，我们会继续为您跟进。
```
