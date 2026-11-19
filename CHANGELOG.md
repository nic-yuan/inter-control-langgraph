# 变更记录（CHANGELOG）

本文件记录可交付版本的变更。格式参考 Keep a Changelog，版本号遵循
`主版本.次版本.修订号`；"安全"条目单独列出，便于交付评审时逐条核对。

---

## [2.1.0] - 2026-11-19

W1「安全止血 + 工作台速赢」。核心判断：**能跑通不等于能交付**——本轮把"配了不生效、
默认对外裸奔、材料可能出域"这三类静默风险全部改成显式、可审计、默认安全。

### 安全（Security）

- **配置链路真实生效**：新增 `src/config.py` 集中配置层。此前文档让用户
  `cp .env.example .env`，但代码里没有任何地方读取 `.env`，配了等于没配。现在入口
  （Web 服务与全部脚本）调用 `bootstrap()` 自动加载，且**不覆盖已存在的环境变量**
  （容器/CI 注入优先）。支持 BOM、`export ` 前缀、引号包裹与行尾注释。
- **监听地址默认收窄**：`HOST` 默认由 `0.0.0.0` 改为 `127.0.0.1`。监听非回环地址
  （如 `0.0.0.0`）却未设置 `WEB_AUTH_PASSWORD` 时**拒绝启动**（退出码 2），不再
  "默认对整个内网开放且无鉴权"。
- **访问控制**：设置 `WEB_AUTH_PASSWORD` 后启用 `/login` 登录页；未登录访问 API
  返回 401；启用登录后所有写操作强制 `X-CSRF-Token`（页面自动携带），校验失败 403。
  新增 `WEB_SECRET_KEY` 用于会话签名（未设置时进程内随机）。
- **持久化显式化**：`PERSISTENCE_BACKEND` 默认 `sqlite`，只有显式 `supabase` 才上云；
  不再因机器上恰好存在 `SUPABASE_URL` / `SERVICE_ROLE_KEY` 就悄悄切换存储。
- **数据出境默认关闭**：`LLM_ENABLED` 默认 0——即使配了 key，页面勾选也不会调用；
  `/api/interview/*` 返回 403。开启后每次调用写 `logs/llm_calls.jsonl`
  （模型名 / prompt 字符数 / 耗时 / 成功失败，`LLM_AUDIT_LOG=0` 可关，>10MB 轮转），
  报告首页披露"外部模型：已调用 / 未调用（材料未出本机）"。
- **上传限额**：`MAX_UPLOAD_MB` 默认 32，与 `nginx.conf` 的 `client_max_body_size 32m`
  对齐（此前 nginx 50m 与应用限制不一致，会出现 413 错位）。

### 修复（Fixed）

- **报告 / RCM / 打印导出显示原始 Markdown**：新增 `src/utils/markdown.py` 安全渲染器
  （先 HTML 转义，再渲染标题/粗体/列表/代码/表格/链接），报告、RCM、打印版 HTML 现在
  是真 `<h>` / `<table>`，不再是 `**加粗**`、`| 表格 |` 原文。
- **HITL S5 面板为空**：S5（整改建议）中断点现在渲染 `measures`（编号/措施/责任/时限）
  表格；"继续确认"前可看到本次要确认的内容，不再盲批。
- **HITL 跑完导出失效**：HITL 完成路径补 `docs_html`，导出按钮复用同一渲染器。
- **HITL 放弃后服务端 pending 清不掉**：新增 `/api/check/hitl/cancel`，把运行真正
  标记为 `abandoned`；重启后不再出现在待办列表。

### 新增（Added）

- `GET /healthz`（公开）：`ok` / `version` / `persistence` / `llm_enabled` /
  `auth_enabled` / `langgraph` / `uptime_s`，可直接作为容器健康检查端点。
- `GET/POST /login`、`GET /logout`：单口令登录（仅在设置了 `WEB_AUTH_PASSWORD` 时启用）。
- `POST /api/check/hitl/cancel`：显式放弃待人工确认的运行。
- `GET /api/check/hitl/pending/<thread_id>`：读取待确认现场，供"继续确认"展示。
- `scripts/g0_check.py`：G0 自检脚本（10 项，纯标准库 + Flask test_client，不联网），
  逐项打印 PASS/FAIL，任一失败退出码 1。工作台路由 19 → **24 条**
  （原 19 + 新增 5 条安全/健康/续跑入口）。
- `CHANGELOG.md`（本文件）：2.1.0 起记录交付版本变更。

### 文档（Docs）

- `RUN.md`：修正过期测试数字（405 → **494 passed / 1 skipped / 504 subtests**，
  27 个测试文件；W1 前基线为 422 / 23 文件）；更新 §2 运行方式、§4 API 表（24 条路由）；
  新增 §6「安全与配置」（三条硬约束：默认只绑 127.0.0.1 / 对外必须设口令 / 外部模型默认关，
  以及 CSRF、持久化后端、上传限额等配置项）。
- `使用说明.md`：重写「配置（可选）」——`.env` 启动时自动加载、不配也能跑（确定性引擎）、
  要 LLM 需 `LLM_ENABLED=1` + key、要对外访问必须设 `WEB_AUTH_PASSWORD`；补充 FAQ。
- `DEPLOYMENT_GUIDE.md`：补 Docker/compose 的 `env_file` 与 `.env` 挂载两种注入方式、
  `/healthz` 健康检查、HOST 安全约束、数据/备份位置与恢复流程。
- `BACKLOG.md`：记录 W1 已完成项与剩余缺口（账号体系、UI 入口等）。

### 测试（Tests）

- 回归口径：**494 passed / 1 skipped / 504 subtests（27 个测试文件）**；
  W1 前基线为 422 passed / 23 个测试文件，新增 4 个 W20 守门文件：配置加载与默认值、
  Web 安全（登录/CSRF/HOST 拒绝启动）、Markdown 渲染、LLM 审计。
- 新增自检命令：`python scripts/g0_check.py`（发布前 G0 卡口）。

### 已知未做（本版本明确不做，避免误以为已覆盖）

- 4 个"无入口能力"本轮只补了 HITL 续跑/取消；访谈提纲/分析入口、证据管理入口、
  案例删除入口、两期对比入口仍缺 UI 入口（排期 W2–W6）。
- 仍无多用户账号体系与案例隔离：2.1.0 只是把"完全无鉴权"补到"单口令登录"。
- PDF / Excel 导出、CI、并发压测、案例库容量治理仍在 `BACKLOG.md` 中。
