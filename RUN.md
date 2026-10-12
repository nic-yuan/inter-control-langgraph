# 内控专项检查 Agent · 运行说明

一个**通用内控专项检查 Agent**：对标企业真实专项检查工作流（立项 → 了解 → 风险识别 →
控制测试 → 缺陷认定 → 整改 → 验证 → 报告；无现成制度则从零建立），基于权威内控框架
（COSO、基本规范、18 项应用指引、评价指引）与行业知识库（跨境 / 物流）推导，无需大模型即可运行。

---

## 1. 架构（标准 LangGraph 构建方法）

```
src/
├── state/__init__.py            # ComplianceCheckState（含 S0–S8 扩展字段）
├── knowledge/                   # 双层知识库
│   ├── base.py                  # L1 权威标准 + 路由 + 缺陷分级知识
│   ├── defect_grading.py        # 缺陷分级引擎（设计/运行 × 重大/重要/一般）
│   ├── industries/              # L2 行业层（跨境 + 物流）
│   └── crossborder.py
├── ic_specialist/               # 确定性引擎（可离线，可接入图）
│   ├── director.py              # S0–S8 主逻辑
│   └── templates.py             # 正式产出物（Markdown）
├── policy_radar/                # 政策雷达（主动模式）
└── graph/
    └── specialist_workflow.py   # LangGraph 编排 S0–S8 + HITL 决策点
```

**编排（`src/graph/specialist_workflow.py`）** 把确定性引擎拆成节点，在 `StateGraph` 中编排：

```
specialist_scope(S0/S1) → specialist_assess(S2/S3) → specialist_grade(S4)
   ├─ 有现成制度 → specialist_remediate(S5) → specialist_verify(S6) → report
   └─ 无现成制度 → specialist_build_system(S8) → report
specialist_report(S7)  # 含政策雷达主动提示
```

**HITL 决策点**（启用 `hitl=True` 时，在 S2/S3、S4、S5 三处 `interrupt` 暂停等待人工确认）。

---

## 2. 运行方式

> **Windows 一键脚本（2026-10-12 新增）**：
> - `scripts\setup.bat` —— 创建 .venv + 装依赖（首次运行一次即可）
> - `scripts\run_demo.bat` —— 离线确定性演示（方式 A 的双击版）
> - `scripts\start_web.bat` —— 启动 Web 三栏工作台（方式 C 的双击版）

### A. 离线确定性演示（无需 LLM、无需 LangGraph）
```bash
cd agent
PYTHONPATH=. python scripts/run_specialist_check.py
# 输出 7 份正式文件至 agent/output/
#   01_检查方案_S0.md … 07_政策雷达待办.md
```

### B. LangGraph 主流程（推荐 / 标准 agent）
```python
from src.graph.specialist_workflow import run_specialist_graph

case = {
    "company": "星海跨境（深圳）有限公司",
    "business_type": "跨境-Temu半托管合规",
    "platforms": ["Temu"], "markets": ["美国", "欧盟"],
    "has_existing_system": False,          # False = 从零建制度(S8)
    "questionnaire": {                     # 双通道输入契约（Web 表单 / CLI 均产出此结构）
        "segregation_of_duties": "否",
        "vat_registration": "未注册目的国 VAT",
        # ... 其余控制现状问题
    },
    "remediation_evidence": {},            # 整改证据 {M01: "..."}
}
out = run_specialist_graph(case, hitl=False)   # hitl=False：离线自动通过确认点
print(out["summary"])     # 缺陷计数 / 分级 / 政策待办 / 是否建制度
print(out["docs"])        # scope/defect_table/remediation/verification/ic_system/report/policy
```

### C. Web 三栏工作台
```bash
cd agent
PYTHONPATH=. python -m src.specialist_web
# 浏览器打开 http://127.0.0.1:8501
# 左：配置+问卷 ｜ 中：S0–S8 进度 ｜ 右：正式产出物
# 后端默认走 LangGraph（缺 LangGraph 时自动回退确定性引擎）
```

### D. 验收测试
```bash
cd agent
PYTHONPATH=. python -m unittest tests.test_specialist_workflow -v   # 10 项全过
```

---

## 3. 双通道输入契约（`case`）

| 字段 | 说明 |
|------|------|
| `company` | 被检查单位 |
| `business_type` | 业务类型（驱动 L2 行业知识路由） |
| `platforms` / `markets` | 平台 / 市场（政策雷达匹配） |
| `has_existing_system` | True=已有制度走 S0–S7；False=从零建 S8 |
| `questionnaire` | 控制现状问卷（证据 → 发现） |
| `remediation_evidence` | 整改证据 `{Mxx: "证据描述"}`（驱动 S6 闭环） |
| `as_of` / `applicable_standards` / `scope_areas` | 可选覆盖项 |

通道 A：Web 工作台表单 → `_build_case()` → `case`。
通道 B：CLI / 脚本（如 `scripts/run_specialist_check.py` 的 `DEMO_CASE`）→ `case`。
两者产出的 `case` 结构一致，引擎无差别处理。

---

## 4. HITL（人工确认）用法

`create_specialist_workflow(hitl=True)` 会在三处插入 `interrupt`。宿主（如 UI）以
**流式（stream）/ 异步** 方式运行图，捕获 `__interrupt__` 事件，将决策点展示给人工；
人工确认（或附修改意见）后，用 `Command(resume=决策)` 继续，直至图结束。

> 注意：本环境的同步 `invoke` 不暂停（自动通过），故 `run_specialist_graph(..., hitl=True)`
> 以内置「自动确认」演示完整暂停/恢复循环；真实人工介入须使用 stream/async 运行时。

---

## 5. 依赖

- `flask`（Web 工作台）
- `langgraph` + `langchain-core`（LangGraph 编排；缺失时 Web 自动回退确定性引擎，图不可编译）
- 确定性引擎与知识库本身**零外部依赖**，可完全离线运行与验证。

---

## 6. 输出物（正式模板，依据《企业内部控制基本规范》及配套指引）

| 阶段 | 文件 | 内容 |
|------|------|------|
| S0 | 检查方案 | 范围、适用标准、检查目标 |
| S4 | 缺陷认定表 | 等级 / 类型 / 领域 / COSO 要素 / 依据 / 理由 |
| S5 | 整改建议书 | 措施 / 责任 / 时限 / 控制目标 / 依据 |
| S6 | 整改验证报告 | 闭环进度与结论 |
| S7 | 专项检查报告 | 缺陷摘要 + 整改 + 验证 + 政策雷达 |
| S8 | 内部控制系统制度 | 从零建立的基线制度（8 章） |
| —  | 政策雷达待办 | 主动推送的政策/平台规则变更待办 |
