# 售后知识库

供 AI 查询售后信息的统一知识源。当前以 Markdown 维护，后续接入向量检索。

## 数据分层

知识库只存放“静态、可解释、可检索”的知识；实时数据不进入知识库。

| 数据 | 存放位置 | AI 访问方式 | 是否向量化 |
| --- | --- | --- | --- |
| 售后政策、标准话术、赔付规则 | `knowledge_base/` | 精确查询 + 语义检索 | ✅ |
| 商品描述、商品售后说明 | `knowledge_base/products/` | 语义检索 | ✅ |
| 商品价格、规格、保修、特殊类目 | `products` / `product_skus` 表 | 按 product_id / SKU 精确查询 | ❌ |
| 订单、物流、签收、金额 | 订单表 | 通过 `app/order_ops` 受控查询 | ❌ |

**原则**

1. 订单事实永远以实时查询为准，不写入知识库、不做 embedding。
2. 商品主数据以数据库为准；商品文档只补充描述和售后说明。
3. 政策决定“能不能办”，话术决定“怎么说”，赔付规则决定“补多少”。
4. 所有文档都带稳定 ID 和元数据，检索结果必须能回链到具体条款/脚本/规则/商品。

## 目录结构

```text
knowledge_base/
├─ README.md
├─ catalog.md                # 人工可读索引
├─ catalog.json              # 机器可读索引
├─ policies/                 # 售后政策
│  ├─ 00-compliance.md
│  ├─ 10-quality.md
│  ├─ 20-wrong-item.md
│  ├─ 30-return-exchange.md
│  ├─ 40-logistics.md
│  ├─ 50-order-fulfillment.md
│  ├─ 60-invoice.md
│  ├─ 70-workflow-sla.md
│  └─ 90-fallbacks.md
├─ scripts/                  # 标准话术
│  ├─ 00-common.md
│  ├─ 10-quality.md
│  ├─ 20-wrong-item.md
│  ├─ 30-return-exchange.md
│  ├─ 40-logistics.md
│  ├─ 50-order-fulfillment.md
│  ├─ 60-invoice.md
│  └─ 90-reject.md
├─ compensation/             # 赔付规则
│  ├─ 00-principles.md
│  ├─ 10-logistics.md
│  ├─ 20-quality.md
│  └─ 30-service.md
└─ products/                 # 商品描述与售后说明
   ├─ README.md
   ├─ digital.md
   ├─ home.md
   ├─ clothing.md
   ├─ sports.md
   ├─ beauty.md
   ├─ food.md
   └─ baby.md
```

## 文档类型

每个文件头部使用 YAML frontmatter，至少包含：

```yaml
---
doc_type: policy | script | compensation | product_category | product_docs
domain: 业务域
version: 1.0
effective_date: 2026-12-08
owner: 平台售后
source: 平台售后规则（课程示例）
---
```

### 1. 政策 `doc_type: policy`

- 一个 H2 小节 = 一条政策
- 必须包含 `policy_ref`，与 `app/services/ticket_type_decider.py` 的判定依据完全一致
- 建议字段：`problem_types`、`ticket_types`、`freight_payer`、`sla_hours`、`need_human`
- 正文结构：适用条件 / 处理结论 / 话术要点 / 例外边界

### 2. 标准话术 `doc_type: script`

- 一个 H2 小节 = 一个场景话术
- 必须包含 `script_id`、`scene`、`variables`、`template`
- 建议字段：`emotion`、`policy_ref`、`tone`、`max_length`、`forbidden`
- 话术不得改变政策结论，不得承诺政策之外的补偿

话术元数据示例：

```markdown
## 质量问题 · 换货

- script_id: SCR-QLTY-EXCHANGE-001
- doc_type: script
- scene: 质量问题 / exchange / 建议阶段
- emotion: calm / angry / anxious
- policy_ref: 15天质量问题换货
- variables: order_no, product_name, days_since_sign, sla_hours, freight_text
- tone: 先安抚，再给结论
- max_length: 150
- forbidden: 承诺额外赔偿；承诺具体到货时间
```

### 3. 赔付规则 `doc_type: compensation`

- 一条规则使用一个 YAML 代码块，字段固定，便于后续解析
- 必须包含 `rule_id`、`scene`、`status`、`conditions`、`amount`、`approval`、`evidence`
- 赔付金额不得超过订单实付金额
- 内部审批阈值只对平台可见，不进入消费者话术

规则示例：

```yaml
rule_id: COMP-LOG-STALE-001
doc_type: compensation
scene: logistics_stale
status: active
policy_ref: 物流停滞
conditions:
  - 订单已发货
  - 物流连续停滞 >= 3 天
amount:
  type: fixed_range
  min: 5
  max: 20
  ratio_cap: 0.10
  order_cap: paid_amount
approval:
  auto_max: 20
  human_ratio: 0.30
  human_abs: 200
evidence:
  - 物流轨迹截图
```

### 4. 商品文档 `doc_type: product_category` / `product`

- 商品主数据以 `products`、`product_skus` 表为准
- 商品文档按类目组织，每个商品一个 H3 小节
- 必须包含 `product_id`、`sku_id`、`category`、`spec`、`warranty_months`、`is_special_category`
- 不在这里维护库存和实时价格

## ID 约定

| 类型 | 前缀 | 示例 |
| --- | --- | --- |
| 政策条款 | `policy_ref` 中文名 | `7天无理由` |
| 标准话术 | `SCR-` | `SCR-QLTY-EXCHANGE-001` |
| 赔付规则 | `COMP-` | `COMP-LOG-STALE-001` |
| 商品 | 数据库自增 ID | `1001` |
| SKU | 业务编码 | `DIGI-EAR-001` |

## 索引

- `catalog.md`：人工维护的可读目录
- `catalog.json`：机器可读索引，包含文档路径、类型和 ID，用于文档核对与一致性校验；加载器直接扫描 Markdown

## 后续向量化计划（尚未实现）

1. 加载 Markdown：政策/话术按 H2 切块，商品文档按 H3 切块，保留文件级和条款级元数据。
2. 每个块生成 embedding（模型待定，优先支持中文）。
3. 写入向量存储，保留 `doc_type`、`policy_ref`、`script_id`、`rule_id`、`product_id`、`category` 等过滤字段。
4. 检索链路：精确查询优先（policy_ref / script_id / product_id），语义检索作为补充。
5. 输出必须带引用 ID，禁止无来源生成。
6. 增加一致性测试：每个 `policy_ref` 至少对应一条政策；每个 `script_id` / `rule_id` 唯一；商品文档中的 `product_id` 必须存在于商品表。

当前阶段不引入向量库依赖，保证项目可独立运行。
