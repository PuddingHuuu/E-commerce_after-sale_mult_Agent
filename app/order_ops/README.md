# 订单操作模块

内部使用的订单 CRUD 与售后结果回写，**不暴露 HTTP 接口**。

## 目录

| 文件 | 职责 |
| --- | --- |
| `repository.py` | 订单创建、查询、更新、删除（只 flush，不 commit） |
| `after_sale.py` | 售后处理结果 → 订单状态 / 金额 / 明细退款 |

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
