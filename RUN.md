# 内控专项检查 Agent · 运行说明

对标企业真实专项检查工作流（立项 → 了解 → 风险识别 → 控制测试 → 缺陷认定 →
整改 → 验证 → 报告；无现成制度则从零建立），基于权威内控框架（COSO 2013、
《企业内部控制基本规范》、**全套 18 项应用指引官方原文**、《评价指引》、IIA 标准）
与行业知识库推导。**不接大模型也能完整跑通**（`use_llm=False`），结论可离线复现。

---

## 1. 架构

```
src/
├── state/__init__.py            # ComplianceCheckState（S0–S8 字段）
├── plugins/                     # 检查域插件（W4：新增检查域不改基座）
│   ├── spec.py                  # 插件协议（Rule/Plugin）
│   └── domains/                 # 18 个业务域规则包，共 156 条规则（默认生效 150；资金/销售/核心控制已拆原子题）
├── knowledge/
│   ├── regulations/             # 制度库 36 份（含 18 项应用指引官方原文）
│   ├── defect_grading.py        # 缺陷分级引擎 + 依据回溯
│   └── industries/              # 行业层
├── ic_specialist/
│   ├── director.py              # S0–S8 确定性主逻辑
│   └── templates.py             # 产出物渲染（Markdown）
├── metrics/                     # 量化
│   ├── risk_scoring.py          # 健全度分（0-100，越高越好）
│   ├── risk_index.py            # 风险指数（0-100，越高越差）
│   ├── disposition.py           # 缺陷处置裁量（涉及问责一律人工审批）
│   ├── dashboard.py             # 量化看板（把上三者接到真实结果）
│   └── quality.py               # 产出质量五维评分
├── guardrails/                  # 红线 R1/R2/R3 + 输出契约 + 拒绝清单
├── safety/                      # ARS 五道门
│   ├── sanitize.py  门1 消毒      critic.py   门4 Critic 复核（mode1-7）
│   ├── gate.py      总闸          resolver.py 门5 封印
├── persistence/                 # 案例存档 + 两期对比（compare.py）
├── policy_radar/                # 政策雷达（主动提示，核实状态进交付物）
└── graph/specialist_workflow.py # LangGraph 编排 S0–S8 + HITL
```

**编排：**

```
specialist_scope(S0/S1) → 文档/访谈分析 → specialist_assess(S2/S3)
   → specialist_grade(S4)
       ├─ 有现成制度 → specialist_remediate(S5) → specialist_verify(S6)
       └─ 无现成制度 → specialist_build_system(S8) → specialist_remediate(S5)
                                                   → specialist_verify(S6)
   → specialist_report(S7)
```

> W8 修正：此前「无现成制度」路径从 S8 直接跳到报告，导致被检查方拿到缺陷清单
> 却拿不到整改建议与验证计划。现在建完制度仍走整改主线。

**HITL 决策点**（`hitl=True` 时在 S2/S3、S4、S5 三处 `interrupt` 等待人工确认）。

---

## 2. 运行方式

> **本次评分的实测环境**（所有命令按下述解释器验证过，798 项测试与 7 个端到端场景均在此环境通过；W1 前基线为 422 项）：
> ```bash
> PY="C:/Users/espre/.workbuddy/binaries/python/envs/default/Scripts/python.exe"
> ```
> 系统 Python 与 managed Python 均未装依赖（会报 `No module named pytest` /
> 8 collection errors）。换环境请先 `scripts\setup.bat` 建 `.venv` 并装 `requirements.txt`。

> **Windows 一键脚本**：
> - `scripts\setup.bat` —— 创建 .venv + 装依赖（首次运行一次即可）
> - `scripts\run_demo.bat` —— 离线确定性演示
> - `scripts\start_web.bat` —— 启动 Web 工作台

> **配置加载（2.1.0 起）**：入口（Web 服务与全部脚本）会调用 `src/config.py` 的
> `bootstrap()` **自动读取仓库根目录 `.env`**，并且**不覆盖已存在的环境变量**
> （命令行 `export` / 容器环境变量优先）。所以 `cp .env.example .env` 现在真的生效；
> 此前这一步是静默无效的。**不配置 `.env` 也能完整运行**——确定性引擎不依赖大模型。
> 全部配置项与安全默认值见 §6。

