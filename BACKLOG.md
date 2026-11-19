# 内控专项检查 Agent · 剩余技术债（BACKLOG）

> 只记**还没做**的。已完成的在 `ACCEPTANCE.md`、`CHANGELOG.md` 与 git 历史里。
> 最后更新：2026-11-20（W9 / 2.9.0 交付版）

---

## W9（2.9.0，2026-11-20）已完成 —— 交付版

- **许可/合规**：LICENSE（专有授权条款）、THIRD_PARTY_NOTICES（12+55+5 依赖逐项）、
  支持与数据保密说明（边界/数据出境/备份/限制）。
- **CI**：.github/workflows/ci.yml（Python 3.11+3.13；compileall/pytest/e2e/g0；不联网）。
- **真实案例试跑**：真实案例试跑记录.md（1.11s、无法评定、Word/Excel/MD 真下载、HITL 3 决策点）。
- **最终验收**：验收脚本 + 全量 798/2/678（46 文件）+ e2e 7/7 + g0 10/10 + 便携包 check。

### W9 已知限制（交付时须随合同确认）

- Docker/waitress 未实测；便携包不含 Python 运行时。
- 制度库 COSO/IIA 整理稿公开分发权、部分二进制依赖许可待法务确认。
- 无账号体系（单口令）；支持联系方式/适用法律/泄露通知时限为 `[待填写]`。

---

## W8（2.8.0，2026-11-20）已完成 —— 供回溯，勿重复做

- **便携安装包（W8-B）**：`scripts/package_portable.py`（白名单 + sha256 manifest + 安装说明；
  严格排除 .env/data/logs/output/archives/.git/tests；误收 .env 抛错）；`--check` 只校验。
  守门：`test_w27_package`（15）。
- **交付文档四件套（W8-A）**：用户手册（554 行）、管理员手册（559 行）、FAQ（29 条）、
  验收单（66 项自检 + 10 条限制 + 签字页）。

---

## W7（2.7.0，2026-11-20）已完成 —— 供回溯，勿重复做

- **交付包瘦身 R3**：CLI 默认 core（9 件核心 + README + result.json = 11 文件），
  `--profile full` 保持 17 件；质量分移出交付包、政策雷达并入报告附录。
  守门：`test_w26_deliver_profile`（23）。
- **Excel 台账**：`src/exporters/excel_ledger.py`（缺陷 11 列 / 整改 6 列）+ Web 导出按钮与
  `GET /api/export/<case_id>/excel`。守门：`test_w26_excel_export`（3）。
- **响应式 + 可访问性**：三断点（1439/1024/767）、跳转链接、focus-visible、
  aria 标签、问卷 133 select 全 id/for、打印只留正文。守门：`test_w26_ui_accessibility`（4）。

### W7 已知缺口

- `build_package` API 默认 full 与 CLI 默认 core 不一致（兼容旧调用所致），文档已说明。
- `deliver.py` 在 import 时 bootstrap 会加载 .env，测试需延迟导入（已在测试侧规避，根治待评审）。
- 08/11/14 仅 full 输出；便携包不打包 Python 运行时；Docker/waitress 未实测。

---

## W6（2.6.0，2026-11-20）已完成 —— 供回溯，勿重复做

- **四个能力入口**：两期对比弹窗、案例工作台内重开、访谈 LLM 分析按钮、证据关联缺陷下拉。
  守门：`test_w25_web_capabilities`（5）。
- **草稿自动保存/恢复**：localStorage 800ms 防抖 + 恢复提示 + 离开提醒 + 清空草稿。
- **HITL 库 API 假门修复**：`run_specialist_graph(hitl=True)` 不再自动批准（显式
  `auto_approve=True` 才允许，决策标 `operator="auto"`）；决策记录加 operator/auto_approved。
  守门：`test_w25_hitl_lib_api`（9）。
- **报告元数据 + 签署页**：引擎版本/生成时间/外部模型/数据出境披露 + 编制/复核/批准签署栏。
  守门：`test_w25_metadata_signoff`（9）。

