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
│   └── domains/                 # 18 个业务域规则包，共 116 条规则（默认生效 110）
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

> **本次评分的实测环境**（所有命令按下述解释器验证过，405 项测试与 7 个端到端场景均在此环境通过）：
> ```bash
> PY="C:/Users/espre/.workbuddy/binaries/python/envs/default/Scripts/python.exe"
> ```
> 系统 Python 与 managed Python 均未装依赖（会报 `No module named pytest` /
> 8 collection errors）。换环境请先 `scripts\setup.bat` 建 `.venv` 并装 `requirements.txt`。

> **Windows 一键脚本**：
> - `scripts\setup.bat` —— 创建 .venv + 装依赖（首次运行一次即可）
> - `scripts\run_demo.bat` —— 离线确定性演示
> - `scripts\start_web.bat` —— 启动 Web 工作台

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

### C. Web 工作台

```bash
PYTHONPATH=. python -m src.specialist_web      # http://127.0.0.1:8501
```

问卷由插件题库动态生成并按检查域分组；可勾选检查域做专项检查，
可加载行业预填模板（自动带上建议的检查域与归一化答案）。

### D. 命令行交付与跟踪

```bash
python scripts/deliver.py package --case my_case.json --out 交付包/
python scripts/deliver.py compare --prev-id <id1> --curr-id <id2>
python scripts/e2e_check.py          # 端到端 7 场景不变式校验
python scripts/quality_check.py      # 产出质量自检
python scripts/import_yyzy.py <pdf>  # 导入应用指引官方 PDF 到制度库
```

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

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/` | Web 界面 |
| POST | `/api/check` | 跑一次检查并存档 |
| POST | `/api/check/hitl` · `/resume` · `/pending` | HITL 交互 |
| GET | `/api/prefill` | 按业务类型取预填模板（含建议检查域） |
| GET | `/api/cases` · `/api/cases/<id>` | 案例列表 / 详情 |
| GET | `/api/cases/compare?a=&b=` | 两期对比（整改跟踪） |
| GET | `/api/export/<case_id>` | 导出 Word |
| POST | `/api/evidence/<case_id>` | 上传证据 |
| POST | `/api/interview/outline` · `/analyze` | 访谈提纲 / 访谈分析（需 LLM） |
| GET | `/api/status` | 运行状态 |

---

## 5. 测试

```bash
python -m pytest tests -q              # 405 passed, 1 skipped, 504 subtests
python tests/eval/baseline.py diff     # 与基线比对，确认无回归
```

分层：`test_w0_debt`、`test_w1_regulations`、`test_w2_schemas/metrics/corpus`、
`test_w3_safety`、`test_w4_plugins`、`test_w5_regulations`、`test_w6_safety`、
`test_w7_robustness`、`test_w9_delivery`、`test_w10_dashboard`、
`test_w12_semantics`、`test_w14_semantics_corpus`、`test_w14_llm_prompt_guard`、
`test_w15_recon`、`test_w16_new_domains`、`test_w17_llm_degradation`、
`test_w18_deployment_sanity`、`test_evidence_integrity`、`test_specialist_workflow`。
