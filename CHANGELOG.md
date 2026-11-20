# 变更记录（CHANGELOG）

本文件记录可交付版本的变更。格式参考 Keep a Changelog，版本号遵循
`主版本.次版本.修订号`；"安全"条目单独列出，便于交付评审时逐条核对。

---

## [2.9.0] - 2026-11-20（交付版）

W9「交付闭环」：许可与合规文本、CI、真实案例试跑、最终验收。核心判断：
**能不能交付，不看功能清单，看第三方能不能照着验收单跑通**。

### 新增（Added）

- **专有许可**：LICENSE 重写为专有授权条款（单机/单组织授权、禁止再分发/反向工程/转售/
  模型训练、无担保、责任上限=实付授权费、AI 辅助工具不构成审计意见）。
- **第三方声明**：`THIRD_PARTY_NOTICES.md`（12 项直接依赖 + 55 项传递依赖 + 5 项开发依赖，
  逐项版本/许可证/上游链接；8 项"待法务确认"如实标注）。
- **支持与数据保密说明**：`支持与数据保密说明.md`（支持边界、数据位置、外部模型数据出境、
  备份/销毁、已知限制）。
- **CI**：`.github/workflows/ci.yml`（Python 3.11+3.13 矩阵；compileall → pytest → e2e → g0；
  不跑 Docker/不联网/不调用外部模型）。
- **真实案例试跑**：`真实案例试跑记录.md`（1.11s 完成、无法评定如实披露、Word/Excel/Markdown
  真实下载、HITL 3 决策点留痕）。
- **报名/提交材料**：`报名材料.md`（目标客群/落地场景/300 字简介/技术方案/痛点/成效/商业模式）、
  `部署说明.md`（一页版）、`演示/`（工作流演示 PPTX + GIF + 4 张真实界面截图 + 操作录屏分镜脚本）；
  便携包/提交包已纳入上述材料（提交包 184 文件）。

### 变更（Changed）

- 版本号 `APP_VERSION` 升至 **2.9.0**（交付版）。
- HITL S4 等级下拉修复：预选"引擎原等级"，避免点通过被动改级。
- 便携包可选文档加入《验收单》《真实案例试跑记录》。

### 未实测 / 已知

- Docker/waitress 仍未实测；便携包不含 Python 运行时（客户自备 3.11+）。
- 制度库中 COSO/IIA 整理稿的公开分发授权、部分二进制依赖许可待法务确认。
- 无账号体系（单口令）；`[待填写]` 支持联系方式需按合同补齐。

### 测试（Tests）

- **全量回归**：**798 passed / 2 skipped / 678 subtests / 0 failed（46 个测试文件）**；
  e2e 7/7；`g0_check` 10/10；便携包 `--check` 通过（约 175 文件 / 1.9MB 未压缩）。

---

## [2.8.0] - 2026-11-20

W8「可安装、可查阅」：便携安装包与交付文档四件套。

### 新增（Added）

- **便携安装包**：`scripts/package_portable.py` 白名单打包（src/schemas/scripts + 文档 + 启动脚本），
  逐文件 sha256 manifest + `安装说明.txt`；严格排除 `.env`/data/logs/output/archives/.git/tests，
  误收集 `.env` 直接抛错且不留半成品；`--check` 只校验不落盘。
- **交付文档四件套**：`用户手册.md`（554 行，含 30 分钟演练）、`管理员手册.md`（559 行，
  27 项配置 + admin 六子命令 + 备份恢复）、`FAQ.md`（29 条）、`验收单.md`（66 项自检 + 10 条已知限制 + 签字页）。

### 测试（Tests）

- 新增 `tests/test_w27_package.py`（15 项）；全量 **798 passed / 2 skipped / 678 subtests（46 文件）**。

---

## [2.7.0] - 2026-11-20

W7「能交付：交付包瘦身 + 响应式 + Excel」。核心判断：**客户拿到的东西要能直接交出去**——
交付包仍一次给 16–17 件（含工具自评质量分），界面在 1024/768 宽会溢出，缺陷台账/整改
跟踪表只能用 Word 看。本轮按 R3 收敛交付包、补三档响应式与可访问性、新增 Excel 台账。