### W6 已知缺口

- 无账号体系：操作人只能自由填写（缺省"本机操作员"），无鉴权身份绑定。
- `auto_approve=True` 的交付件正文不显示"自动确认"（仅决策记录可查），对外交付前需人工核查。

---

## W5（2.5.0，2026-11-20）已完成 —— 供回溯，勿重复做

- **HITL 逐项决策（W5-A）**：三处断点接收 `{"action":"items","items":[...]}`；
  S2/S3 驳回发现、S4 驳回缺陷/改等级（重算 summary、不改依据）、S5 驳回措施；
  决策历史进 `guardrails.hitl_decisions`；非法决策不抛错。守门：`test_w24_hitl_decisions`（12）。
- **HITL 面板逐项控件（W5-B）**：通过/驳回 + 缺陷等级可改 + 失败重试。
  守门：`test_w24_hitl_ui`（4）。
- **拆复合题（W5-B）**：资金/销售/核心控制 17 道复合题 → 40 道原子子题；旧 key 保留 +
  `KEY_ALIASES`；题库 133、规则 156（默认 150）。守门：`test_w24_question_split`（18/134）。

### W5 已知缺口

- 覆盖率分母含旧 key（新问卷单域全答上限 71%–86%）；旧答案只映射首个子题。
- 改等级不改依据文本；编号不重排；S2/S3 驳回后有效性口径未回灌充分性。
- 决策无操作人身份（待账号体系）。

---

## W4（2.4.0，2026-11-20）已完成 —— 供回溯，勿重复做

- **门 4/门 5 接线（W4-A）**：`gate_output`（Critic 复核 → 封印）进图 `_assemble` 与
  引擎 `run_specialist_check` 出口；封印后重渲染报告，报告含「独立复核结论 / 红线检查 /
  契约校验 / 信息不足契约」；页面摘要显示复核状态/评分/是否升人工/是否封印。
- **guardrails 三模块接入（W4-A）**：`src/guardrails/apply.py` —— 入口拒绝（refusal，
  越界 422 不落库）、契约披露（contracts，低覆盖 insufficient 自校验）、红线披露（policy）。
- **G1 真实 LLM（W4-B）**：`llm_live_check` 修复否定后顾与疑问式误报；prompt 加固
  （S3 禁金额/预算数字、S5 禁清单等级字样）；真实 DeepSeek 连续 3 次 6/6 PASS。
  守门：`tests/test_w23_safety_wiring.py`（13 项）、`test_w23_guardrails_apply.py`（33 项）、
  `test_w23_llm_live.py`（19 项）。

### W4 已知缺口

- `risk_dashboard` 契约无完整生产者，审计记 skip。
- 信封白名单风险：新增结果顶层字段必须同步 `specialist_result.schema.json`。
- lib 入口 `run_specialist_graph(hitl=True)` 仍是自动批准（计划 W6 修复）。

---

## W3（2.3.0，2026-11-20）已完成 —— 供回溯，勿重复做

- **Schema 全量校验接线（W3-A）**：新增 `src/guardrails/schema_audit.py`；图路径
  `_assemble` 与引擎 `run_specialist_check` 出口都附着 `guardrails.schema_audit`
  （`specialist_result` 信封 + 逐条 `defect_item` 真校验；无生产者/对象不同的契约逐份
  `skip` + `reason`，skip 不计通过）；图路径 `status` 不再恒 `"ok"`，按
  `input_sufficiency.can_conclude` 判 `ok/insufficient`；引擎路径首次有合法信封。
  守门：`tests/test_w22_schema_audit.py`（34 项）。
