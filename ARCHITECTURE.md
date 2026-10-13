# 内控专项检查 Agent v2 · 架构说明（现行）

> 建立日期：2026-10-13（W0 技术债清理时补写）
> 适用版本：v2.0-mvp-specialist（tag a1e181b）及其后的 W0 修复
> 说明：旧的 `ARCHITECTURE_OVERVIEW.md` 描述的是 v1.0 多 Agent 链路，已过时，仅供历史参考。

## 1. 设计主轴

**确定性引擎为主干，LLM 为可选增强层。**

v1.0 的失败教训（`RETROSPECTIVE.md`）：六节点全靠 LLM Prompt-Response，输出不可复现、不能离线验证。
v2.0 因此把方法论固化进代码——问卷 → 发现 → RCM → 缺陷分级 → 整改验证全部是确定性规则，
LLM 只在四个可选节点做"白话解读/建议增强/报告润色"，且失败静默降级不阻塞主链路。

这条主线写在验收硬门槛里（`ACCEPTANCE.md` 3.2）：`use_llm=False` 时全链路可离线复现。

## 2. 链路与节点

LangGraph `StateGraph(ComplianceCheckState)`，9 个确定性节点 + 4 个可选 LLM 节点：

```
specialist_scope (S0 立项+S1 了解)
  → [llm_checklist]
  → specialist_file_analysis（上传文件→证据，仅 use_llm=True）
  → specialist_interview_analysis（访谈→发现，仅 use_llm=True）
  → specialist_assess (S2 风险识别 + S3 控制测试；合并去重；生成 RCM/穿行/抽样)
  → specialist_grade (S4 缺陷认定)
  → [llm_risk]
  → 条件路由：有制度 → specialist_remediate(S5) → [llm_rectification] → specialist_verify(S6)
              无制度 → specialist_build_system(S8 从零建制度)
  → specialist_report (S7 报告 + 政策雷达)
  → [llm_followup] → END
```

## 3. LLM 门控（W0-R1 修复后的现行语义）

- `use_llm=True` 且模块可用 → 证据分析 + 4 个增强节点全部启用；
- `use_llm=False` → **全链路零 LLM 调用**，包括上传文件/访谈分析；
  被跳过的材料会记入 `summary.evidence_skipped` 并在报告中告知，不静默忽略。

统一由 `src/graph/specialist_workflow.py::_llm_gate()` 把关，
所有 LLM 流量最终收敛到 `src/llm/deepseek_client.py::chat()`（安全层的唯一入口）。

## 4. HITL 人工确认（W0-R2 修复后的现行实现）

三处决策点：S2/S3 控制发现、S4 缺陷分级、S5 整改方案。

- 检查点：`SqliteSaver`（`data/hitl_checkpoints.sqlite`），可跨进程/重启恢复；依赖缺失时回退 `MemorySaver` 并告警
- 运行元数据：`data/hitl_runs.json`（thread_id → case / use_llm / status），恢复时据此重建图
- 引擎 API：`start_specialist_run()` / `resume_specialist_run()` / `list_pending_runs()`
- Web API：`POST /api/check/hitl`、`POST /api/check/hitl/resume`、`GET /api/check/hitl/pending`
- 工作台勾选"启用人工确认"后即走该流程，中断载荷渲染在中栏确认面板

## 5. 模块地图

