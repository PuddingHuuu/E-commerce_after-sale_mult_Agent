# 订单操作模块

内部使用的订单 CRUD 与售后结果回写，**不暴露 HTTP 接口**。

## 目录

| 文件 | 职责 |
| --- | --- |
| `repository.py` | 订单创建、查询、更新、删除（只 flush，不 commit） |
| `query.py` | AI 使用的订单只读快照 |
| `state.py` | 订单阶段策略与状态门禁 |
| `after_sale.py` | 售后处理结果 → 订单状态 / 金额 / 明细退款 |
| `confirmation.py` | 用户确认后的订单回写 |
| `selection.py` | 订单项选择与金额分摊 |
| `policy.py` | 问题类型/动作 → 工单类型的纯规则判定 |
| `alternatives.py` | 不可执行诉求的替代方案（拦截退款、取消、7 天退货等） |
| `spec_matching.py` | 换货目标规格提取、别名匹配与 SKU 核实 |
| `order_modify.py` | 未发货订单的规格/收货信息修改 |
| `ticket_status.py` | 工单进行中状态集合与订单售后状态回算 |

## 调用约定

- 事务由调用方控制：模块内只 `flush()`，调用方负责 `commit()`
- 订单状态取值：
  - `order_status`：`pending_payment` / `pending_shipment` / `shipped` / `received` / `completed` / `refunding` / `cancelled`
  - `payment_status`：`unpaid` / `paid` / `refunding` / `refunded` / `closed`
  - `shipping_status`：`unshipped` / `shipped` / `delivered`
  - `after_sale_status`：`none` / `processing` / `completed` / `rejected`

```python
from app import order_ops

order = order_ops.create_order(
    db,
    user_id=10001,
    items=[{"product_name": "商品 A", "unit_price": "99.00", "quantity": 1}],
    receiver_name="林晓",
    receiver_phone="13812345678",
    receiver_address="演示地址",
    received_at=datetime.now(),
)
order_ops.apply_after_sale_result(db, order, resolution="refunded")
db.commit()
```

## 售后结果映射

| resolution | order_status | payment_status | after_sale_status | refund_amount |
| --- | --- | --- | --- | --- |
| `refunded` | 未发货→`cancelled`；已签收→`completed` | 全额→`refunded`；部分→保持 | `completed` | 默认全额，可传部分金额 |
| `exchanged` | 不变 | 不变 | `completed` | 不变 |
| `repaired` | 不变 | 不变 | `completed` | 不变 |
| `rejected` | 不变 | 不变 | `rejected` | 不变 |
| `closed` | 不变 | 不变 | `completed` | 不变 |

补充规则：

- 退款金额不能为负、不能超过实付金额
- 重复调用幂等，不会累加，也不会把已退金额改小
- 全额退款同步更新订单明细的 `refund_quantity` / `refund_amount`
- 部分退款按支付比例分摊到明细
- 存在售后工单的订单禁止删除
