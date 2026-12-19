# 橙心售后 · 多角色售后工单与 Agent 系统

课程实践项目：面向电商售后场景的三端协同系统。

消费者提交售后申请后，系统先由分类 Agent 判断问题类型，再检索知识库并校验商品/订单事实，最后由回复 Agent 生成话术。可自动处理的方案会直接结案；未发货订单的换货、改规格和改地址会转商家确认，商家接受后由系统回写订单；信息不足时向买家追问，需要人工核实或用户不满意时转平台人工。进入人工阶段后创建会话并开放对话框，平台客服可以按工单类型逐步推进处理流程，也可以邀请商家加入会话。

> **商家端可以参与被邀请的会话，并处理自己店铺未发货订单的改规格/改地址确认请求；工单正文、AI 分析和平台订单模块对商家仍不可见。**

## 技术栈

| 层 | 技术 |
| --- | --- |
| 前端 | Vue 3、TypeScript、Vite、Vue Router、Pinia、Element Plus |
| 后端 | FastAPI、Pydantic v2、SQLAlchemy 2、PyMySQL |
| 数据库 | MySQL 8（本地演示可切换 SQLite） |
| Agent | LangGraph 编排：分类 Agent → 知识检索 Agent → 回复 Agent；规则/校验确定性；DeepSeek + 关键词/模板兜底；LangSmith 可选观测 |
| 认证 | 服务端 session token、Argon2 密码哈希、72 小时有效期 |

## 已实现功能

### 消费者端

- 注册、登录、3 天内免登录
- 我的订单按状态分类：待付款、待发货、待收货、待评价、已完成、退款/售后、已取消
- 提交售后申请，用户侧统一使用「售后」而不是「工单」；可按商品项选择本次退回数量
- 文本只提到部分商品或部分数量（买 2 退 1）时自动收敛；数量/含糊冲突先澄清；描述中的商品与本次勾选商品不一致时直接驳回并提示重新发起工单、勾选正确商品
- 待付款订单也可以发起售后，直接取消订单且不产生退款
- 未完成的售后可以主动取消，订单不会产生变更
- 退货退款：确认后先寄回，平台确认收货后自动退款
- AI 自动处理售后，展示问题类型、处理建议和工单类型
- AI 阶段只给出处理方案，用户确认后才执行订单变更
- 分类置信度较低时先展示方案并提示，由用户决定是否接受，不直接转人工
- 信息不足时可以补充描述，AI 会重新处理；乱码/误输入先澄清一次，仍无法识别则驳回，不再转人工
- 明显与售后无关或恶意的内容直接驳回；明确要求转人工时直接进入人工会话
- 用户确认已解决后自动执行订单结果：未发货退款直接退款/取消订单；其他阶段退款超过 100 元转人工审核
- 开票、催发货等信息型工单校验通过后自动结案，不再等待买家确认
- 商家确认超时自动结束申请并提示买家重新提交，不再转平台人工
- 用户不满意时转人工
- 只有转人工后，才开放与平台客服的人工会话
- 商家被邀请后，消费者可以看到商家客服消息

### 平台客服端

- 工单中心：AI 处理中 / 转人工 / 已结束分类，支持搜索
- 工单详情展示分类结果卡片：问题类型、工单类型、置信度、判断依据
- 查看 Agent 完整执行链路、订单事实、用户反馈和转人工原因
- 按工单类型逐步推进处理流程（自动 / 人工 / 外部步骤），所有操作留痕
- 人工结案：选择处理结果（已退款 / 已换货 / 已维修 / 已驳回 / 已关闭），可填写退款金额、退回物流单号和备注
- 订单查询：按订单号、消费者、手机号、商品搜索
- 用户会话：只在转人工后出现；支持接入、回复、结束会话
- 搜索商家并邀请商家加入会话

### 商家端

- 展示平台邀请加入的会话
- 展示自己店铺未发货订单的换货/改规格/改地址确认请求
- 处理在途退货的快递拦截、拦截失败提示和确认收货退款
- 可以和消费者、平台客服共同沟通
- 无工单正文、AI 分析、平台订单模块入口
- 后端接口同样禁止访问工单正文和平台数据

