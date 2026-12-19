# 数据库与演示数据

本目录包含后端使用的 MySQL 表结构和演示数据。

## 数据库和表名中文对照

### 数据库（Schema）

MySQL 里一个数据库也常叫 schema。

| 名称 | 中文含义 |
| --- | --- |
| `after_sale_agent` | 售后 Agent 系统数据库 |

> 应用实际连接的地址以根目录 `.env` 中的 `DATABASE_URL` 为准；本文件不记录具体内网主机。

### 数据表

| 表名 | 中文名称 | 用途 |
| --- | --- | --- |
| `users` | 用户账号表 | 三端账号：消费者、平台客服、商家 |
| `auth_sessions` | 登录会话表 | 保存 72 小时会话的 token 哈希，不保存明文密码 |
| `merchants` | 商家资料表 | 商家店铺名称、联系人、状态 |
| `products` | 商品主数据表 | 商品类目、描述、保修月数、特殊类目、售后说明 |
| `product_skus` | 商品 SKU 表 | SKU 编码、规格、参考价 |
| `orders` | 订单主表 | 订单号、状态、金额、收货信息和物流快照 |
| `order_items` | 订单商品明细表 | 每个订单包含的商品、SKU、数量和成交价 |
| `tickets` | 售后工单表 | AI/人工处理的售后问题记录 |
| `ticket_agent_runs` | Agent 执行记录表 | 分类、检索、门禁、回复、校验每个步骤的日志；含处理轮次、token 消耗、耗时与错误 |
| `ticket_executions` | 售后执行单表 | 退货物流、平台收货、退款结果与执行审计 |
| `conversations` | 人工会话表 | 只有转人工后才创建的聊天会话 |
| `conversation_messages` | 会话消息表 | 消费者、平台客服、商家和系统消息 |

一句话理解：

```text
商品主数据 / SKU
→ 用户下单生成订单（商品快照）
→ 申请售后生成工单
→ 分类、规则判定、回复并记录日志
→ 不满意转人工后创建会话
→ 平台客服和商家在会话里发消息
→ 处理结果通过订单操作模块回写订单
```

## 文件

| 文件 | 说明 |
| --- | --- |
| `schema.sql` | 后端完整表结构，包含商品、用户、商家、登录会话、订单、工单、Agent 日志、会话和消息 |
| `products_seed.sql` | 商品主数据和 SKU 的建表 + 测试数据，可重复执行 |
| `products_seed.json` | 44 个商品、128 个 SKU 的 JSON 测试数据 |
| `seed_orders_50.sql` | 50 条订单 + 72 条订单明细的 MySQL 种子数据 |
| `orders_seed_data.json` | 后端启动时自动写入 50 条演示订单所使用的 JSON 快照 |
| `testset_orders_seed.json` | 29 条测试集专用订单（`order_source=testset`），启动时按 order_no 幂等补齐 |
| `generate_testset_orders.py` | 根据 `app/testset/cases.json` 与商品种子生成专用测试订单 |
| `generate_orders_seed.py` | 同时生成 SQL 和 JSON 的订单种子生成器 |

关系：

```text
products 1 ── N product_skus
products 1 ── N order_items（通过 product_id 关联，商品快照仍保存在 order_items）

users 1 ── N conversations
users 1 ── N orders
users 1 ── N tickets

conversations 1 ── N tickets
conversations 1 ── N conversation_messages
conversations 0..1 ── 1 merchants（受邀商家）

tickets 1 ── N ticket_agent_runs
```

### 工单和会话

- 一个会话可以关联多张工单
- 每张工单聚焦一个售后问题
- 同一用户再次转人工时，会优先复用已有的人工会话
- 商家可以看到会话消息，但后端不会向商家返回任何工单数据

## 演示账号

后端首次启动会自动创建：

| 角色 | 账号 | 密码 |
| --- | --- | --- |
| 消费者 | `13812345678` | `Demo1234` |
| 平台客服 | `agent01` | `Platform1234` |
| 商家 | `merchant01` | `Merchant1234` |

演示消费者 ID 为 `10001`，演示商家 ID 为 `1`。后端会自动给 50 条演示订单及测试集专用测试订单设置 `user_id=10001`、`shop_id=1`。

账号密码以 Argon2 哈希写入 `users.password_hash`。

## 推荐初始化方式

直接启动后端即可。后端会：

1. 自动 `create_all()` 建表
2. 自动创建演示账号、商家
3. 订单表为空时读取 `orders_seed_data.json` 写入 50 条演示订单；每次启动按 `order_no` 幂等补齐 `testset_orders_seed.json` 中的测试集专用订单
4. 创建 AI 处理中、转人工、人工处理中、已完成等演示工单和会话

后端启动时如果 `products` 表为空，会自动读取 `products_seed.json` 写入商品和 SKU；已有商品表会自动补齐缺失的可选规格。也可以手动执行脚本：

```bash
mysql -h <MySQL host> -P 3306 -u root -p \
  --default-character-set=utf8mb4 \
  < database/products_seed.sql
```

```bash
uv run uvicorn app.main:app --reload --port 8000
```

## 手动导入 MySQL

如果你的 MySQL 需要手动初始化：

1. 在 DataGrip 中执行 `schema.sql`
2. 执行 `products_seed.sql` 导入商品和 SKU
3. 再执行 `seed_orders_50.sql`
4. 启动后端，后端仍会自动补齐演示账号、商家、工单和会话

`schema.sql` 和 `seed_orders_50.sql` 都包含 `CREATE DATABASE IF NOT EXISTS after_sale_agent` 和 `USE after_sale_agent;`，不需要手动选择 schema；`products_seed.sql` 也包含 `USE after_sale_agent;`。

```bash
mysql -h <MySQL host> -P 3306 -u root -p \
  --default-character-set=utf8mb4 \
  < database/schema.sql

mysql -h <MySQL host> -P 3306 -u root -p \
  --default-character-set=utf8mb4 \
  < database/products_seed.sql

mysql -h <MySQL host> -P 3306 -u root -p \
  --default-character-set=utf8mb4 \
  < database/seed_orders_50.sql
```

> 后端通过根目录 `.env` 中的 `DATABASE_URL` 连接数据库。
>
> `schema.sql` 是 ORM 模型的 MySQL 方言镜像，包含索引和外键；修改模型后需要同步维护。SQLite 测试会自动使用同一套 ORM 模型。

## 重新生成订单数据

```bash
python database/generate_orders_seed.py
```

会重新生成：

- `seed_orders_50.sql`
- `orders_seed_data.json`

## 本地 SQLite 快速演示

不配置 MySQL 时，可以直接用 SQLite 启动后端：

```bash
DATABASE_URL="sqlite:///./dev_demo.db" uv run uvicorn app.main:app --reload
```

SQLite 文件已被 `.gitignore` 忽略，仅用于课程演示。