| 模块 | 职责 |
|---|---|
| `src/ic_specialist/director.py` | 确定性引擎：问卷规则、RCM/穿行/抽样底稿、整改、验证、建制度 |
| `src/knowledge/` | L1 权威标准库（base.py）+ 缺陷分级（defect_grading）+ L2 行业层（industries/、crossborder） |
| `src/policy_radar/` | 政策待办匹配 + 新鲜度警示（人工核对日期见 `LAST_REVIEWED`） |
| `src/graph/specialist_workflow.py` | 编排、状态↔case 契约、HITL、产出装配 |
| `src/graph/specialist_llm_nodes.py` | 4 个 LLM 增强节点与提示词 |
| `src/llm/deepseek_client.py` | LLM 唯一出口（DeepSeek / 百炼网关） |
| `src/specialist_web.py` | Flask 三栏工作台（:8501）与 HTTP API |
| `src/persistence/` | SQLite 本地存储 / Supabase 可选后端 |
| `src/exporters/` | Markdown 聚合导出、Word 导出 |
| `src/parser/doc_parser.py` | 上传文件解析（pdf/docx/xlsx） |
| `src/knowledge/regulations/` | **W1**：19 份制度库（结构化索引 + 文号兜底 + 全文定位 + 企业画像匹配），引用回溯的 ground-truth |
| `schemas/` | **W2**：12 份 draft-07 输出契约，全部 `additionalProperties:false` |
| `src/guardrails/` | **W2**：护栏规则集——`schemas`（加载/校验）、`redlines`（三条红线）、`contracts`（insufficient/partial 契约）、`refusal`（拒绝/拿不准清单）、`policy`（统一入口 `screen()`） |
| `src/metrics/` | **W2**：纯计算量化公式——`risk_scoring`（健全度分）、`disposition`（定级与处置）、`risk_index`（风险综合指数） |
| `src/safety/` | **W3**：ARS 安全层——`sanitize`（门1 输入消毒）、`gate`（总闸编排）、`critic`（门4 独立复核评分）、`resolver`（门5 封印）、`citation_check`（自由文本引用核验）；另 `schemas/specialist_result.schema.json` 描述基座内部产出 |

### 5.1 护栏层与量化层要点（W2）

**三条红线由 prompt 自律改为代码判定**（`src/guardrails/redlines.py`）：

| 红线 | 判据 |
|---|---|
| R1 禁止编造 | 引用须命中制度库；引文须在原文逐字找到；非官方文件不得作定性依据；定级须有证据；金额不得填 0 代替 null |
| R2 禁止低信息高置信 | insufficient/partial、证据缺失、覆盖率不足时，置信度上限 0.8（0.8 本身放行，判定用严格大于） |
| R3 禁止包装不确定 | 待定/低置信与确定性措辞互斥；不确定表述必须进 `caveats`；待定必须标记人工复核 |

**方向约定（勿搞反）**：`metrics.risk_scoring.assess()` 输出**健全度分**（0-100，高=内控好）；
`metrics.risk_index.compose()` 输出**风险指数**（0-100，高=风险大）。两者方向相反。

**护栏声明锁定**：`resolver_output.schema.json` 的 `guardrails.statement` 为 `enum` 白名单，
LLM 不得改写或弱化；内控域取值须与 `src/guardrails/policy.py::GUARDRAILS_STATEMENT` 逐字一致
（由 `test_w2_schemas.py` 断言防漂移）。

### 5.2 安全层（W3）

**五道门**：不可信输入 → `[1 消毒]` → `[2 LLM 生成]` → `[3 Schema 强校验]` → `[4 Critic 复核]` → `[5 封印]`

| 门 | 模块 | 要点 |
|---|---|---|
| 1 | `safety/sanitize.py` | 注入特征检测 + **结构隔离** + 截断。**不做字符过滤**——源实现（版本 D）的 ASCII 白名单会把中文正文清空 |
| 3 | `llm/deepseek_client.chat_json(schema=...)` | 校验失败时把**具体错误**回灌给模型重试；`on_schema_fail` 可选 raise/annotate |
| 4 | `safety/critic.py` | 独立复核，可信源是**制度库原文 + 已确认证据**；0-10 分，`<4` 打回、`<3` 或争议 `>3` 升人工、`>=6` 放行 |
| 5 | `safety/resolver.py` | 护栏声明不可覆盖；局限性缺失时强制补齐；**阻断也照样封印**，绝不产出裸输出 |

**guardrails 与 safety 的分工**：`guardrails` 是规则库（可单独调用），`safety` 是把规则串成强制门的执行链路。
前者做二进制 PASS/FAIL 判定，后者做评分与升级决策，不重复实现。

**两类输出各用一套 Schema**（混用必然失败）：
`specialist_result`（基座 `run_specialist_graph` 内部产出，含各阶段 Markdown）与
`specialist_report`（对外交付的结构化报告，严格）。`_assemble()` 已写入 `output_type` 供自动匹配。

**自由文本走不了结构化红线**：`llm_followup_node` 产出的是 Markdown，
由 `safety/citation_check.py` 抽取书名号标题与文号回制度库核对，疑似编造时附加警示段落。
文号未匹配判"疑似编造"，标题未匹配仅提示——企业自有制度本就不在库中。

## 6. 产出物