## 售后处理链路

```text
消费者提交售后申请
        ↓
创建工单（AI 处理中，后台任务执行）
        ↓
LangGraph: 分类 Agent（子图）
   classify_problem（DeepSeek 温度 0 + 关键词兜底）
   → 先判 intent（after_sale / unclear / gibberish / unrelated / complaint / abuse / human_request）
   → 订单事实（order_ops）
   → 商品信息（product_ops）
   → 规则工具 decide_ticket_type（order_ops/policy.py）
   输出：intent / problem_type / action / ticket_type / policy_ref / confidence
        ↓
LangGraph: 订单状态门禁
   按 OrderPhase 校验允许的问题类型/工单类型
   不合理的直接驳回（如未付款退款、未签收质量问题、已签收取消）
   产出有效决策（ticket_type / policy_ref / resolution），必要时生成替代方案
        ↓
LangGraph: 知识检索 Agent（独立子图，所有分支统一进入）
   按 policy_ref / ticket_type / problem_type / product_id 检索
   政策条款、标准话术、赔付规则、商品文档 → citations
   替代方案额外检索每个选项的 policy_ref
        ↓
分派：
├─ allow → 回复 Agent
│    整合分类 + 检索结果，输出 reply / resolution / order_update_plan
│    只表达结论，不得改变规则决策；LLM 失败用模板兜底
└─ reject / clarify / human / alternative → 门禁回复
     使用知识库模板填充 reason / needed_info / intro / options
     替代方案选项仍由代码确定性生成；不调用 LLM
        ↓
LangGraph: 校验节点
   结论一致性 / 金额 / 引用 / 禁用承诺；失败重试一次（回到原回复渲染器）后转人工
        ↓
LangGraph: 落库节点
   写入工单结果与 Agent 轨迹；待反馈 / 转人工 / 打回
        ↓
用户反馈
├─ 已解决 → 工单结束，售后状态完成
└─ 不满意 → 转人工，创建/复用人工会话
        ↓
平台客服按流程推进 / 提交处理结果
        ↓
订单操作模块回写订单（退款、换货、维修、驳回、关闭）
```

任何步骤异常都会转人工，工单不会卡在「处理中」。每个步骤都会写入 `ticket_agent_runs`（含处理轮次 `run_round`、状态门禁/门禁回复节点、分类与回复的输入/输出 token、重试与降级错误信息），平台端可查看按轮次分组的执行轨迹与 LLM 调用明细。`tickets.ai_result_json.llm_usage` 汇总 token 与每次调用的尝试记录，详情接口同时返回 `token_usage`。用户确认满意后，再根据 `order_update_plan` 调用内部订单工具（后置实现）。

## 问题类型与工单类型

### 问题类型（分类 Agent 判定）

| 问题类型 | 说明 |
| --- | --- |
| 质量问题 | 商品本身有问题、运输受损，包含维修/保修询问 |
| 发错货 | 收到的 SKU、规格、颜色、数量与订单不一致 |
| 退换货申请 | 商品没毛病，不喜欢、不合适、七天无理由 |
| 物流未收到 | 已发货但未送达、停滞、丢件、错投、签收存疑 |
| 订单履约 | 未发货时的催发货、改地址/规格、取消订单 |
| 发票与凭证 | 开票、补开、重开、改抬头、发票违规诉求 |
| 其他 | 乱码、闲聊、无理诉求、要求转人工等 |

### 工单类型（规则表判定）

仅退款、退货退款、换货、维修、物流跟进、催发货、订单修改、开票、不予受理、其他处理。

每条规则结论都带 `policy_ref`，与知识库条款一一对应。

## 人工处理与流程编排

平台端为每种工单类型配置处理步骤，步骤分为：

- `auto`：代码自动完成
- `manual`：必须人工处理
- `external`：外部系统（演示环境为模拟）

客服调用 `POST /api/v1/platform/tickets/{id}/advance` 完成当前步骤并推进到下一步。客服点「完成本步」即视为接手工单。流程走完最后一步自动结案，并按工单类型推断默认处理结果：