### 新增（Added）

- **交付包档位（R3）**：`deliver.py package` 默认 `--profile core`——**9 件核心 + README + result.json
  = 11 个文件**；质量评分不再随包交付（仅控制台/返回值），政策雷达并入 07 报告附录；
  `--profile full` 保持 17 件（含质量分/看板/制度/证据清单）。`--with-dashboard` 可按需加看板。
- **Excel 台账**：新增 `src/exporters/excel_ledger.py`（缺陷台账 11 列、整改跟踪 6 列；深色表头/
  冻结首行/列宽自适应/空数据合法）；Web 结果区新增「缺陷台账 Excel」「整改跟踪 Excel」按钮，
  对应 `GET /api/export/<case_id>/excel?kind=defect|tracker`。
- **响应式三断点**：≥1440 三栏 / 1024–1439 两栏 / <1024 单栏 + 导航横排 / <768 移动端；
  打印样式只保留正文。
- **可访问性**：跳转正文链接、`:focus-visible` 焦点样式、结果导航 `aria-label`、
  提示区 `role="status" aria-live`、问卷 133 个 select 全部补 `id` 与 `label for`。

### 变更（Changed）

- 版本号 `APP_VERSION` 升至 **2.7.0**；工作台路由 27 → **28**。
- `build_package(case, out)` 两参旧调用仍等价 full（回归兼容）；CLI 默认 core。

### 未实测 / 已知

- 便携包不打包 Python 运行时（客户自备 Python 3.11+）；Docker/waitress 仍未实测。
- 政策雷达附录与报告内既有小节内容有重叠（当前静态库较短，可忽略）。

### 测试（Tests）

- 新增 3 个守门文件：`test_w26_deliver_profile`（23）、`test_w26_excel_export`（3）、
  `test_w26_ui_accessibility`（4）。
- **全量回归**：**783 passed / 2 skipped / 678 subtests / 0 failed（45 个测试文件）**；
  e2e 7/7；`g0_check` 10/10。

---

## [2.6.0] - 2026-11-20

W6「能力补齐与交付可信」。核心判断：**后端做好的能力必须能点到**——2.5.0 仍有 4 个后端
能力在工作台上没有入口（两期对比/访谈分析/案例重开/证据关联），且库 API 的 HITL 会
"自问自答自动批准"，报告也没有生成元数据与签署页。本轮补齐入口、修掉假门、让交付件可签署。

### 新增（Added）

- **四个能力入口**：① 两期对比弹窗（选两个案例 → 对比表）；② 历史案例可在**工作台内重开**
  （文档/证据/导出/对比继续可用）；③ 访谈 LLM 分析按钮（未启用外部模型时明确 403 提示）；
  ④ 证据上传的"关联缺陷"改为**下拉选择**（来自本次检查的 D-xx 清单）。
- **草稿自动保存/恢复**：110+ 题与 13 项材料自动存 localStorage（800ms 防抖），刷新/关闭后
  自动恢复并提示保存时间；离开页面提醒；可「清空草稿」。
- **报告生成元数据 + 签署页**：报告末尾新增「## 生成元数据」（引擎版本/生成时间/是否调用
  外部模型/数据出境披露）与「## 签署页」（编制人/复核人/批准人留空 + "本页由人工签署后生效"）。
- **HITL 操作人留痕**：HITL 面板可填操作人；决策记录新增 `operator` / `auto_approved`。

### 变更（Changed）

- **破坏性变更**：`run_specialist_graph(hitl=True)` 不再自动确认，将抛 `ValueError`
  （提示改用 `start_specialist_run/resume_specialist_run`；仅测试/演示可显式
  `auto_approve=True`，决策标 `operator="auto"`）。
- 版本号 `APP_VERSION` 升至 **2.6.0**。

### 测试（Tests）