- **结果区重构（W3-B）**：14 篇产出物改为左侧分组导航 + 标题目录锚点 + 文档工具条
  （复制 / 下载 `.md` / 下载 Word / 打印本篇 / A−A+）；正文 13px 可缩放。
  单篇导出 `GET /api/export/<case_id>/doc/<doc_key>?format=md|docx`，与整份报告共用
  Markdown/Word 渲染器（中文文件名 RFC 5987 编码）。守门：
  `tests/test_w22_doc_export.py`（25 项）、`tests/test_w22_result_ui.py`（6 项）。
- **进度可观测（R8）**：`/api/check/progress` 返回 `events_count` / `nodes_done`。

### W3 已知缺口

- `risk_dashboard` 契约无完整生产者，审计中记 `skip`（不伪造通过），待 W4+ 补生产者。
- **信封白名单风险**：`specialist_result` 是 `additionalProperties:false`，新增结果顶层字段
  必须同步 `schemas/specialist_result.schema.json`，否则会被审计器静默丢弃。

---

## W2（2.2.0，2026-11-19）已完成 —— 供回溯，勿重复做

- **部署形态（W2-B）**：生产默认 `WSGI_SERVER=waitress`（`WAITRESS_THREADS=4`），
  Flask 内置服务器仅在显式 `WSGI_SERVER=flask/dev/development` 时使用；非法值告警后回退；
  未安装 waitress 时打印提示并回退 Flask（不退出）。`requirements.txt` 锁定
  `waitress==3.0.2`；提供应用工厂 `src.specialist_web:create_app`（可交 gunicorn）；
  `Dockerfile` 增加 `ENV WSGI_SERVER=waitress` + `ENV WAITRESS_THREADS=4` + `HEALTHCHECK`
  （python 探 `/healthz`，不依赖 curl）；`docker-compose.yml` 增加 `healthcheck` 与
  `LOG_LEVEL` / `LOG_DIR` / `LOG_FILE` 环境变量。
- **文件日志与轮转（W2-B）**：`src/utils/logger.py` 新增 `setup_logging_from_env()`——
  stdout + `RotatingFileHandler`（UTF-8、按大小轮转），`LOG_LEVEL` / `LOG_FILE` / `LOG_DIR` /
  `LOG_ROTATE_MB`(10) / `LOG_BACKUPS`(3) / `LOG_TO_FILE`(1) 可配；`logs/` 自动创建；
  幂等；写盘失败静默回退 stdout；脚本入口保持只写 stdout。守门：`tests/test_w21_logging.py`。
- **数据治理（W2-A）**：`scripts/admin.py`（`stats/backup/restore/cleanup/vacuum/orphans`，
  支持 `--json/--dry-run/--yes`）+ `src/persistence/retention.py`（只读统计、manifest 逐文件
  sha256、恢复先校验后落盘、孤儿证据回收、按时间清理、VACUUM）；`delete_case`/`delete_evidence`
  现在同时删除物理证据文件；四个破坏性函数加 `confirm` 护栏（CLI 必须 `--yes`）。
  守门：`tests/test_w21_admin.py`（50 项）。
- **填写向导与真实进度（W2-C）**：左栏 4 步向导 + 粘性导航 + 运行前检查清单；异步任务
  `POST /api/check/start` + `GET /api/check/progress/<id>`，中栏按 LangGraph 节点显示
  S0–S8 真实进度。守门：`tests/test_w21_wizard.py`（9 项）。

### W2 明确「未实测」项（下次有环境必须复验）

- **本机无 Docker，镜像构建未实测**：`docker build` / `docker compose up` 均未在本机执行，
  Dockerfile 的 `HEALTHCHECK`、compose 的 `healthcheck` 与 nginx 反代只在配置层自洽，
  需在有 Docker 的机器上按 `DEPLOYMENT_GUIDE.md` §四/§六 复验（`docker compose ps` → healthy，
  `curl /healthz` → 200，`logs/app.log` 生成）。
- **本机未安装 waitress，waitress 承载请求未实测**：仅验证了配置读取与 Flask 回退路径；
  `pip install waitress` 后需实测 `WSGI_SERVER=waitress` 下并发/超时表现。