| 工单类型 | 默认处理结果 |
| --- | --- |
| 仅退款 / 退货退款 | 已退款 |
| 换货 | 已换货 |
| 维修 | 已维修 |
| 不予受理 | 已驳回 |
| 其他 | 已关闭 |

人工也可以通过 `POST /api/v1/platform/tickets/{id}/resolve` 直接提交实际处理结果，覆盖默认值。

## 订单结果回写

`app/order_ops/` 是内部订单操作模块，**不暴露 HTTP 接口**，由结案接口、流程推进、AI 打回和用户满意反馈调用。

| 处理结果 | 订单变化 |
| --- | --- |
| 已退款 | 默认全额退款；未发货订单置为已取消，已签收订单保持/置为已完成；全额时支付状态改为已退款 |
| 已换货 | 售后状态完成，不产生退款 |
| 已维修 | 售后状态完成，不产生退款 |
| 已驳回 | 售后状态改为已驳回 |
| 已关闭 | 售后状态完成 |

补充规则：

- 退款金额可部分填写，不能为负、不能超过实付金额
- 重复提交幂等，不会累加，也不会把已退金额改小
- 全额退款同步更新订单明细的退款数量和金额；部分退款按支付比例分摊
- 存在售后工单的订单禁止删除
- 模块只 `flush` 不 `commit`，事务由调用方控制

## 知识库与商品信息

知识库按数据类型分层，避免把所有信息都塞进向量库：

| 数据 | 存放位置 | AI 访问方式 | 向量化 |
| --- | --- | --- | --- |
| 售后政策、标准话术、赔付规则 | `knowledge_base/` | 精确查询 + 语义召回（仅候选引用） | ✅ |
| 商品描述与售后说明 | `knowledge_base/products/` | 按 ID 精确回链 + 语义召回 | ✅ |
| 商品价格、规格、保修、特殊类目 | `products` / `product_skus` 表 | 按 ID / SKU 精确查询 | ❌ |
| 订单、物流、金额 | 订单表 | 通过 `app/order_ops` 受控查询 | ❌ |

```text
knowledge_base/
├─ README.md                 # 编写规范与向量化计划
├─ catalog.md                # 人工可读索引
├─ catalog.json              # 机器可读索引
├─ policies/                 # 售后政策
├─ scripts/                  # 标准话术
├─ compensation/             # 赔付规则
└─ products/                 # 商品描述与售后说明
```

- 政策、话术按 H2 小节切分；商品文档每个商品一个 H3 小节
- 政策保留 `policy_ref`，与规则引擎的判定依据一一对应
- 话术保留 `script_id`、场景、变量和禁用承诺；`scene_desc` / `user_phrases` 仅用于语义召回索引
- 赔付规则保留 `rule_id`、金额区间、审批阈值和证据要求
- 商品价格、规格、保修期以数据库为准，商品文档补充描述与可选规格

向量检索采用“权威层 + 语义层”两层：`app/knowledge/` 下的 `chunks.py` / `indexer.py` 把知识切块写入远端 ChromaDB，`semantic.py` 用千问 Embedding 做候选召回；召回结果只返回 `policy_ref` / `script_id` / `product_id` 等引用，正文、话术模板与金额阈值仍回到 Markdown 精确查询。分类前会召回相关条款摘要注入分类 prompt，话术元数据打分未命中时用语义召回兜底，回复 Agent 会参考同类场景话术与用户原话。向量库或 Embedding 未配置/调用失败时自动降级为原有精确查询流程。

索引维护命令：

```bash
python -m app.knowledge.index --rebuild   # 全量重建（首次或换模型/维度后）
python -m app.knowledge.index             # 按内容 hash 增量更新
python -m app.knowledge.index --dry-run   # 只查看切块统计
python -m app.knowledge.semantic "东西坏了想换一个"  # 语义召回自检
```

## 项目目录