- 新增 3 个守门文件：`test_w25_web_capabilities`（5）、`test_w25_hitl_lib_api`（9）、
  `test_w25_metadata_signoff`（9）；两个旧测试按破坏性变更加 `auto_approve=True`。
- **全量回归**：**753 passed / 2 skipped / 678 subtests / 0 failed（42 个测试文件）**；
  e2e 7/7；`g0_check` 10/10。

---

## [2.5.0] - 2026-11-20

W5「能交互：逐项决策 + 原子题」。核心判断：**HITL 不能只是"点一下继续"**——2.4.0 的
三处断点虽然会暂停，但 resume 传回的决策被丢弃，人工只能"整体通过"；同时 110 道题里
约 78% 是复合题，一题问 2–3 个控制点，四态作答也无法表达部分成立。本轮让决策真正生效，
并把资金/销售/核心控制三个高风险域拆成一题一控制点。

### 新增（Added）

- **HITL 逐项决策**：三处 `interrupt` 接收结构化决策
  `{"action":"items","items":[{"index"/"id","action":"approve|reject","severity"}]}`——
  S2/S3 驳回控制发现（findings_count/RCM/穿行/抽样同步重建）、S4 驳回缺陷并可改等级
  （用同一 `summarize_defects` 重算 summary，不改证据/依据字段）、S5 驳回整改措施；
  兼容 `"approved"/"rejected"` 与旧 dict；非法 items 不抛错（记 `parse_error`）。
  决策历史进入 `guardrails.hitl_decisions`（stage/items/comment/decided_at/removed/changed）。
- **HITL 面板逐项控件**：每行可选「通过/驳回」，缺陷行可改等级；失败状态提供「重试」按钮。
- **拆复合题（资金/销售/核心控制）**：17 道复合题拆为 **40 道原子子题**
  （key `{原key}_{子项}`），旧 key 保留并 `KEY_ALIASES` 映射到首个子题；
  题库 110 → **133**，规则 116 → **156**（默认生效 150）。守门：
  `tests/test_w24_question_split.py`（18 项 / 134 subtests）、`test_w24_hitl_decisions.py`（12 项）、
  `test_w24_hitl_ui.py`（4 项）。

### 变更（Changed）

- 版本号 `APP_VERSION` 升至 **2.5.0**。
- 问卷覆盖率分母包含保留的旧复合 key（老 case 兼容的代价）：新问卷单域全答覆盖率上限
  约 71%–86%，全局约 89%；旧答案仅映射到首个子题，其余子题按未回答披露。

### 未实测 / 已知

- 改等级只改 `severity`，不改依据文本：可能短暂出现"等级与依据文字不一致"，
  UI 已要求填写修改意见；若要联动改写依据需另行定义（会违反"不改证据/依据"约束）。
- 驳回后缺陷编号不重排（保留可追溯，但表格会有编号空洞）。
- S2/S3 整体驳回后 findings=0，但有效性评级仍按既有引擎口径（输入充分时可能为"有效"）；
  决策未回灌 `input_sufficiency`，待 W6 处理。
- 决策暂无操作人身份（单口令登录，无账号体系）。

### 测试（Tests）

- **全量回归**：**730 passed / 2 skipped / 678 subtests / 0 failed（39 个测试文件）**；
  e2e 7/7；`g0_check` 10/10。

---

## [2.4.0] - 2026-11-20

W4「安全层落进主链路」。核心判断：**安全层写好了不等于在跑**——2.3.0 之前门 4 Critic /
门 5 封印只在 e2e 脚本里执行，14 份契约只有审计、guardrails 三模块零调用。
本轮把五道门真正接到图与引擎两条出口，并让每份报告自带复核结论与红线披露。

### 新增（Added）

- **门 4/门 5 接线**：图路径 `_assemble` 与确定性引擎 `run_specialist_check` 出口执行
  `gate_output`（Critic 复核 → 封印），封印后**重渲染报告**，因此报告新增
  「独立复核结论 / 红线检查 / 契约校验 / 信息不足契约」章节；页面摘要显示复核状态与分数、
  是否升人工、是否封印、红线与契约结果。
