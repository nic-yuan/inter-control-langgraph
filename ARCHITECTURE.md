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

## 6. 产出物

S0 检查方案、S3 三份底稿（RCM / 穿行 / 抽样）、S4 缺陷认定表、S5 整改手册、
S6 整改验证、S7 报告 + 管理层回复 + 整改跟踪台账、S8 制度文档、政策雷达待办。

## 7. 已知技术债（W0 之后仍存在，见 BACKLOG.md）

- `assess_controls` 为硬编码 if 子串匹配，问卷措辞变化即可能漏检
- `DEFECT_SPECIFIC_REMEDIATION` 按完整缺陷字符串精确匹配，脆弱
- 行业路由"先匹配先赢"，优先级不可外部配置
- `src/workflow/approval.py`（三级审批）仍未接入图
- ARS 安全层（输入沙箱 / Schema 校验 / Critic 复核 / 护栏声明）尚未接入，计划于 W3

## 8. 运行与验收

见 `RUN.md`（运行）与 `ACCEPTANCE.md`（95 分验收标准）。