```text
.
├─ app/                              # FastAPI 后端
│  ├─ agents/
│  │  ├─ classification/             # 分类 Agent 子图：文本分类 + 事实 + 规则
│  │  ├─ retrieval/                  # 知识检索 Agent 子图
│  │  ├─ reply/                      # 回复 Agent 节点
│  │  ├─ graph/                      # LangGraph 主图、校验、落库、运行器
│  │  ├─ llm_client.py               # DeepSeek / OpenAI 兼容客户端
│  │  ├─ problem_classifier.py       # 分类核心（模型 + 关键词兜底）
│  │  └─ reply_writer.py             # 回复生成核心（模型 + 模板兜底）
│  ├─ api/
│  │  ├─ deps.py                     # Bearer session、角色权限依赖
│  │  └─ v1/
│  │     ├─ router.py
│  │     └─ endpoints/               # auth / buyer / platform / merchant API
│  ├─ core/                          # 配置、安全、枚举与流程常量
│  ├─ db/                            # engine / session / 演示数据种子
│  ├─ models/                        # SQLAlchemy 模型
│  ├─ order_ops/                     # 内部订单 CRUD 与售后领域逻辑
│  │  ├─ repository.py
│  │  ├─ query.py                    # AI 只读订单快照
│  │  ├─ state.py                    # 订单阶段策略与状态门禁
│  │  ├─ policy.py                   # 工单类型纯规则判定
│  │  ├─ spec_matching.py            # 换货规格提取与匹配
│  │  ├─ order_modify.py             # 未发货订单规格/地址修改
│  │  ├─ ticket_status.py            # 工单状态集合与售后状态回算
│  │  ├─ after_sale.py
│  │  ├─ confirmation.py             # 用户确认后的订单回写
│  │  └─ README.md
│  ├─ execution/                     # 用户确认后的执行 Agent
│  │  ├─ state.py                    # 执行状态机
│  │  ├─ safety.py                   # 计划哈希与金额审查
│  │  └─ service.py                  # 退货/收货/退款工具编排
│  ├─ product_ops/                   # 内部商品信息查询（AI 使用）
│  │  ├─ query.py
│  │  └─ README.md
│  ├─ knowledge/                     # 知识加载与检索（政策/话术/赔付/商品文档）
│  ├─ schemas/                       # Pydantic 接口模型
│  ├─ services/
│  │  ├─ merchant_confirmation_service.py  # 商家确认编排/过期/展示
│  │  ├─ ticket_service.py           # 工单、结案、流程推进
│  │  ├─ order_service.py            # 买家/平台订单查询
│  │  └─ conversation_service.py     # 会话与转人工
│  └─ main.py                        # FastAPI 入口
├─ database/
│  ├─ schema.sql                     # 完整 MySQL 表结构
│  ├─ products_seed.sql              # 商品主数据 + SKU 建表与测试数据
│  ├─ products_seed.json             # 44 个商品、128 个 SKU 的 JSON 测试数据
│  ├─ seed_orders_50.sql             # 50 条订单和 72 条明细种子
│  ├─ testset_orders_seed.json       # 29 条测试集专用订单（按商品组合+阶段去重）
│  ├─ orders_seed_data.json          # 后端自动种子使用的订单快照
│  └─ generate_orders_seed.py
├─ knowledge_base/                   # 政策、话术、赔付规则、商品文档
├─ frontend/                         # Vue 3 前端
├─ tests/                            # FastAPI + SQLite 测试
├─ CHANGELOG.md                      # 更新日志
├─ main.py                           # 兼容入口，也可直接在 PyCharm 运行启动后端
└─ pyproject.toml
```

## 快速启动

### 1. 配置环境变量

```bash
cp .env.example .env
```

Windows PowerShell：

```powershell
Copy-Item .env.example .env
```

至少需要配置：

```env
DATABASE_URL=mysql+pymysql://root:你的密码@127.0.0.1:3306/after_sale_agent?charset=utf8mb4
PLATFORM_REGISTER_INVITE_CODE=你的平台邀请码
```

ChromaDB 向量库（可选，远端通过 Tailscale 内网访问；未启用时不影响现有流程）：

```env
CHROMA_ENABLED=true
CHROMA_HOST=100.73.70.4
CHROMA_PORT=8000
CHROMA_SSL=false
CHROMA_TOKEN=
CHROMA_COLLECTION=after_sale_knowledge
```

