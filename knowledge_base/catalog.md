# 知识库索引

`catalog.json` 为机器可读版本；本文件供人工查阅。

## 一、售后政策 `policies/`

`policy_ref` 与 `app/order_ops/policy.py` 的判定依据一一对应，全局唯一。
`ticket_types` 只使用规范工单类型 token（`reject` / `other` / `return_refund` 等，见 `app/order_ops/policy.py` 的 `TicketType`）。

| policy_ref | 文件 | 工单类型 |
| --- | --- | --- |
| 合规底线 | `policies/00-compliance.md` | reject |
| 破损·严重 | `policies/10-quality.md` | exchange / return_refund |
| 15天质量问题换货 | `policies/10-quality.md` | exchange / return_refund |
| 用户诉求不明确 | `policies/10-quality.md` | other |
| 保修规则 | `policies/10-quality.md` | repair |
| 超保修期 | `policies/10-quality.md` | reject |
| 人为损坏不予保修 | `policies/10-quality.md` | reject |
| 订单尚未签收 | `policies/10-quality.md` | other |
| 缺少签收时间 | `policies/10-quality.md` | other |
| 尚未签收 | `policies/20-wrong-item.md` | other |
| 发错货→退货退款 | `policies/20-wrong-item.md` | return_refund |
| 发错货→优先补发 | `policies/20-wrong-item.md` | exchange |
| 特殊商品不支持退换 | `policies/30-return-exchange.md` | reject |
| 超过7天无理由 | `policies/30-return-exchange.md` | reject |
| 不满足完好标准 | `policies/30-return-exchange.md` | reject |
| 7天无理由 | `policies/30-return-exchange.md` | return_refund / exchange |
| 在途退货退款 | `policies/30-return-exchange.md` | return_refund |
| 订单在途 | `policies/30-return-exchange.md` | other |
| 订单尚未发货 | `policies/40-logistics.md` | other |
| 签收状态存疑 | `policies/40-logistics.md` | other |
| 物流停滞 | `policies/40-logistics.md` | logistics |
| 物流异常→退款 | `policies/40-logistics.md` | return_refund |
| 物流跟进 | `policies/40-logistics.md` | logistics |
| 货已发出 | `policies/50-order-fulfillment.md` | other |
| 催发货 | `policies/50-order-fulfillment.md` | urge_shipment |
| 订单修改 | `policies/50-order-fulfillment.md` | order_modify |
| 未发货退款 | `policies/50-order-fulfillment.md` | refund_only |
| 履约诉求不明确 | `policies/50-order-fulfillment.md` | other |
| 未付款取消 | `policies/50-order-fulfillment.md` | cancel_order |
| 发票规则 | `policies/60-invoice.md` | invoice |
| 申请不合规 | `policies/90-fallbacks.md` | reject |
| 规则未覆盖 | `policies/90-fallbacks.md` | other |
| 订单状态不允许 | `policies/90-fallbacks.md` | reject |
| 需补充信息 | `policies/90-fallbacks.md` | clarify |
| 用户主动要求转人工 | `policies/90-fallbacks.md` | other |
| 商品不匹配 | `policies/90-fallbacks.md` | reject |
| 情绪安抚 | `policies/91-comfort.md` | comfort |

流程步骤与 SLA 见 `policies/70-workflow-sla.md`，不单独占用 `policy_ref`。

## 二、标准话术 `scripts/`