> **启动自检**：`python scripts/g0_check.py` 逐项打印 G0 验收项（配置/持久化/鉴权/LLM 开关）PASS/FAIL
> （版本、配置加载、持久化、外部模型开关、`/healthz`、CSRF、HITL、渲染），
> 任一失败退出码 1，可直接当发布前卡口。

### A. 离线确定性演示（无需 LLM、无需 LangGraph）

```bash
PYTHONPATH=. python scripts/run_specialist_check.py
# 输出 7 份正式文件至 output/
```

### B. LangGraph 主流程（推荐）

```python
from src.graph.specialist_workflow import run_specialist_graph

result = run_specialist_graph({
    "company": "宁波某跨境电子商务有限公司",
    "business_type": "跨境-Temu半托管合规",
    "check_domains": ["core_controls"],        # 不填 = 全量检查域
    "questionnaire": {"segregation_of_duties": "否", "vat_registration": "未注册"},
    "use_llm": False,
}, hitl=False)

result["docs"]["report"]        # 专项检查报告
result["defect_table"]          # 缺陷认定表（含 D-xx 编号）
result["rcm"]                   # 风险控制矩阵
result["quality"]["total"]      # 产出质量分（0-100）
result["dashboard"]             # 健全度分 / 风险指数
```

纯确定性引擎（不经 LangGraph）：`from src.ic_specialist.director import run_specialist_check`。

> **HITL 库 API（2.6.0 起破坏性变更）**：`run_specialist_graph(hitl=True)` **不再自动批准**，
> 会抛 `ValueError`；请改用 `start_specialist_run()/resume_specialist_run()`，
> 仅测试/演示可显式传 `auto_approve=True`（决策记录标 `operator="auto"`）。

### C. Web 工作台

```bash
PYTHONPATH=. python -m src.specialist_web      # 默认 http://127.0.0.1:8501
```

默认只监听本机（`HOST=127.0.0.1`，不是 `0.0.0.0`）。要让同网络的机器访问，必须
**同时**设 `HOST=0.0.0.0` 与 `WEB_AUTH_PASSWORD`，否则进程拒绝启动；设置口令后
浏览器先跳转 `/login`，未登录调用 API 返回 401，启用登录后页面的写操作自动携带
CSRF 头。容器部署与反代见 `DEPLOYMENT_GUIDE.md`。

问卷由插件题库动态生成并按检查域分组；可勾选检查域做专项检查，
可加载行业预填模板（自动带上建议的检查域与归一化答案）。

> **结果区（2.3.0 起）**：产出物按「方案与底稿 / 结论与整改 / 声明与跟踪 / 量化与质量」
> 分组导航；右侧有标题目录锚点；工具条支持复制、下载 `.md`、下载 Word、打印本篇与
> A−/A+ 字号调整。单篇下载走 `/api/export/<case_id>/doc/<doc_key>`，与整份报告共用
> 同一套 Markdown/Word 渲染器。

> **生产形态（2.2.0 起）**：默认 `WSGI_SERVER=waitress`，用 waitress 多线程 WSGI 服务器，
> 不再用 Flask 内置服务器对外服务；只有显式 `WSGI_SERVER=flask`（或 `dev`/`development`）
> 才走开发服务器。镜像构建 / 容器启动 / waitress 路径**本机未实测**，详见 §2E 与
> `DEPLOYMENT_GUIDE.md`。

### D. 命令行交付与跟踪

```bash
python scripts/deliver.py package --case my_case.json --out 交付包/
python scripts/deliver.py compare --prev-id <id1> --curr-id <id2>
python scripts/e2e_check.py          # 端到端 7 场景不变式校验
python scripts/quality_check.py      # 产出质量自检
python scripts/g0_check.py           # G0 自检（2.1.0 验收项，失败 exit 1）
python scripts/import_yyzy.py <pdf>  # 导入应用指引官方 PDF 到制度库
```

### E. 生产运行（waitress，2.2.0 起）