千问 Embedding（OpenAI 兼容 `/embeddings` 接口，用于语义召回；未启用时自动降级）：

```env
EMBEDDING_ENABLED=true
EMBEDDING_API_KEY=你的 DashScope API Key
EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
EMBEDDING_MODEL=qwen3.7-text-embedding
EMBEDDING_DIM=1024
SEMANTIC_MIN_SCORE=0.35
```

DeepSeek 另填：

```env
LLM_PROVIDER=deepseek
LLM_API_KEY=你的 DeepSeek API Key
LLM_BASE_URL=https://api.deepseek.com
LLM_MODEL=deepseek-flash
```

售后执行与 LangSmith：

```env
# 非未发货阶段：用户确认满意后，退款金额超过该值转人工审核
ORDER_UPDATE_AUTO_MAX_REFUND=100

# 已付款未发货订单：买家确认后直接退款/取消，不受金额上限限制
AUTO_APPROVE_UNSHIPPED_REFUND=true

# 替代方案出现后，买家未选择的自动关闭时限（分钟）
ACTION_PROPOSAL_TIMEOUT_MINUTES=60

# LangSmith 观测；Key 为空时自动跳过，不产生外部请求
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=
LANGSMITH_PROJECT=orange-after-sale
LANGSMITH_ENDPOINT=https://api.smith.langchain.com
```

说明：

- `.env` 已被 `.gitignore` 忽略，不会提交
- 未配置 `LLM_API_KEY` 时，分类和回复自动使用规则/模板兜底，流程仍可运行
- API Key 只保存在后端，不会进入浏览器
- `LANGSMITH_API_KEY` 留空时，即使 `LANGSMITH_TRACING=true` 也不会产生外部请求；填入 Key 并重启后自动开始上报

### LangSmith 观测（可选）