| script_id | 场景 | 文件 |
| --- | --- | --- |
| SCR-COM-OPEN-001 | 通用开场安抚 | `scripts/00-common.md` |
| SCR-COM-VERIFY-001 | 核实中告知 | `scripts/00-common.md` |
| SCR-COM-HANDOFF-001 | 转人工告知 | `scripts/00-common.md` |
| SCR-COM-CLARIFY-001 | 需补充信息 | `scripts/00-common.md` |
| SCR-COM-CLOSE-001 | 结束语与满意确认 | `scripts/00-common.md` |
| SCR-QLTY-EXCHANGE-001 | 质量问题换货 | `scripts/10-quality.md` |
| SCR-QLTY-RETURN-001 | 质量问题退货退款 | `scripts/10-quality.md` |
| SCR-QLTY-REPAIR-001 | 保修维修 | `scripts/10-quality.md` |
| SCR-QLTY-REJECT-001 | 超保修/人为损坏 | `scripts/10-quality.md` |
| SCR-QLTY-HUMAN-001 | 质量问题转人工 | `scripts/10-quality.md` |
| SCR-WRONG-EXCHANGE-001 | 发错货补发 | `scripts/20-wrong-item.md` |
| SCR-WRONG-RETURN-001 | 发错货退货退款 | `scripts/20-wrong-item.md` |
| SCR-WRONG-HUMAN-001 | 发错货未签收核实 | `scripts/20-wrong-item.md` |
| SCR-RET-EXCHANGE-001 | 7 天无理由换货 | `scripts/30-return-exchange.md` |
| SCR-RET-RETURN-001 | 7 天无理由退货退款 | `scripts/30-return-exchange.md` |
| SCR-RET-REJECT-SPECIAL-001 | 特殊商品不受理 | `scripts/30-return-exchange.md` |
| SCR-RET-REJECT-OVER-001 | 超 7 天/不完好不受理 | `scripts/30-return-exchange.md` |
| SCR-LOG-STALE-001 | 物流停滞催件 | `scripts/40-logistics.md` |
| SCR-LOG-LOST-001 | 丢件退款 | `scripts/40-logistics.md` |
| SCR-LOG-TRACK-001 | 物流持续跟进 | `scripts/40-logistics.md` |
| SCR-LOG-HUMAN-001 | 物流信息矛盾转人工 | `scripts/40-logistics.md` |
| SCR-FUL-URGE-001 | 催发货 | `scripts/50-order-fulfillment.md` |
| SCR-FUL-MODIFY-001 | 订单修改 | `scripts/50-order-fulfillment.md` |
| SCR-FUL-CANCEL-001 | 未发货退款 | `scripts/50-order-fulfillment.md` |
| SCR-FUL-CANCEL-UNPAID-001 | 未付款取消 | `scripts/50-order-fulfillment.md` |
| SCR-FUL-CLARIFY-UNPAID-001 | 未付款待确认 | `scripts/50-order-fulfillment.md` |
| SCR-FUL-HUMAN-001 | 已发货/诉求不明转人工 | `scripts/50-order-fulfillment.md` |
| SCR-INV-SUCCESS-001 | 开票受理 | `scripts/60-invoice.md` |
| SCR-INV-REJECT-001 | 发票违规驳回 | `scripts/60-invoice.md` |
| SCR-REJ-COMPLIANCE-001 | 合规驳回 | `scripts/90-reject.md` |
| SCR-REJ-VAGUE-001 | 无法识别驳回 | `scripts/90-reject.md` |
| SCR-REJ-HANDOFF-001 | 人工研判转接 | `scripts/90-reject.md` |
| SCR-REJ-USER-REQUEST-001 | 用户主动要求人工 | `scripts/90-reject.md` |
| SCR-REJ-SCOPE-001 | 商品与勾选不匹配 | `scripts/90-reject.md` |
| SCR-GATE-STATE-REJECT-001 | 订单状态不允许驳回 | `scripts/91-gate.md` |
| SCR-GATE-ALTERNATIVE-001 | 替代方案引导 | `scripts/91-gate.md` |
| SCR-COMFORT-001 | 情绪安抚回复骨架 | `scripts/92-comfort.md` |
| SCR-COMFORT-OPEN-ANGRY-001 | 愤怒情绪安抚开头 | `scripts/92-comfort.md` |
| SCR-COMFORT-OPEN-ANXIOUS-001 | 焦急情绪安抚开头 | `scripts/92-comfort.md` |
| SCR-COMFORT-OPEN-CALM-001 | 平静情绪安抚开头 | `scripts/92-comfort.md` |
| SCR-COMFORT-REASSURE-SERVICE-001 | 投诉客服安抚说明 | `scripts/92-comfort.md` |
| SCR-COMFORT-REASSURE-MERCHANT-001 | 投诉商家安抚说明 | `scripts/92-comfort.md` |
| SCR-COMFORT-REASSURE-PRODUCT-001 | 投诉商品/体验安抚说明 | `scripts/92-comfort.md` |
| SCR-COMFORT-REASSURE-LOGISTICS-001 | 投诉物流安抚说明 | `scripts/92-comfort.md` |
| SCR-COMFORT-REASSURE-GENERAL-001 | 通用安抚说明 | `scripts/92-comfort.md` |
| SCR-COMFORT-CLOSE-001 | 安抚收尾与转人工出口 | `scripts/92-comfort.md` |

## 三、赔付规则 `compensation/`

| rule_id | 场景 | 状态 | 文件 |
| --- | --- | --- | --- |
| COMP-BASE-001 | 金额与审批总则 | active | `compensation/00-principles.md` |
| COMP-LOG-STALE-001 | 物流停滞补偿 | active | `compensation/10-logistics.md` |
| COMP-LOG-LOST-001 | 丢件退款 | active | `compensation/10-logistics.md` |
| COMP-FUL-DELAY-001 | 物流超时未发货 | draft | `compensation/10-logistics.md` |
| COMP-QLTY-DAMAGE-001 | 严重破损 | active | `compensation/20-quality.md` |
| COMP-QLTY-REPAIR-001 | 保修维修运费 | active | `compensation/20-quality.md` |
| COMP-QLTY-REJECT-001 | 超保修/人为损坏 | active | `compensation/20-quality.md` |
| COMP-QLTY-WINDOW-001 | 质量问题时间边界 | active | `compensation/20-quality.md` |
| COMP-SRV-001 | 服务体验补偿 | draft | `compensation/30-service.md` |
| COMP-SRV-002 | 重复赔付校验 | active | `compensation/30-service.md` |

## 四、商品文档 `products/`

| 类目 | 文件 | 商品数 |
| --- | --- | --- |
| 数码 | `products/digital.md` | 10 |
| 家居 | `products/home.md` | 10 |
| 服饰 | `products/clothing.md` | 6 |
| 运动 | `products/sports.md` | 5 |
| 美妆 | `products/beauty.md` | 4 |
| 食品 | `products/food.md` | 4 |
| 母婴 | `products/baby.md` | 2 |

商品价格、规格、保修期、特殊类目以 `products` / `product_skus` 表为准。
本目录文档由 `database/generate_product_docs.py` 从 `database/products_seed.json` 生成，只包含类目售后说明、商品描述、可选规格（SKU + 规格）与售后提示，不写价格等会变化的主数据。