- **未做并发压测**：waitress 线程数 `WAITRESS_THREADS=4` 为起步值，SQLite 单写者下的
  多线程并发行为未压测。

---

## W1（2.1.0，2026-11-19）已完成 —— 供回溯，勿重复做

- **配置链路真实生效**：新增 `src/config.py` 集中配置层，入口 `bootstrap()` 自动加载
  `.env` 且不覆盖已有环境变量；`cp .env.example .env` 从"静默无效"变为真的生效。
  守门：`tests/test_w20_config.py`。
- **安全止血**：`HOST` 默认 `127.0.0.1`；非回环地址未设 `WEB_AUTH_PASSWORD` 时拒绝启动；
  设置口令后启用 `/login`，未登录 API 401，写操作强制 CSRF；上传限额默认 32MB 并与
  nginx 对齐。守门：`tests/test_w20_web_security.py`。
- **持久化显式化**：`PERSISTENCE_BACKEND` 默认 `sqlite`，只有显式 `supabase` 才上云，
  不再"机器上有 SUPABASE_* 就偷偷换库"。
- **数据出境默认关 + LLM 审计**：`LLM_ENABLED` 默认 0；调用写 `logs/llm_calls.jsonl`
  （`LLM_AUDIT_LOG=0` 可关）；报告披露"外部模型已调用 / 未调用（材料未出本机）"。
- **渲染修复**：新增 `src/utils/markdown.py`，报告/RCM/打印导出由原始 Markdown 改为
  渲染后的 HTML（真 `<h>` / `<table>`）。
- **HITL 可用性**：修复 S5 空面板、跑完导出失效；补"待确认续跑 / 显式放弃"
  （`/api/check/hitl/pending/<thread_id>`、`/api/check/hitl/cancel`）与 `/healthz`。
- **文档与自检**：`RUN.md` / `使用说明.md` / `DEPLOYMENT_GUIDE.md` 纠错；
  新增 `scripts/g0_check.py`（10 项验收自检）与 `CHANGELOG.md`。
- **遗留（本 W1 未做，已排入 W2–W6）**：4 个"无入口能力"只补了 HITL 续跑/取消，
  其余（访谈提纲/分析入口、证据管理入口、案例删除入口、两期对比入口）仍缺 UI 入口；
  账号体系与案例隔离仍未做（当前是单口令登录）。详见 `CHANGELOG.md` 与后续 W 任务。

---

## P0 —— 影响结论正确性（上线前必须做）