1. 在 [LangSmith](https://smith.langchain.com/) 创建项目和 API Key
2. 填入 `.env`：

```env
LANGSMITH_TRACING=true
LANGSMITH_API_KEY=你的 Key
LANGSMITH_PROJECT=orange-after-sale
```

3. 重启后端，提交一张售后工单
4. 在 LangSmith 项目里找到 `after-sale-ticket-{ticket_id}`，可查看：
   - 分类子图：分类、订单事实、商品信息、规则工具
   - 知识检索子图：政策、话术、赔付、商品文档
   - 回复、校验、落库节点
   - OpenAI/DeepSeek 调用、token 用量和耗时
   - `problem_type` / `ticket_type` / `policy_ref` 等 metadata

测试环境默认禁用 tracing，不会产生外部请求。LangGraph 会自动上报节点轨迹，OpenAI 客户端通过 `wrap_openai` 接入。

### 2. 启动后端

```bash
uv sync
uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

也可以直接 Run 根目录的 `main.py`。`app/main.py` 是标准 ASGI 入口，`app.main:app` 用于 uvicorn 或 PyCharm FastAPI 配置。

接口文档：<http://127.0.0.1:8000/docs>

后端启动时会：

1. 自动建表，并给已有的 `tickets` 表补新增列
2. 创建三个演示账号和演示商家
3. 如果商品表为空，自动写入 44 个演示商品和 128 个 SKU；已有商品会补齐缺失规格
4. 如果订单表为空，自动写入 50 条演示订单
5. 创建 AI/人工阶段的演示工单和会话

SQLite 快速演示：

```bash
DATABASE_URL="sqlite:///./dev_demo.db" uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

> 如果启动时报 `WinError 10013` 或端口占用，先用
> `netstat -ano | findstr :8000` 检查 8000 是否已被另一个服务占用。

### 3. 启动前端

```bash
cd frontend
npm install
npm run dev
```

访问：<http://127.0.0.1:5173>

## 演示账号

| 端 | 账号 | 密码 |
| --- | --- | --- |
| 消费者 | `13812345678` | `Demo1234` |
| 平台客服 | `agent01` | `Platform1234` |
| 商家 | `merchant01` | `Merchant1234` |

平台客服注册邀请码由 `.env` 中的 `PLATFORM_REGISTER_INVITE_CODE` 决定；本地默认示例值为 `ORANGE-PLATFORM-2026`，建议自行替换。

右侧固定竖排三个角色选项卡，分别进入三个独立端。三个端登录状态相互独立，可在同一个浏览器中同时打开三个标签页完成联动演示。

## 主要接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| POST | `/api/v1/buyer/tickets` | 提交售后，后台触发处理流水线 |
| GET | `/api/v1/buyer/tickets/{id}` | 查看售后详情（不返回内部 Agent 轨迹） |
| POST | `/api/v1/buyer/tickets/{id}/feedback` | 用户满意 / 不满意转人工 |
| POST | `/api/v1/buyer/tickets/{id}/choose-action` | 选择 AI 给出的替代处理方案 |
| GET | `/api/v1/platform/tickets` | 工单中心，按分组/状态/关键词筛选 |
| POST | `/api/v1/platform/tickets/{id}/advance` | 完成当前流程步骤 |
| POST | `/api/v1/platform/tickets/{id}/resolve` | 提交人工处理结果并结案 |
| PATCH | `/api/v1/platform/tickets/{id}` | 标记已解决 / 关闭 |
| GET | `/api/v1/platform/orders` | 平台订单查询 |
| GET | `/api/v1/merchant/conversations` | 商家受邀会话列表 |
| GET | `/api/v1/merchant/confirmations` | 商家确认请求列表（可按状态筛选） |
| POST | `/api/v1/merchant/confirmations/{id}/accept` | 商家接受改规格/改地址，系统更新订单 |
| POST | `/api/v1/merchant/confirmations/{id}/reject` | 商家拒绝请求并填写原因 |
| GET | `/api/v1/merchant/return-executions` | 商家在途退货处理列表 |
| POST | `/api/v1/merchant/return-executions/{id}/intercept` | 商家确认快递拦截成功/失败 |
| POST | `/api/v1/merchant/return-executions/{id}/confirm-receipt` | 商家确认收到退货并自动退款 |

## 测试

后端测试使用独立 SQLite 数据库，不依赖本地 MySQL：

```bash
uv run pytest -q
```

当前共 214 个测试，覆盖：

- 三端登录和角色隔离
- 订单列表与平台搜索
- 新分类流水线：问题类型、工单类型、Agent 轨迹
- 无法识别工单自动打回，且订单售后状态同步为已驳回
- 用户不满意转人工、平台接入、发送消息、邀请商家
- 商家会话数据中不包含工单、订单字段
- 人工退款结案后订单金额、支付状态、售后状态正确
- 部分退款保持支付状态
- 流程走完自动结案并回写订单
- 订单 CRUD、删除保护、退款幂等
- 商品按 ID / SKU 查询、关键词与类目检索、售后画像
- 知识库 `policy_ref` 覆盖完整性
- LangGraph 分类 → 知识检索 → 回复 → 校验完整链路
- 门禁分支统一走知识检索：驳回/澄清/转人工/替代方案使用知识库模板并记录真实引用
- 替代方案检索每个选项的 policy_ref；门禁回复重试回到门禁渲染器，不丢失选项
- 知识检索：政策、话术、赔付规则、商品文档
- 信息不足时进入待补充信息并可重新处理；澄清回复明确说明需补充的信息与提交方式，详情页同步展示具体 `needed_info`
- 分类前输入门禁：建单/补充信息提交时拦截空白、乱码、纯符号、重复字符、键盘乱敲，返回 422 让用户重填；不创建工单、不改订单售后状态、不触发 AI
- 乱码检测统一由 `app/core/input_gate.py` 提供，分类器规则兜底复用同一实现
- 工单静态上下文 `input_context_json`：建单固化商品项/勾选范围/紧凑商品主数据，易变订单状态与退款实时查询；运行器合并注入 State，分类节点不再自行查库，旧工单回退实时查询
- 分类器 intent 检测（兜底）：乱码/误输入澄清一次后驳回；无关/恶意直接驳回；明确转人工直接进入人工会话
- 纯情绪/投诉/纯辱骂（无具体售后诉求）识别为 `complaint`，走情绪安抚：知识库模板「情绪开头 → 对象安抚 → 条件化可选操作 → 收尾」，只有订单符合条件才提示 7 天无理由；落库 `awaiting_feedback`，可确认结案或转人工
- 安抚话术模板放在知识库 `scripts/92-comfort.md`，政策 `policies/91-comfort.md`；安抚回复由确定性渲染器拼装，不调 LLM
- 测试集共 107 条用例：quick 引擎覆盖输入门禁、intent 与特殊意图；sandbox 引擎覆盖入口门禁、静态上下文注入、知识检索、安抚选项条件、转人工等全链路校验
- 工单 Agent 日志增强：`ticket_agent_runs` 记录 `run_round`、`gate` / `gate_reply` 节点、校验历史 `verify_history`、分类/回复重试与降级 token、错误信息；LLM JSON 解析失败也保留 usage，`TicketOut.token_usage` 按 Agent 汇总
- 测试集 Token 统计：quick 记录分类调用 token；sandbox 从沙箱工单 Agent 轨迹汇总 token 与 LLM 调用次数；测试运行与逐用例结果落库 `prompt_tokens/completion_tokens/total_tokens/llm_calls` 并在页面展示
- 每一步耗时统计：Graph 节点统一记录耗时到 `State.timings`，`ticket_agent_runs.duration_ms` 覆盖分类、订单/商品查询、规则判定、门禁、知识检索、回复/门禁回复、校验全部步骤，写入 `ai_result_json.timings`（含检索子步骤与 `flow_total`）；工单抽屉显示步骤耗时与总耗时，沙箱结果同步输出 `timings` 与各步骤耗时
- 用户确认满意后自动执行订单结果
- 非未发货阶段退款超过 100 元或信息不足时正确转人工
- 未发货退款确认后直接退款并取消订单；部分商品退款只退所选商品
- 商品项数量退款：买 2 退 1、部分商品退款、执行单数量与计划哈希校验
- 商品不匹配：文本提到的商品与本次勾选/订单商品不一致时，直接驳回并结案，明确提示重新发起工单并勾选正确商品（保留数量冲突澄清与范围内收敛）
- 测试集用例可在线编辑：`GET /platform/testset/options` 提供工单类型/问题类型/动作/意图/政策/话术/商品等下拉选项，`PATCH /platform/testset/cases/{id}` 保存描述、阶段、商品项与期望字段；期望字段在页面使用下拉/多选/标签输入；修改商品项或阶段时自动同步 `fixture_order_no` 与专用测试订单
- 测试集全量运行支持异步任务：`POST /platform/testset/jobs` 启动后台任务，`GET /platform/testset/jobs/{id}` 轮询进度，`POST /platform/testset/jobs/{id}/cancel` 请求取消（停止未开始用例、当前用例结束后标记 cancelled 且不落库）；测试集页面显示实时进度条、通过/未通过计数与取消按钮
- 测试集用例统一到数码/服饰/食品三大类，显式绑定商品 items 与 fixture_order_no；新增纯棉短袖T恤、无线蓝牙耳机、定制刻字蛋糕 3 个商品及商品文档；主库新增 29 条 `order_source=testset` 专用测试订单并由启动 seed 幂等同步，沙箱按真实订单号克隆到内存并动态计算阶段时间
- 文本范围识别：只退某商品/部分数量自动收敛，提到未勾选商品/超数量时澄清并列出当前勾选摘要
- 未发货退货自动走仅退款，不再直接转人工
- 开票/催发货信息型工单校验通过后自动结案
- 待付款订单取消后订单关闭、退款金额为 0
- 待付款订单修改地址/规格转人工确认
- 已取消订单不可再次发起售后
- AI 回复只提供方案，禁止声称已执行订单变更
- 订单状态门禁矩阵：未付款退款、未签收质量问题、已签收取消等直接驳回
- 订单阶段流转守卫：未付款不能退款、未签收不能换货/维修
- 低置信度安全决策先进入待用户确认，不直接转人工
- 用户不满意后再转人工
- 消费者取消未完成售后，订单售后状态自动回算
- 已解决/已关闭/已取消工单不能重复取消
- 退货退款：用户确认后创建执行单，平台确认收货后才自动退款
- 已付款未发货：确认后直接退款并取消订单，不再按金额转人工；部分商品退款只退所选商品
- 执行单状态机、计划哈希校验、金额校验与审计记录
- 已付款未发货换货/改规格：AI 从表单描述提取目标规格并校验商品 SKU，商家确认后更新订单
- 换货描述不清晰时追问可选规格，买家可在详情页一键选择；确实无其他规格时直接给出结论
- 未发货订单的收货地址修改：AI 提取新地址，商家确认后更新订单收货信息
- 商家确认仅支持商品目录中的同价规格，执行结果写入 `order_modify` 审计记录
- 商家确认超时自动结束申请并提示买家重新提交，订单售后状态回算为已拒绝
- 不合理/当前不可执行的诉求优先给出替代方案：在途退货拦截退款、未付款取消、未发货取消退款、已签收 7 天退货
- 在途退货退款由商家拦截快递、确认收货后自动退款；拦截失败提示买家拒收
- 替代方案先选择、查看整合后的处理详情，再确认执行；确认前可返回重选
- 方案出现后 1 小时内未选择，或选中后 1 小时内未确认，工单自动关闭

前端构建：

```bash
cd frontend
npm run build
```

## 数据库说明

应用连接信息以 `.env` 为准。核心表：

| 表 | 说明 |
| --- | --- |
| `users` | 用户账号 |
| `auth_sessions` | 登录会话 |
| `merchants` | 商家资料 |
| `products` | 商品主数据（类目、保修、特殊类目、售后说明） |
| `product_skus` | 商品 SKU（编码、规格、参考价） |
| `orders` | 订单主表 |
| `order_items` | 订单商品明细 |
| `tickets` | 售后工单（含问题类型、工单类型、分类置信度、流程进度、处理结果） |
| `ticket_agent_runs` | Agent 执行记录（轮次、门禁、token、耗时、输入输出与错误） |
| `ticket_executions` | 售后执行单：退货物流、平台收货、退款与审计 |
| `conversations` | 人工会话 |
| `conversation_messages` | 会话消息 |

关键状态：

- `order_status`：`pending_payment` / `pending_shipment` / `shipped` / `received` / `completed` / `refunding` / `cancelled`
- `payment_status`：`unpaid` / `paid` / `refunding` / `refunded` / `closed`
- `ticket_status`：`ai_processing` / `awaiting_clarification` / `awaiting_feedback` / `waiting_human` / `human_processing` / `executing` / `resolved` / `closed` / `cancelled`
- `after_sale_status`：`none` / `processing` / `completed` / `rejected`

`database/schema.sql` 为完整 MySQL 表结构，后端启动时也会自动建表并为旧 SQLite 数据库补列。

## 安全边界与演示限制

- 这是课程 Demo，不应直接用于生产环境
- 课题项目为降低复杂度，商品类目只覆盖三类：**数码、服装（种子数据与知识库中类目名为「服饰」）、食品**；演示数据中的家居、运动、美妆、母婴等仅作扩展示例，不作为测试集主要范围
- 应用 session token 存储在浏览器本地，有效期 72 小时；生产建议改成 HttpOnly Cookie
- 应用不保存明文密码，密码使用 Argon2 哈希
- 当前没有邮箱/短信验证、忘记密码、商家资质审核
- 当前使用轮询同步，不包含 WebSocket
- 退款、换货、开票、物流等外部系统均为模拟，没有对接真实支付或仓库
- 知识库已接入 ChromaDB 语义召回（千问 Embedding）；向量库或 Embedding 未配置、调用失败时自动降级为精确/关键词检索
- 商家看不到工单信息和平台订单模块，但三方会话内容对消费者和平台可见

## 后续路线

1. 补充语义召回评测集与阈值调优，接入商品自由文本匹配
2. 完成用户确认满意后的 `order_update_plan` 自动执行与审批阈值
3. 在 LangSmith 中增加评测集、Prompt 对比和转人工率看板
4. 对接真实退款、物流、开票等外部系统
5. 使用 WebSocket 替换轮询同步

更多变更记录见 [CHANGELOG.md](./CHANGELOG.md)。