生产/容器部署用 **waitress**（多线程、带超时保护的 WSGI 服务器），Flask 内置服务器只用于开发调试。
`src.specialist_web` 同时提供 `create_app()` 工厂，也可交给 gunicorn 等外部 WSGI 服务器
（WSGI 入口：`src.specialist_web:create_app`）。

| 变量 | 默认 | 行为 |
|---|---|---|
| `WSGI_SERVER` | `waitress` | `waitress` → 用 waitress；`flask` / `dev` / `development` → Flask 内置服务器；**其它非法值** → 打印 `[警告] 未知 WSGI_SERVER=xxx，回退 Flask 开发服务器` 后走 Flask。大小写不敏感 |
| `WAITRESS_THREADS` | `4` | waitress 工作线程数（非法值/0 按 4 处理，负数按 1；仅 `WSGI_SERVER=waitress` 时生效） |

```bash
# 默认即尝试 waitress（镜像内已装 waitress==3.0.2）
PYTHONPATH=. python -m src.specialist_web

# 明确用 Flask 开发服务器（仅本机调试）
WSGI_SERVER=flask PYTHONPATH=. python -m src.specialist_web
```

- **未安装 waitress 时**会打印 `[提示] 未安装 waitress（pip install waitress），回退 Flask 开发服务器。`
  并继续启动（不退出）——开发机不装也能跑，生产镜像已把依赖锁进 `requirements.txt`。
- Dockerfile 已设 `ENV WSGI_SERVER=waitress` + `ENV WAITRESS_THREADS=4` + `HEALTHCHECK`
  （`python -c` 探 `127.0.0.1:${PORT}/healthz`，不依赖 curl）；compose 也配了等价的 `healthcheck`。
- ⚠️ **本机未实测**：当前交付环境没有 Docker，也没有安装 waitress，
  「镜像构建 / 容器启动 / waitress 实际承载请求」均**未在本机验证**，只做了配置与文档自洽检查。

---

## 3. 关键不变式（改动代码时不得破坏）

| # | 不变式 | 守门测试 |
|---|---|---|
| I1 | 每条缺陷都能挂到已采集证据（无据定性 = 编造） | test_evidence_integrity |
| I2 | 依据要么可回溯制度库原文，要么明确标注未收录 | test_w5_regulations |
| I3 | 未取得量化损失依据时不得出现凭空金额，也不得用金额定级 | test_evidence_integrity |
| I4 | 输入不足以支撑结论时不得给出"有效"（只能"无法评定"） | test_w7_robustness |
| I5 | 政策雷达核实状态必须进交付物 | test_evidence_integrity |
| I6 | 两期对比中「没查到」不得被当成「已整改」 | test_w9_delivery |
| I7 | 重大缺陷处置建议一律标须人工审批 | test_w10_dashboard |
| I8 | 量化分必须公开公式；覆盖率 < 40% 不出分 | test_w10_dashboard |
| I9 | 整改时限按等级单调（重大 ≤ 重要 ≤ 一般） | test_w7_robustness |

---

## 4. API