- **guardrails 三模块接入**：新增 `src/guardrails/apply.py`——
  ① 入口拒绝（refusal）：越界/越权请求返回 422 且不落案例库；
  ② 契约披露（contracts）：低覆盖时生成 `insufficient` 契约并自校验，
  可结论时按最小信息集报告缺失项；
  ③ 红线披露（policy）：R1/R2/R3 三条红线结论进入 `guardrails.redline_checks` 与报告。
- **G1 真实 LLM 验收**：`scripts/llm_live_check.py` 修复两类误报（否定后顾缺失、
  疑问式表格行），并加固 prompt——S3 禁止在 `resource_needed` 输出金额/预算数字，
  S5 禁止清单出现"重大/重要/一般缺陷"等定级字样。加固后真实 DeepSeek **连续 3 次 6/6 PASS**。
  新增 `tests/test_w23_llm_live.py`（19 项，纯本地；真实调用 `RUN_LLM_LIVE=1` 才跑）。

### 变更（Changed）

- 版本号 `APP_VERSION` 升至 **2.4.0**。
- 引擎路径安全层执行顺序修正：先补 `specialist_result` 信封，再进门槛，
  避免"缺 output_type"被误判为 Schema 失败。

### 未实测 / 已知

- `risk_dashboard` 契约仍无完整生产者，审计记 `skip`（不伪造通过）。
- 信封白名单风险不变：新增结果顶层字段必须同步 `specialist_result.schema.json`。

### 测试（Tests）

- **全量回归**：**696 passed / 2 skipped / 504 subtests / 0 failed（36 个测试文件）**；
  e2e 7/7；`g0_check` 10/10；真实 LLM 6/6（连续 3 次）。

---

## [2.3.0] - 2026-11-20

W3「契约与结果区」。核心判断：**能出文档不等于能复核**——2.2.0 之前 14 份 Schema 只有
2 份在运行时校验；产出物在页面上是 14 个平铺标签，不能按文档定位、复制或单篇导出。
本轮把契约接到图与引擎两条出口，结果区改为分组导航 + 目录 + 单篇导出。

### 新增（Added）

- **Schema 全量校验接线**：新增 `src/guardrails/schema_audit.py`；图路径 `_assemble` 与
  引擎 `run_specialist_check` 出口都附着 `guardrails.schema_audit`（`specialist_result`
  信封 + 每条缺陷按 `defect_item` 真校验；无生产者或对象不同的契约逐份 `skip` + `reason`，
  skip 不计通过）。
- **信封修正**：图路径 `status` 不再恒为 `"ok"`，按 `input_sufficiency.can_conclude`
  判 `ok` / `insufficient`；确定性引擎路径首次产出合法 `specialist_result` 信封。
- **结果区重构**：14 篇产出物改为左侧分组导航（方案与底稿 / 结论与整改 / 声明与跟踪 /
  量化与质量）+ 标题目录锚点 + 文档工具条（复制 / 下载 `.md` / 下载 Word / 打印本篇 /
  A− A+）；正文默认 13px、可 0.8–1.6 倍缩放，阅读宽度自适应。
- **单篇导出**：`GET /api/export/<case_id>/doc/<doc_key>?format=md|docx`（复用同一
  Markdown/Word 渲染器；中文文件名用 RFC 5987 编码，避免 WSGI header 乱码）；
  新增 `src/exporters/doc_export.py`（14 篇标题/顺序、单篇 md/docx、文件名净化）。
  `word_exporter` 增加 `include_cover` / `titles` 两个 keyword-only 参数（默认行为不变）。
- **进度可观测**：`/api/check/progress` 返回 `events_count` 与 `nodes_done`（验收 R8）。
- 页面摘要显示「契约校验 X/Y · 跳过 Z」。

### 变更（Changed）