S0 检查方案、S3 三份底稿（RCM / 穿行 / 抽样）、S4 缺陷认定表、S5 整改手册、
S6 整改验证、S7 报告 + 管理层回复 + 整改跟踪台账、S8 制度文档、政策雷达待办。

## 7. 已知技术债（W0 之后仍存在，见 BACKLOG.md）

### 7.0 已修复（2026-10-14 实测暴露的实质缺陷）

| 问题 | 修复 |
|---|---|
| 缺陷金额是规则硬编码常量（如 VAT 未注册=300万），等级由该数字决定 → 凭空定级 | `grade_defect` 增 `loss_source`；仅 `LOSS_FROM_INPUT` 才启用金额阈值，否则定性分级并显式披露 |
| LLM 路径用"严重程度"反推金额，再用金额定级 → 循环论证 | 删除 `_severity_to_loss`；LLM 提取的金额一律不作为分级依据，仅留 `loss_lead` 待核 |
| 缺陷依据输出行业类名，无文号无条款，制度库未被引用 | 新增 `resolve_basis()`；命中制度库带文号与〔原文可核验〕，未收录标〔须核对原文〕，**不伪造 doc_id** |
| 缺陷定级无证据编号 → 安全层判"无据定性" | finding 挂 `evidence_ids`（`Q:<问卷项>`），产出 `evidence_registry` 证据清单 |
| 政策雷达"未独立核实"标记不进交付物 | 报告渲染补核实状态与警示注 |
| 问卷未识别项静默丢弃 → "填了就等于查了"的假安全感 | `unrecognized_question_keys()` + 报告新增「资料覆盖与未识别项」节 |
| Critic 传空 confirmed 集合时跳过证据校验 → 静默放行 | 区分"未指定"（取 registry）与"明确无证据"（必须校验） |
| Critic 有质疑但分数尚可时诊断信息不进 `major_concerns` | 取消 `score<5.0` 门槛，未确认即输出质疑 |

### 7.1 仍存在的债务

- **制度库仅 19 份**：18 项应用指引中仅收录第 7 号（采购业务），第 6/8/9/16/17/18 号
  及跨境税务、平台规则均未收录，缺陷依据大量落在〔制度库未收录〕。属内容缺失，需补原文
- **检查规则仅覆盖 12 个问卷项**（`QUESTIONNAIRE_KEYS`），其他内控域（存货、固定资产、
  担保、合同、研发等）无规则。这是 W4 插件机制要解决的核心问题
- `assess_controls` 为硬编码 if 子串匹配，问卷措辞变化即可能漏检
- `DEFECT_SPECIFIC_REMEDIATION` 按完整缺陷字符串精确匹配，脆弱
- 行业路由"先匹配先赢"，优先级不可外部配置
- `src/workflow/approval.py`（三级审批）仍未接入图
- ARS 五道门已在 W3 建成，但**尚未全局强制**：`chat_json(schema=)` 与 `chat(sanitize_user=)`
  默认关闭（只为不可信入口显式开启），调用方不传参仍可绕过门 1/门 3
- Critic 的完整性闸门仅实现 mode1/2/3/4，mode5-7（缺口当创新 / 虚构流程 / 视角锁死）仍为 `NOT_CHECKED`
- 安全组件异常时被 `except` 吞掉并跳过（如引用核验失败），是"可用优先"的取舍，需监控补日志告警
- `refusal.py` 的关键词匹配存在误拒绝风险，当前策略是"漏拒绝优于误拒绝"，
  仅匹配明确行为意图，不做模糊语义判断

## 8. 质量护栏与基线

- 确定性语料：`tests/corpus/deterministic.jsonl`（45 条，进 CI），由
  `tests/test_w2_corpus.py` 参数化驱动，执行器为 `tests/corpus/runner.py`
- 语义语料：`tests/corpus/semantic.jsonl`（12 条，需 LLM/人工评判，**不进 CI 门槛**）
- 迁移说明与来源标注：见 `tests/corpus/README.md`
- 基线落档与 W3 退化对比：
  ```bash
  python tests/eval/baseline.py save    # 落档
  python tests/eval/baseline.py diff    # 对比（有差异时退出码 1）
  ```

## 9. 运行与验收

见 `RUN.md`（运行）与 `ACCEPTANCE.md`（95 分验收标准）。