工作台共 **28 条路由**：原有 19 条 + W1（2.1.0）新增 5 条安全/续跑入口 + W2（2.2.0）新增 2 条异步进度入口 + W3（2.3.0）新增 1 条单篇文档导出 + W7（2.7.0）新增 1 条 Excel 台账导出。

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | Web 界面 |
| GET | `/healthz` | 健康检查（公开）：`ok` / `version` / `persistence` / `llm_enabled` / `auth_enabled` / `langgraph` |
| GET/POST | `/login` | 登录页 / 提交口令（仅设置 `WEB_AUTH_PASSWORD` 后启用，否则 302 回 `/`） |
| GET | `/logout` | 退出登录 |
| POST | `/api/check` | 跑一次检查并存档（返回 `summary` / `docs` / `docs_html` / `case_id`） |
| POST | `/api/check/start` | **W2**：启动异步检查，返回 `task_id`（中栏真实进度用；缺公司名 400） |
| GET | `/api/check/progress/<task_id>` | **W2**：查询异步任务进度（`status/step/node/phase/elapsed_s`，完成时附 `result`） |
| POST | `/api/check/hitl` | 启动带人工确认的检查，推进到第一个决策点 |
| POST | `/api/check/hitl/resume` | 注入人工决策继续推进（`thread_id` + `decision`） |
| GET | `/api/check/hitl/pending` | 待人工确认的运行列表（重启后可继续） |
| GET | `/api/check/hitl/pending/<thread_id>` | 读取待确认现场（中断载荷，供"继续确认"展示） |
| POST | `/api/check/hitl/cancel` | 放弃待确认运行并标记 `abandoned`（缺 `thread_id` → 400，不存在 → 404） |
| GET | `/api/prefill` | 按业务类型取预填模板（含建议检查域） |
| GET | `/api/cases` · `/api/cases/<id>` | 案例列表 / 详情（详情附渲染后的 `docs_html`） |
| DELETE | `/api/cases/<id>` | 删除案例 |
| GET | `/api/cases/compare?a=&b=` | 两期对比（整改跟踪） |
| GET | `/api/export/<case_id>?format=word` 或 `html` | 导出 Word / 打印版 HTML |
| GET | `/api/export/<case_id>/doc/<doc_key>?format=md` 或 `docx` | **W3**：单篇文档导出（结果区导航用）；未知/未生成 key → 404，不支持格式 → 400 |
| GET | `/api/export/<case_id>/excel?kind=defect` 或 `tracker` | **W7**：Excel 缺陷台账 / 整改跟踪表（xlsx） |
| POST | `/api/parse` | 上传文件解析并匹配输入材料字段 |
| POST | `/api/evidence/<case_id>` | 上传证据 |
| GET | `/api/evidence/<case_id>` | 列出证据 |
| GET | `/api/evidence/<evidence_id>/download` | 下载证据 |
| DELETE | `/api/evidence/<evidence_id>` | 删除证据 |
| POST | `/api/interview/outline` · `/api/interview/analyze` | 访谈提纲 / 访谈分析（需服务端 `LLM_ENABLED=1`，否则 403） |
| GET | `/api/status` | 运行状态（`langgraph` / `upload` / `llm` / `persistence` / `version`） |

> 所有 `/api/*` 在启用登录（设置了 `WEB_AUTH_PASSWORD`）后要求已认证：未登录返回 401，
> 写操作另需 `X-CSRF-Token`（页面自动带上），校验失败返回 403。`/healthz`、`/login`、
> `/static/*` 为公开路径。

---

## 5. 测试

```bash
python -m pytest tests -q              # 798 passed / 2 skipped / 678 subtests（46 个测试文件）
                                       # W1 前基线：422 passed / 1 skipped / 504 subtests（23 个测试文件）
python tests/eval/baseline.py diff     # 与基线比对，确认无回归
python scripts/e2e_check.py            # 端到端 7 场景不变式校验
python scripts/g0_check.py             # G0 自检（2.1.0 验收项，失败 exit 1）
```

分层：共 **46 个测试文件**（W1 新增 4 个 W20 守门文件：`test_w20_config` /
`test_w20_markdown` / `test_w20_llm_audit` / `test_w20_web_security`；
W2 新增 3 个 W21 守门文件：`test_w21_admin` 数据治理 / `test_w21_wizard` 向导与进度 /
`test_w21_logging` 日志轮转；W3 新增 3 个 W22 守门文件：`test_w22_schema_audit` 契约审计 /
`test_w22_doc_export` 单篇导出 / `test_w22_result_ui` 结果区与进度计数；
W4 新增 3 个 W23 守门文件：`test_w23_safety_wiring` 门4/门5 接线 /
`test_w23_guardrails_apply` 三模块接入 / `test_w23_llm_live` 越权检测回归；
W5 新增 3 个 W24 守门文件：`test_w24_hitl_decisions` 逐项决策 /
`test_w24_hitl_ui` HITL 界面 / `test_w24_question_split` 拆题与别名；
W6 新增 3 个 W25 守门文件：`test_w25_web_capabilities` 四个能力入口 /
`test_w25_hitl_lib_api` 库 API 不再自动批准 / `test_w25_metadata_signoff` 元数据与签署页；
W7 新增 3 个 W26 守门文件：`test_w26_ui_accessibility` 响应式与可访问性 /
`test_w26_deliver_profile` 交付包 core/full / `test_w26_excel_export` Excel 台账；
W8 新增 `test_w27_package` 便携包清单校验）——
`test_w0_debt`、`test_w1_regulations`、`test_w2_schemas/metrics/corpus`、
`test_w3_safety`、`test_w4_plugins`、`test_w5_regulations`、`test_w6_safety`、
`test_w7_robustness`、`test_w9_delivery`、`test_w10_dashboard`、`test_w12_semantics`、
`test_w14_semantics_corpus`、`test_w14_llm_prompt_guard`、`test_w15_recon`、
`test_w16_new_domains`、`test_w17_llm_degradation`、`test_w18_deployment_sanity`、
`test_w19_four_state`、`test_evidence_integrity`、`test_llm_enhanced`、
`test_specialist_workflow`。

