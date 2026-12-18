# 售后知识库

供 AI 查询售后信息的统一知识源。权威内容以 Markdown 维护并按 ID 精确解析，语义召回由独立的向量检索层承担（见文末规划）。

## 数据分层

知识库只存放“静态、可解释、可检索”的知识；实时数据不进入知识库。

| 数据 | 存放位置 | AI 访问方式 | 是否做语义召回 |
| --- | --- | --- | --- |
| 售后政策 | `knowledge_base/policies/` | 按 `policy_ref` 精确查询；语义召回只用于候选定位 | ✅（仅召回） |
| 标准话术 | `knowledge_base/scripts/` | 按 `script_id` / 场景元数据精确取模板 | ✅（仅召回） |
| 赔付规则 | `knowledge_base/compensation/` | 按 `rule_id` / `scene` / `policy_ref` 精确取结构化规则 | ⚠️ 低优先级 |
| 商品描述、售后提示、类目售后说明 | `knowledge_base/products/` | 按 `product_id` 精确回链；自由文本可语义召回 | ✅ |
| 商品价格、规格、保修、特殊类目 | `products` / `product_skus` 表 | 按 product_id / SKU 精确查询 | ❌ |
| 订单、物流、签收、金额 | 订单表 | 通过 `app/order_ops` 受控查询 | ❌ |

**原则**

1. 订单事实永远以实时查询为准，不写入知识库、不做 embedding。
2. 商品主数据以数据库为准；商品文档只补充描述和售后说明，不写价格、保修月数、是否特殊类目等会变化的主数据。
3. 政策决定“能不能办”，话术决定“怎么说”，赔付规则决定“补多少”。
4. 向量库只返回候选 ID，最终内容、金额阈值和话术模板必须回到权威层按 ID 取用。
5. 所有文档都带稳定 ID 和元数据，检索结果必须能回链到具体条款/脚本/规则/商品。
6. `policy_ref` 全局唯一；`ticket_types` 只写规范工单类型 token（见 `app/order_ops/policy.py` 的 `TicketType`），不要把“转人工”或中文备注写进该字段。

## 目录结构

```text
knowledge_base/
├─ README.md
├─ catalog.md                # 人工可读索引
├─ catalog.json              # 机器可读索引（python -m app.knowledge.catalog 生成）
├─ policies/                 # 售后政策
│  ├─ 00-compliance.md
│  ├─ 10-quality.md
│  ├─ 20-wrong-item.md
│  ├─ 30-return-exchange.md
│  ├─ 40-logistics.md
│  ├─ 50-order-fulfillment.md
│  ├─ 60-invoice.md
│  ├─ 70-workflow-sla.md     # 流程与 SLA 参考文档，不占 policy_ref
│  ├─ 90-fallbacks.md
│  └─ 91-comfort.md
├─ scripts/                  # 标准话术
│  ├─ 00-common.md
│  ├─ 10-quality.md
│  ├─ 20-wrong-item.md
│  ├─ 30-return-exchange.md
│  ├─ 40-logistics.md
│  ├─ 50-order-fulfillment.md
│  ├─ 60-invoice.md
│  ├─ 90-reject.md
│  ├─ 91-gate.md
│  └─ 92-comfort.md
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

- 一个 H2 小节 = 一条政策，`policy_ref` 全局唯一
- 必须包含 `policy_ref`，与 `app/order_ops/policy.py` 的判定依据完全一致
- 必须字段：`policy_ref`、`problem_types`、`ticket_types`、`freight_payer`、`sla_hours`、`need_human`
- `problem_types` 使用问题类型（`全部` 表示通配）；`ticket_types` 使用规范工单类型 token，多个用 `/` 分隔
- 正文结构：必须包含 **适用条件**、**处理结论**；建议补充 **话术要点**、**例外边界**
- `70-workflow-sla.md` 是流程/SLA 参考文档，不定义 `policy_ref`

### 2. 标准话术 `doc_type: script`

- 一个 H2 小节 = 一个场景话术
- 必须包含 `script_id`、`scene`、`variables`、`template`
- 建议字段：`emotion`、`policy_ref`、`tone`、`max_length`、`forbidden`
- 语义召回字段：`scene_desc`（自然语言适用场景说明）、`user_phrases`（用户常见说法，用 `；` 分隔）——只用于向量检索键，不参与模板渲染
- 门禁/安抚类话术额外使用 `gate_verdict`、`resolution`、`comfort_role`（`skeleton` / `open` / `reassure` / `closing`）
- 话术不得改变政策结论，不得承诺政策之外的补偿

话术元数据示例：

```markdown
## 质量问题 · 换货

- script_id: SCR-QLTY-EXCHANGE-001
- doc_type: script
- scene: 质量问题 / exchange / 建议阶段
- scene_desc: 签收15天内商品出现质量问题，用户明确要求换货，运费商家承担
- user_phrases: 东西坏了想换一个；刚收到就碎了能换吗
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
- 规则级 `status`（`active` / `draft`）为准，文件头不再写 `status`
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
- 商品文档由 `database/generate_product_docs.py` 从 `database/products_seed.json` 生成，不要手工改价格等主数据
- 类目文件包含 `类目售后说明` + 每个商品一个 H3 小节
- 商品 H3 元数据只保留 `doc_type`、`product_id`、`category`
- 正文只保留 **商品描述**、**可选规格**（SKU + 规格，不含价格）、**售后提示**
- 不维护库存、实时价格、保修月数、是否特殊类目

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
- `catalog.json`：机器可读索引，由 `python -m app.knowledge.catalog` 从 Markdown 自动生成，包含文档路径、类型、ID 与统计；测试会校验它与实际文件一致

## 向量检索（已实现）

1. **权威层（精确/结构化）**：Markdown 解析为按 `policy_ref` / `script_id` / `rule_id` / `product_id` 精确查询的结构化数据，仍是最终内容来源。
2. **语义层（ChromaDB + 千问 Embedding）**：`app/knowledge/chunks.py` 按政策 / 话术 / 商品 / 类目切成 chunk，`app/knowledge/indexer.py` 持久化到远端 ChromaDB；metadata 保留 `doc_type`、`policy_ref`、`script_id`、`product_id`、`category`、`problem_type`、`ticket_type`、`gate_verdict` 等过滤字段；collection metadata 记录 `embedding_model` / `embedding_dim`，不匹配时跳过召回并提示重建。
3. **主要用途**：分类前召回相关政策条款摘要；话术元数据打分未命中时召回候选 `script_id`；回复 Agent 参考同类场景话术风格。
4. **检索链路**：精确/结构化查询优先 → 向量召回候选 ID → 回权威层取全文/模板/规则 → 输出必须带引用 ID 与 `path`，禁止无来源生成。
5. **不做语义召回的内容**：赔付金额与审批阈值、话术模板渲染结果、商品价格/规格/库存、订单与物流事实。
6. **索引维护**：`python -m app.knowledge.index --rebuild`（全量）/ `python -m app.knowledge.index`（按内容 hash 增量）/ `--dry-run`（统计）；换 Embedding 模型或维度后必须重建。
7. **一致性测试**：`policy_ref` 唯一且覆盖 `order_ops/policy.py`；`script_id` / `rule_id` 唯一；话术与赔付引用的 `policy_ref` 必须存在；商品文档与种子数据一致；`catalog.json` 与文件一致。
