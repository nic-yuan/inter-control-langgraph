# 内控专项检查 Agent

面向会计师事务所、内审部门与中小企业合规岗位的**内部控制专项检查智能体**。
对标真实专项检查工作流：立项 → 了解 → 风险识别 → 控制测试 → 缺陷认定 → 整改 → 验证 → 报告；
无现成内控体系的被检查方，可从零生成一套内控制度。

**核心设计原则：确定性优先。** 不接大模型也能完整跑通（`use_llm=False`），
结论可离线复现、可写进 CI、可逐条追溯到证据与制度原文。

---

## 一、它能做什么

| 能力 | 说明 |
|---|---|
| 检查域插件化 | 18 个检查域插件、156 条检查规则（默认生效 150，资金/销售/核心控制已拆原子题），覆盖组织架构、人力薪酬、存货固资、合同、担保、研发、工程、财务报告、预算、外包、内部信息传递、销售与收款、资金与报销、税务管理、渠道与代理、投后管理、证照审查（显式放行）、通用控制（含 ITGC/反舞弊） |
| 权威依据 | 制度库 36 份：COSO 2013、《企业内部控制基本规范》、**全套 18 项应用指引官方原文**、《评价指引》、IIA 标准等 |
| 缺陷认定 | 设计/运行 × 重大/重要/一般；问卷按**四态**作答（已建立且有效执行／有制度但执行不到位／未建立／不适用），答"执行不到位"判**运行缺陷**而非设计缺陷，答"不适用"不计入覆盖率分母并逐条披露；定级口径显式披露（定量/定性），无量化依据时**绝不套用金额阈值** |
| 依据可回溯 | 每条缺陷标注〔制度库原文可核验〕或〔制度库未收录，须核对原文〕，未收录的**不冒充已核验** |
| 工作底稿 | 风险控制矩阵（RCM）、穿行测试底稿、抽样测试记录 |
| 整改闭环 | 整改建议（责任人/时限/控制目标）+ 验证台账 + 管理层回复函 + 跟踪台账 |
| 两期对比 | 已整改 / **未复测** / 新增 / 持续存在 / 等级变化 —— 严守「没查到 ≠ 已整改」 |
| 量化看板 | 内控健全度分（越高越好）+ 风险指数（越高越差）+ 重大缺陷处置建议，公式全部公开 |
| 交付包 | 一键产出 14 份文档（方案/底稿/报告/函件/台账/看板）+ 证据清单 + 原始 JSON |
| 安全层 | ARS 五道门（消毒 → LLM → Schema 强校验 → Critic 复核 → 封印）+ 三条红线 + Critic 完整性闸门 |

## 二、它**不能**做什么（重要）

- **不出具审计意见或鉴证结论**。缺陷分级为企业自评口径，重大事项须人工复核。
- **不替代抽样与现场程序**。问卷自述只能支撑"设计是否存在"的初步判断，
  运行有效性结论须执行抽样测试后才能下；这一点在报告与 Critic 闸门中显式披露。
- **不独立核实政策雷达条目**。未逐条核对官方原文的条目标注「未独立核实，须二次确认」。
- **制度库未收录的依据不伪造**。跨境税务（VAT）、平台规则等外部/境外规则的引用一律标注须人工核对。
- **不执行任何审批、签发或账务调整**，所有定性结论与处置决定须经人工复核。

## 三、快速开始

```bash
# 1) 安装依赖（Windows）
scripts\setup.bat          # 或：pip install -r requirements.txt

# 2) 启动 Web 界面
scripts\start_web.bat      # 或：python -m src.specialist_web
#    浏览器打开 http://127.0.0.1:8501   （端口用环境变量 PORT 改）

# 3) 命令行跑一次检查并生成交付包
python scripts/deliver.py package --case my_case.json --out 交付包/

# 4) 两期对比（整改跟踪）
python scripts/deliver.py compare --prev-id <id1> --curr-id <id2>
```

一次最小可用的 `my_case.json`：

```json
{
  "company": "宁波某跨境电子商务有限公司",
  "business_type": "跨境-Temu半托管合规",
  "check_domains": ["core_controls"],
  "questionnaire": {
    "segregation_of_duties": "否",
    "it_access_review": "无",
    "vat_registration": "未注册"
  }
}
```

## 四、自检与测试

```bash
python -m pytest tests -q              # 798 通过 / 2 skipped / 678 subtests（W9 交付版）
python scripts/e2e_check.py            # 端到端 7 个场景不变式校验
python scripts/g0_check.py             # 安全止血自检（G0 门槛：配置/持久化/鉴权/LLM 开关）
python scripts/quality_check.py        # 产出质量五维评分自检
python tests/eval/baseline.py diff     # 与基线对比，确认无回归
```

端到端 7 个场景（跨境电商专项、制造业资产专项、央企治理担保专项、合同专项含佐证、
从零建制度、零输入、整改闭环）全部通过，产出质量分 75–100。

## 五、目录结构

```
src/
├── plugins/            检查域插件（新增检查域不改基座）
│   └── domains/        18 个业务域规则包（156 条规则）
├── knowledge/          双层知识库
│   ├── regulations/    制度库（36 份，含 18 项应用指引原文）
│   ├── defect_grading.py  缺陷分级引擎
│   └── industries/     行业层
├── ic_specialist/      确定性引擎（director.py / templates.py）
├── metrics/            量化：健全度 / 风险指数 / 处置建议 / 产出质量评分 / 看板
├── guardrails/         红线与契约（R1 无据定性 / R2 置信度 / R3 不确定包装为确定）
├── safety/             ARS 五道门：sanitize / critic / gate / resolver
├── persistence/        案例存档 + 两期对比
├── graph/              LangGraph 编排 S0–S8 + HITL
└── specialist_web.py   Flask Web 界面
scripts/                e2e_check / deliver / quality_check / import_yyzy
schemas/                JSON Schema（全部 additionalProperties:false）
tests/                  798 项测试 + 语料 + 基线
```

## 六、文档

**开发/评审**

- `架构说明.md` —— 唯一架构文档（替代此前的 ARCHITECTURE.md / ARCHITECTURE_OVERVIEW.md / 设计基线.md）
- `RUN.md` —— 运行方式与 API、关键不变式
- `ACCEPTANCE.md` —— 验收标准与当前评分
- `BACKLOG.md` —— 剩余技术债
- `RETROSPECTIVE.md` —— 项目复盘（v1.0 时期两份复盘的合并稿）

**使用/交付**

- `使用说明.md` —— 快速上手（安装、配置、三条硬性约束）
- `用户手册.md` —— 完整操作手册（四步向导、HITL、结果区）
- `管理员手册.md` / `FAQ.md` —— 运维与常见问题
- `部署说明.md` —— 客户一页版部署（5 分钟装起来）
- `DEPLOYMENT_GUIDE.md` —— 运维部署细节（Docker/Nginx/备份/排障）
- `EXPORT_GUIDE.md` —— 报告导出（Word 等）
- `验收单.md` / `真实案例试跑记录.md` —— 交付验收证据

## 七、适用与不适用场景

**适用**：中小事务所做专项检查底稿与报告初稿、企业内审部门的年度内控评价、
集团对下属单位的合规体检、拟上市/拟融资主体的内控短板自查。

**不适用**：需要出具鉴证结论的法定审计、需要现场盘点与函证程序的实质性程序、
涉及法律定性与税务筹划的专业判断。这些环节本产品只提供线索与底稿框架，不提供结论。