---

## 6. 安全与配置

2.1.0 的默认姿态是"**最小暴露**"：只监听本机、外部模型关闭、数据留在本地。

### 6.1 三条硬约束（2.1.0 起强制，不可绕过）

> **安全层（2.4.0 起）**：产出报告在落盘前经门 4 Critic 复核（评分/争议/是否升人工）
> 与门 5 封印；报告自带「独立复核结论 / 红线检查 / 契约校验」章节；越界请求在入口
> 被拒绝（422，不写案例库）。

1. **默认只绑本机**：`HOST` 默认 `127.0.0.1`，同一网络的其它机器默认访问不到。
2. **对外监听必须设口令**：设 `HOST=0.0.0.0`（或任何非回环地址）而没设
   `WEB_AUTH_PASSWORD` 时，进程**拒绝启动**（退出码 2），不会"裸奔"对外。
3. **外部模型默认关闭**：`LLM_ENABLED` 默认 `0`，不配置就等于不用，企业材料不出本机；
   显式开启后，报告会披露"外部模型：已调用"，且每次调用写
   `logs/llm_calls.jsonl` 留痕（`LLM_AUDIT_LOG=0` 可关）。

### 6.2 配置项总览

| 变量 | 默认值 | 作用 |
|---|---|---|
| `HOST` | `127.0.0.1` | 监听地址。**非回环地址（如 `0.0.0.0`）必须同时设 `WEB_AUTH_PASSWORD`，否则拒绝启动**（退出码 2） |
| `PORT` | `8501` | 端口；Dockerfile / docker-compose / nginx.conf 须与此一致 |
| `WEB_AUTH_PASSWORD` | 空（不启用登录） | 设置后启用 `/login` 登录页；未登录访问 API 返回 401，页面写操作需 CSRF 头（自动携带），校验失败 403 |
| `WEB_SECRET_KEY` | 空（进程内随机） | 会话签名密钥。不设则每次重启旧会话失效；多实例/需要保持登录时固定它 |
| `LLM_ENABLED` | `0` | **外部模型总闸，默认关闭**。为 0 时页面勾选也不调用，`/api/interview/*` 返回 403 |
| `LLM_AUDIT_LOG` | `1` | LLM 调用留痕开关。开启时每次调用写 `logs/llm_calls.jsonl`（>10MB 轮转为 `.1`） |
| `PERSISTENCE_BACKEND` | `sqlite` | `sqlite`（默认，本地 `data/`）/ `supabase`（显式才上云）/ `auto`（旧探测行为） |
| `MAX_UPLOAD_MB` | `32` | 上传大小上限；`nginx.conf` 的 `client_max_body_size` 不得小于此值（当前两边都是 32），改一处必须同步另一处 |
| `DEEPSEEK_API_KEY` / `_BASE_URL` / `_MODEL` | 空 / 官方 / `deepseek-flash` | 仅在 `LLM_ENABLED=1` 时使用 |
| `SUPABASE_URL` / `SERVICE_ROLE_KEY` / `DB_URL` | 空 | 仅在 `PERSISTENCE_BACKEND=supabase` 时使用 |
| `HITL_CHECKPOINT_DB` / `HITL_RUN_META` | `data/hitl_checkpoints.sqlite` / `data/hitl_runs.json` | 人工确认检查点库 / 运行元数据 |
| `POLICY_RADAR_STALE_DAYS` / `LAST_REVIEWED` | `180` / `2026-10-14` | 政策雷达时效与核实日期 |
| `WSGI_SERVER` | `waitress` | 生产 WSGI 服务器：`waitress`（默认）/ `flask`/`dev`/`development`；其它值告警后回退 Flask（见 §2E） |
| `WAITRESS_THREADS` | `4` | waitress 线程数（仅 waitress 生效；非法值/0 按 4，负数按 1） |
| `LOG_LEVEL` | `INFO` | 日志级别（DEBUG/INFO/WARNING/ERROR/CRITICAL） |
| `LOG_FILE` / `LOG_DIR` | `logs/app.log` / `logs` | 文件日志位置（Web 入口落盘；脚本入口默认只 stdout），见 §7 |
| `LOG_ROTATE_MB` / `LOG_BACKUPS` / `LOG_TO_FILE` | `10` / `3` / `1` | 按大小轮转阈值 / 保留份数 / 是否落盘，见 §7 |

