# 条款索引

`policy_ref` 与 `app/services/ticket_type_decider.py` 的判定依据一一对应。

| policy_ref | 文件 | 工单类型 |
| --- | --- | --- |
| 合规底线 | `policies/00-compliance.md` | reject |
| 破损·严重 | `policies/10-quality.md` | exchange / return_refund |
| 15天质量问题换货 | `policies/10-quality.md` | exchange / return_refund |
| 用户诉求不明确 | `policies/10-quality.md` | 转人工 |
| 保修规则 | `policies/10-quality.md` | repair |
| 超保修期 | `policies/10-quality.md` | reject（可付费维修） |
| 人为损坏不予保修 | `policies/10-quality.md` | reject（可付费维修） |
| 订单尚未签收 | `policies/10-quality.md`、`policies/30-return-exchange.md` | 转人工 |
| 缺少签收时间 | `policies/10-quality.md`、`policies/30-return-exchange.md` | 转人工 |
| 尚未签收 | `policies/20-wrong-item.md` | 转人工 |
| 发错货→退货退款 | `policies/20-wrong-item.md` | return_refund |
| 发错货→优先补发 | `policies/20-wrong-item.md` | exchange |
| 特殊商品不支持退换 | `policies/30-return-exchange.md` | reject |
| 超过7天无理由 | `policies/30-return-exchange.md` | reject |
| 不满足完好标准 | `policies/30-return-exchange.md` | reject |
| 7天无理由 | `policies/30-return-exchange.md` | return_refund / exchange |
| 订单尚未发货 | `policies/40-logistics.md` | 转人工 |
| 签收状态存疑 | `policies/40-logistics.md` | 转人工 |
| 物流停滞 | `policies/40-logistics.md` | logistics |
| 物流异常→退款 | `policies/40-logistics.md` | return_refund |
| 物流跟进 | `policies/40-logistics.md` | logistics |
| 货已发出 | `policies/50-order-fulfillment.md` | 转人工 |
| 催发货 | `policies/50-order-fulfillment.md` | urge_shipment |
| 订单修改 | `policies/50-order-fulfillment.md` | order_modify |
| 未发货退款 | `policies/50-order-fulfillment.md` | refund_only |
| 履约诉求不明确 | `policies/50-order-fulfillment.md` | 转人工 |
| 发票规则 | `policies/60-invoice.md` | invoice |
| 申请不合规 | `policies/90-fallbacks.md` | reject |
| 规则未覆盖 | `policies/90-fallbacks.md` | 转人工 |

流程步骤与 SLA 见 `policies/70-workflow-sla.md`，不单独占用 `policy_ref`。