- [x] **用真实 LLM API 跑通全部 LLM 路径**（W17 完成，2026-10-14）
      · 已做（无需 key）：逐条审 prompt，当场抓出并修掉两处真问题 ——
        ① `DOC_ANALYSIS_SYSTEM` 索取 `severity_hint: 重大/重要/一般`，
        `extract_control_evidence` 再用 `_severity_to_signals` 把"重大"翻译成
        `major_violation + is_key_control`，形成**模型直接定缺陷等级**的通道
        （已删除该通道，守门：`test_w14_llm_prompt_guard`）；
        ② 访谈分析正文要求"未提金额填 0"但示例给了 `loss_estimate: 100`，
        示例比正文更能左右模型输出（已改 0）。
      · ~~**仍未做**~~（以下 4 条为 W17 实测之前的历史记录，已由后面的 W17 结果推翻，保留作过程留档）：
        `llm_rectification_node`、清单增强、访谈分析从未用真实模型跑通，
        只做过 mock 与「全部抛异常」降级。静态审查不能替代实测——
        它证明不了出口 Schema 在真实输出下能过、也证明不了模型不会换个说法给金额。
      · 阻塞点：`.env` 里的 `MEOO_PROJECT_API_KEY` 已失效
        （实测 403 `SERVICE_AK_PROJECT_NOT_FOUND`），需要一个可用的 key。
      · 2026-10-14 用户提供 DeepSeek key 后**实测仍然失败**：
        `curl` 直连官方接口（绕开本项目代码）同样返回
        401 `Authentication Fails, Your api key: ****6614 is invalid`
        → 判定为 **key 本身无效**（非本项目配置问题）。需换一个有效 key。
      · 实测脚本已就位：`scripts/llm_live_check.py`
        （换 key 后一条命令重跑；刻意让输入材料不含金额与等级词，
        因此输出里出现的任何金额/等级都只能来自模型编造）。
      · 验收：接真实 key 跑三个场景，确认出口 Schema 校验通过、
        报告里不出现模型自行给出的金额与等级。
      · **已顺带完成**（这次失败的实测换来的）：降级路径守门
        `tests/test_w17_llm_degradation.py` 8 项 —— LLM 全链路异常时三条路径
        必须静默降级不抛异常；出口契约必须拦住顶层 severity 与无出处金额。

      **W17 实测结果（DeepSeek `deepseek-flash`，`scripts/llm_live_check.py`，6/6 PASS）**

      实测**当场抓到 3 个真问题**，静态审查一个都没发现：

      1. **`signals` 是模型定级的隐蔽通道**（最严重）。
         `extract_control_evidence` 访谈分支原样透传模型输出的 signals，
         而 `grade_defect` 见到 `major_violation`/`management_override` 直接判重大、
         见到 `is_key_control` 判重要 —— 模型不写"重大"两个字，照样把等级定死。
         这比已封堵的 `severity_hint` 更隐蔽：静态审查只查 prompt 里有没有
         severity 字段，抓不到 signals。已改为统一置 `{"absence_of_control": True}`，
         模型给的信号降级为 `signal_lead`（待核线索，不进定级）。
      2. **风险解读拔高等级**。引擎判"重要"，模型在 `overall_reasoning` 里写成
         "……的重大缺陷"。根因是 prompt 写着"宁可高估风险，不可低估"，
         等于教模型上浮等级。已改：保守 = 把后果讲透，不是调高等级；
         并明令风险水平（高/中/低）与缺陷等级（重大/重要/一般）不得混用。
      3. **空内容静默返回**。`chat()` 原写法 `content or ""` 会把失败伪装成
         "模型说它是空的"。真因：flash 的思考 token 计入 max_tokens，
         而 ARS 门 1 的消毒包裹会让模型先花掉几百 token 解读边界声明，
         额度耗尽后 `finish_reason=length`、content 为空。
         已改为抛 ValueError（让重试兜住）+ `chat_json` 重试时额度翻倍（实测自愈一次）。

      另外清单生成节点会凭空给金额阈值（"单笔 50 万元以上"），已禁止，
      改为"达到公司授权审批标准"。

      · 遗留注意：**只实测了 `deepseek-flash` 一个模型**。
        换模型（含 DeepSeek 自家版本迭代）必须重跑 `llm_live_check.py` ——
        上面三个问题全都是换真实输入后才暴露的，静态审查替代不了。

- [x] **自由文本语义归一化的大规模语料验证**（W14 完成）
      72 条语料（30 缺陷 / 22 良好 / 10 含糊 / 6 否定陷阱 / 4 混合信号）
      → 首轮 13 条不符，全部修掉，现 72/72：
      · 误报 5 条：「检查未发现异常」「内控评价未发现重大缺陷」这类
        **否定的是结果不是控制**的回答被判成控制缺失（凭空制造缺陷）→
        加「否定词+结果动词+异常名词」模式识别。
      · 漏判 4 条：「一人保管」「兼做」「补签」等标准缺陷表述落到 unknown。
      · 误判 4 条：归一化修好后，`rule_matches` 的 trigger 子串又把它旁路了
        （"无差异"含"无"、"不确定有没有"含"没有"）→
        归一化判 present/unknown 时剔除通用否定词，只留领域专词。
      守门：`tests/test_w14_semantics_corpus.py`（删样本会红）。

## 已完成的历史版本并入（W15/W16，2026-10-14）