### 6.3 加载与数据出境

**加载优先级**：已存在的进程环境变量 > `.env` 文件（`bootstrap()` 不覆盖）。容器里
`environment:` / `env_file:` 因此天然优先于镜像内的 `.env`。

**数据出境**：默认 `LLM_ENABLED=0`，企业材料不出本机；只有显式开启并配好 key 后，
文档分析/访谈分析等环节才会把材料发往外部 API，调用有 `logs/llm_calls.jsonl` 留痕，
报告首页也会披露"外部模型：已调用 / 未调用（材料未出本机）"。

**对外部署最小要求**：`HOST=0.0.0.0` + 强 `WEB_AUTH_PASSWORD` + 反向代理终止 TLS +
防火墙限制来源；`.env` 不进 git、不进镜像层；对外只暴露反代端口，不直接暴露 8501。

---

## 7. 日志位置与轮转（2.2.0 起）

Web 服务入口（`src/specialist_web.main()`）会调用 `src/utils/logger.py` 的
`setup_logging_from_env()`：**同时**输出 stdout 与 UTF-8 轮转文件，目录自动创建，
重复调用不会重复挂 handler。脚本入口（`scripts/*.py`）**默认只输出 stdout、不落文件**
（避免每个 CLI 命令都往仓库 `logs/` 里写东西）。

| 变量 | 默认 | 作用 |
|---|---|---|
| `LOG_LEVEL` | `INFO` | DEBUG / INFO / WARNING / ERROR / CRITICAL |
| `LOG_DIR` | `logs` | 日志目录（相对路径按仓库根目录解析；容器内即 `/app`） |
| `LOG_FILE` | `logs/app.log` | 日志文件：绝对路径直接用；带目录的相对路径按仓库根解析；只给文件名时落在 `LOG_DIR` 下 |
| `LOG_ROTATE_MB` | `10` | 单文件轮转阈值（MB，可写小数）；`<=0` 表示不轮转 |
| `LOG_BACKUPS` | `3` | 保留的历史文件数（`app.log.1` ~ `app.log.3`） |
| `LOG_TO_FILE` | `1` | 是否落盘；`0` = 只输出 stdout |

- **位置**：容器内 `/app/logs/app.log`（compose 把宿主 `./logs` 挂到 `/app/logs`，容器重建不丢）；
  LLM 调用审计另写 `logs/llm_calls.jsonl`（见 §6.1 第 3 条，默认开启、独立 10MB 轮转）。
- **轮转**：按大小轮转，默认上限约 `LOG_ROTATE_MB × (LOG_BACKUPS + 1) ≈ 40MB`，
  长期运行不会把磁盘写满；Windows/容器下都由 Python 标准库完成，无需 logrotate。
- **失败语义**：日志目录不可建 / 无权限时**静默回退 stdout**，不阻断服务启动；
  日志组件自身异常不会让检查流程失败。
- **级别**：由 `LOG_LEVEL` 决定；改级别需重启进程（当前不做热加载）。
- **排障顺序**：`logs/app.log`（应用日志）→ `logs/llm_calls.jsonl`（外部模型调用留痕，
  含节点/模型/prompt 字符数/耗时/成败）→ `docker compose logs --tail=200 app`。