- 版本号 `APP_VERSION` 升至 **2.3.0**（页面、`/healthz`、`/api/status` 同步）。
- 结果区不再使用平铺的 `.tab` 标签；旧 `#tabs` 容器保留但隐藏（兼容旧脚本）。

### 未实测 / 已知

- `risk_dashboard` 契约目前没有完整生产者，审计中记 `skip`（不伪造通过），待 W4+ 补生产者。
- 信封是严格白名单：以后新增结果顶层字段必须同步 `specialist_result.schema.json`，
  否则会被静默丢弃（已在 BACKLOG 登记）。

### 测试（Tests）

- 新增 3 个守门文件：`test_w22_schema_audit`（34 项）、`test_w22_doc_export`（25 项）、
  `test_w22_result_ui`（6 项）。
- **全量回归**：**631 passed / 1 skipped / 504 subtests / 0 failed（33 个测试文件）**；
  e2e 7/7；`g0_check` 10/10。

---

## [2.2.0] - 2026-11-19

W2「可部署 + 可运维」。核心判断：**能跑通不等于能上线**——2.1.0 把安全默认值收紧了，
但生产形态仍在用 Flask 内置服务器、日志只进 stdout（容器重建即丢）、容器没有健康检查。
本轮补齐部署形态与可观测性；同版本另含数据治理（备份/恢复/清理/孤儿证据/VACUUM，
`scripts/admin.py`）。

### 新增（Added）

- **生产 WSGI：waitress**。`WSGI_SERVER` 默认 `waitress`（大小写不敏感）；显式
  `flask`/`dev`/`development` 才用 Flask 内置服务器；其它非法值打印
  `[警告] 未知 WSGI_SERVER=xxx，回退 Flask 开发服务器` 后回退。
  `WAITRESS_THREADS` 默认 4（非法值/0 按 4 处理，负数按 1）。未安装 waitress 时打印
  `[提示] 未安装 waitress（pip install waitress），回退 Flask 开发服务器。` 并继续启动。
- **应用工厂 / WSGI 入口**：`src.specialist_web:create_app`，可交给 gunicorn 等外部服务器。
- **文件日志与轮转**：`src/utils/logger.py` 新增 `setup_logging_from_env()`——stdout +
  `RotatingFileHandler`（UTF-8、按大小轮转）；`LOG_LEVEL`（INFO）/ `LOG_DIR`（logs）/
  `LOG_FILE`（logs/app.log）/ `LOG_ROTATE_MB`（10）/ `LOG_BACKUPS`（3）/
  `LOG_TO_FILE`（1）可配；`logs/` 自动创建；幂等；写盘失败**静默回退 stdout**。
  Web 入口落盘，脚本入口保持只写 stdout。守门：`tests/test_w21_logging.py`。
- **容器健康检查**：`Dockerfile` 增加 `HEALTHCHECK`（`python -c` 探 `127.0.0.1:${PORT}/healthz`，
  不引入 curl）；`docker-compose.yml` 的 `app` 服务增加等价 `healthcheck`
  （interval 30s / timeout 5s / retries 3 / start_period 20s）。
- **日志配置项**写入 `.env.example`（`LOG_*` 与 `WSGI_SERVER` / `WAITRESS_THREADS`，带注释与默认值）。
- **数据治理 CLI**：新增 `scripts/admin.py`（`stats` / `backup` / `restore` / `cleanup` /
  `vacuum` / `orphans`，支持 `--json` / `--dry-run` / `--yes`）与
  `src/persistence/retention.py`（只读统计、备份 manifest 含逐文件 sha256、恢复先校验后落盘、
  孤儿证据回收、按时间清理案例、VACUUM）。修复 `delete_case` / `delete_evidence`
  只删数据库记录、不删物理文件的问题。
- **破坏性操作护栏**：`cleanup_old_cases` / `purge_orphan_evidence` / `vacuum_db` / `restore`
  新增 `confirm=False`，未显式确认抛 `ValueError`；CLI 必须 `--yes` 才执行，否则只演练。