旧版本里有价值的能力已并入主版本，详见 `INTEGRATION-NOTES.md`
（含"未并入但思路留档"，删掉旧目录也不会丢）。

| 并入 | 来源 | 落点 |
|---|---|---|
| 总账/银行对账解析 | P0 Reader | `src/evidence/recon.py`（原版文件读取是**模拟实现**，真实解析为本版补齐） |
| 代理商/渠道风险域 | 扩展Skill 02 | `src/plugins/domains/channel_agent.py`（8 条） |
| 投后管理域 | 扩展Skill 04 | `src/plugins/domains/post_investment.py`（8 条） |
| 激励/返利检查点 | 扩展Skill 03 | `sales_revenue` 域新增 3 条 |
| 证照操作层检查点 | 扩展Skill 01 | `license_review` 域新增 3 条 |
| ARS 沙箱思路 | P0 | `safety/` 五道门 + 对账模块的不信任输入处理 |

**删除前已打包**：`C:\Work\01-内控审计Agent_待删存档_20261014.tar.gz`（192 项）。

## P1 —— 影响专业深度与可用性

- [ ] **规则密度扩充**：W5 已把资金/销售/核心控制拆成原子题（现 18 域 156 条、默认生效 150，单域 4–31）；其余域仍 4–8 条；
      实务上一次销售专项通常要 20–30 个检查点。
      优先补：销售与收款（8→15）、资金活动（7→15）、资产管理（8→15）、
      人力资源（5→12）、财务报告（6→12）。

- [ ] **行业层扩充与结构化**
      现有 4 套（金融/物流/制造/零售），靠关键词路由。
      缺：医疗、建筑与房地产、互联网/软件、政府与事业单位、能源。
      且应为结构化风险画像（行业特有风险清单 + 对应检查点），
      而不是一段文字描述。

- [ ] **政策雷达核实状态与时效**
      条目为静态库，标注「未独立核实」但无"最后核实时间/核实人"字段，
      也无自动更新机制。使用者无法判断条目有多旧。
      建议：加 `verified_at` / `verified_by` / `source_url` 字段，
      超 90 天的条目在报告中加粗提示。

- [ ] **制度库补齐**
      现有 36 份。缺：上市公司内控指引（证监会）、《企业内部控制审计指引》
      实务指引、SOX 302/404 与 PCAOB AS 2201 原文（目前只在描述里提到，
      制度库无原文）、《保险公司内部控制准则》等行业专项。
      **只收录能取得原文的，取不到的一律只做索引条目并标注未收录。**

## P2 —— 工程与产品化

- [x] **交付链路自洽**（W18，2026-10-15 已完成）
      修复上传解析静默失效、Dockerfile 引用已删除文件、端口三值并存、
      `.bat` LF 换行导致双击失败。已由 `tests/test_w18_deployment_sanity.py`
      22 项守门（I23–I28）钉死，防止重构后再度漂移。

- [ ] **上传文件自动分流到输入材料**：目前解析后需用户手工分配到 14 个
      材料字段。实务上制度手册/盘点表/对账表识别率高，可按文件名与正文
      关键词自动归类，人工确认即可。

- [ ] **多用户与权限**：当前是"单口令登录"（W1 新增 `WEB_AUTH_PASSWORD` + `/login` +
      CSRF），仍**没有账号体系**、案例可见性控制与操作审计。要做成事务所在内部多人共用，
      需要用户表、角色（填报/复核/查看）、案例归属与访问控制。
      （W1 已把"完全无鉴权"补到"单口令"，这里记的是剩余缺口。）

- [ ] **案例库容量与清理**：`/api/cases` 返回上限 50 条，无分页与归档。
      W2 已提供 `admin.py cleanup/vacuum` 做离线治理，但**在线分页/归档 UI 仍未做**。

