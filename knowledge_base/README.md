# 售后条款知识库

存放平台售后规则条款，当前以 Markdown 形式维护，后续接入向量检索。

## 目录结构

```text
knowledge_base/
├─ README.md                 # 本文件：编写规范与向量化计划
├─ catalog.md                # policy_ref ↔ 条款 ↔ 工单类型 索引
└─ policies/
   ├─ 00-compliance.md
   ├─ 10-quality.md
   ├─ 20-wrong-item.md
   ├─ 30-return-exchange.md
   ├─ 40-logistics.md
   ├─ 50-order-fulfillment.md
   ├─ 60-invoice.md
   ├─ 70-workflow-sla.md
   └─ 90-fallbacks.md
```

## 编写规范

1. **一个 H2 小节 = 一条可独立检索的条款**。向量化时按 H2 切块，不要在小节内依赖其他小节的上下文。
2. 每条条款必须包含一块元数据，字段名固定：

   ```markdown
   ## 条款标题

   - policy_ref: 7天无理由
   - problem_types: 退换货申请
   - ticket_types: return_refund / exchange
   - freight_payer: buyer
   - sla_hours: 48
   - need_human: false
   ```

3. `policy_ref` 必须与 `app/services/ticket_type_decider.py` 中规则返回的依据字符串**完全一致**，方便回复生成与后续 RAG 引用回链。
4. 条款正文建议包含：适用条件、处理结论、运费与时限、话术要点、例外边界、检索关键词。
5. 新增规则时同步更新：
   - `app/services/ticket_type_decider.py` 的判定逻辑
   - 本目录对应条款
   - `catalog.md` 索引
   - `tests/test_knowledge_base.py` 的期望集合（如涉及新 policy_ref）

## 状态取值

| 字段 | 取值 |
| --- | --- |
| `freight_payer` | `merchant` / `buyer` / `insurance` / `none` |
| `need_human` | `true` / `false` |
| `ticket_types` | 见 `app/core/constants.py` 的 `TICKET_TYPE_LABELS` |

## 后续向量化计划（尚未实现）

1. 加载 `policies/*.md`，按 H2 切块，保留文件级与条款级元数据。
2. 为每个块生成 embedding（具体模型待定，优先支持中文与长文本）。
3. 写入向量存储（如 pgvector / Chroma / FAISS），保留 `policy_ref`、`problem_types`、`ticket_types` 作为过滤字段。
4. 查询链路：工单文本 → 检索 Top-K 条款 → 与规则判定结果一起交给回复生成；规则判定仍是最终决策，检索只补充解释与话术依据。
5. 增加一致性校验：每个 `policy_ref` 必须能检索到至少一条条款。

当前阶段只维护内容，不引入任何向量库依赖，保证项目可独立运行。