- **填写向导与真实进度**：左栏改为 4 步向导（基础信息 → 检查域/问卷 → 材料与访谈 → 运行），
  粘性「上一步 / 下一步 / 开始检查」；问卷域实时覆盖率、按域进度与「全选/清空/推荐域」；
  运行前检查清单。新增异步检查任务接口 `POST /api/check/start` +
  `GET /api/check/progress/<task_id>`，中栏 S0–S8 显示**真实节点进度**（不再是一次性点亮的装饰）。

### 已知事故与改进（2026-11-19）

- 事故：W2-A 首轮测试未隔离真实数据目录，`cleanup_old_cases` / `purge_orphan_evidence`
  误清理了本地 `data/specialist.db` 中约 443 条**历次测试/演示**案例（证据表为 0 行，
  无登记证据丢失；`data/` 从未纳入 git，无法回滚）。已确认无真实业务数据可考。
- 改进：① 测试全部改为 tmp 路径 + `confirm=True`，并 monkeypatch `retention` 的
  默认路径常量；② 四个破坏性函数加 `confirm` 护栏，CLI 必须 `--yes`；
  ③ 建议（未做，见 BACKLOG）：给仍直接写真实 `Store()` 的旧测试补 tmp store 隔离。

### 变更（Changed）

- `requirements.txt` 锁定 `waitress==3.0.2`（生产 WSGI；Flask 内置服务器仅开发用）。
- `Dockerfile`：`ENV WSGI_SERVER=waitress`、`ENV WAITRESS_THREADS=4`，保留
  `CMD ["python","-B","-m","src.specialist_web"]`。
- `docker-compose.yml`：`app.environment` 增加 `WSGI_SERVER`/`WAITRESS_THREADS`/`LOG_LEVEL`/
  `LOG_DIR`/`LOG_FILE`；端口仍 `8501:8501`，`.env` 仍只读挂载。
- `.dockerignore`：排除 `logs/`、`output/`（运行期产物，由 volume 提供，不进构建上下文）。
- 版本号 `APP_VERSION` 升至 **2.2.0**（页面标题与 `/healthz` 同步显示）。

### 文档（Docs）

- `RUN.md`：§2 新增「E. 生产运行（waitress）」；§6.2 配置表补 `WSGI_SERVER` / `WAITRESS_THREADS`
  与 `LOG_*`；新增 §7「日志位置与轮转」。
- `DEPLOYMENT_GUIDE.md`：新增 §三「WSGI 服务器与文件日志」；§六 健康检查改为"已内置"并给出
  等价片段；§七 数据/备份表补 `logs/app.log`；§八 补 waitress/日志/并发注意事项。
- `BACKLOG.md`：新增 W2 段，并单列「本机无 Docker，镜像构建未实测」等未实测项。

### 未实测（Known untested，交付时必须如实说明）

- **本机无 Docker**：`docker build` / `docker compose up` / nginx 反代 / `HEALTHCHECK`
  生效均**未在本机执行**，只做配置自洽核对；需在有 Docker 的机器按
  `DEPLOYMENT_GUIDE.md` §四/§六 复验。
- **本机未安装 waitress**：waitress 实际承载请求**未实测**（仅验证了配置读取与
  Flask 回退提示路径）。
- **未做并发压测**：`WAITRESS_THREADS=4` 为起步值，SQLite 单写者下的并发行为未验证。

### 测试（Tests）

- 新增 `tests/test_w21_logging.py`（13 项：落盘、轮转参数与实际轮转、幂等、
  `LOG_TO_FILE=0`、`LOG_LEVEL`、写盘失败静默回退、老接口语义不变）。
- **全量回归**：**566 passed / 1 skipped / 504 subtests / 0 failed（30 个测试文件）**。
  W2 新增 3 个守门文件：`test_w21_admin`（50 项，数据治理与破坏性操作护栏）、
  `test_w21_wizard`（9 项，四步向导 + S0–S8 真实进度）、`test_w21_logging`（13 项，日志落盘/轮转/幂等）。
  e2e 7/7、`g0_check` 10/10 通过。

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