- [ ] **测试数据隔离（W2 事故后新增，优先）**：
      W2-A 首轮测试曾误用真实 `data/` 清理了约 443 条历史测试/演示案例（见 CHANGELOG
      「已知事故与改进」）。新测试已全部用 tmp 路径 + `confirm=True`，但**仍有一批旧测试**
      （如 `test_specialist_workflow` 的持久化用例）直接 `Store()` 写仓库 `data/`。
      建议：`Store` 支持 `SPECIALIST_DATA_DIR` 环境变量，`tests/conftest.py` 在 import 前
      把数据目录整体重定向到 pytest 临时目录，彻底隔离真实数据。

- [ ] **并发与性能**：单次检查约 0.2–20s（取决于是否接 LLM）。
      未做并发压测；LangGraph 的 SqliteSaver 在多进程下需验证。

- [ ] **导出格式**：Word / HTML 已支持，缺 PDF 与 Excel（缺陷台账、
      整改跟踪表用 Excel 更实用）。

- [ ] **交付包完整性自检**：`deliver.py package` 目前不校验文件是否齐全
      （依赖测试保证），建议包内自带 manifest 与校验和。

## P3 —— 已知不做（有意为之，勿重复提）

- 不出具审计意见或鉴证结论 —— 缺陷分级是企业自评口径。
- 不替代抽样、盘点、函证等现场程序 —— 报告与 Critic 闸门中显式披露。
- 不提供税务筹划与法律定性意见 —— 税务域只检查"内控是否存在"。
- 不自动执行审批、签发、账务调整 —— 所有处置建议均标须人工审批。

---

## 已修复的历史问题（供回溯，勿重复修）

| 问题 | 修复版本 |
|---|---|
| 硬编码金额导致凭空定级 | P0 修复（`loss_source` 门控） |
| LLM 输出等级→金额→等级的循环论证 | 同上（删 `_severity_to_loss`） |
| 制度库未收录的依据被伪造 doc_id | 同上（`resolve_basis` 返回 None） |
| 问卷项静默丢弃 | W2（覆盖率披露） |
| 门1/门3 默认未强制、安全异常被吞 | W6 |
| 零输入判"有效"（假阴性） | W7 |
| 图与引擎结论不一致 | W7（统一 `decide_effectiveness`） |
| 整改时限重大晚于重要（倒置） | W8 |
| 工作底稿未进交付信封 | W8b |
| 零输入显示"健全度 100 分/低风险" | W11（撤分移入 `build_dashboard`） |
| 自由文本漏判 50% | W12（语义归一化） |
| 「否定结果」被误判为控制缺失（凭空制造缺陷） | W14（结果否定模式 + 72 条语料） |
| 归一化被引擎 trigger 词表旁路 | W14（present/unknown 时剔除通用否定词） |
| 模型经 severity_hint 直接决定缺陷等级 | W14（删除 `_severity_to_signals` 通道） |
| 访谈分析金额示例 100 诱导模型编金额 | W14（示例改 0 + 守门测试） |
| 全量分母致结论恒为"无法评定" | W13（按作答反推范围） |
| `cp .env.example .env` 配了等于没配（无代码读 .env） | W1/2.1.0（`config.bootstrap()` 自动加载） |
| 默认监听 `0.0.0.0` 且完全无鉴权，案例库暴露给内网 | W1/2.1.0（默认 127.0.0.1 + 口令强制 + CSRF） |
| 机器上恰好有 `SUPABASE_*` 就悄悄切换云端存储 | W1/2.1.0（`PERSISTENCE_BACKEND` 默认 sqlite） |
| 外部模型默认可用、材料可能出域且无留痕/披露 | W1/2.1.0（`LLM_ENABLED` 默认 0 + JSONL 审计 + 报告披露） |
| 报告/RCM/打印导出把 Markdown 原样显示（不可读） | W1/2.1.0（`src/utils/markdown.py` 渲染成 HTML） |
| HITL S5 面板为空、跑完导出失效、放弃后 pending 清不掉 | W1/2.1.0（S5 measures 渲染 + docs_html + cancel） |
