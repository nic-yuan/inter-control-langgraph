# 合规检查Agent - 待办清单 (BACKLOG)

> 记录剩余未完成的优化任务，按优先级排序。

---

## ✅ 全部已完成

### 核心 Agent 优化
- [x] State 统一（合并 state.py + state/models.py）
- [x] 代码结构重构（清理700+行死OOP代码）
- [x] 4个Agent Prompts增强（Few-shot + CoT 推理链路）
- [x] Orchestrator 节点增强（关键风险领域检测 + 策略选择 + 返回计算结果）
- [x] Followup 整改跟踪闭环（rectification_tracking 字段）
- [x] 容错和降级模块（fault_tolerant.py + @with_fault_tolerance 集成到所有Agent）
- [x] **Evaluator-Optimizer（Review Agent）**
      新增 review_agent.py，在 followup 后加 Review 循环。
- [x] **Parallelization（并行风险评估）**
      risk_agent.py 新增 parallel_risk_node，2个LLM并行评估后合并。
- [x] **Routing 增强（check_strategy）**
      按 check_strategy 参数路由 standard→单次评估 / comprehensive→并行评估。
- [x] **SimulateCollector 升级**
      注入 COSO 框架知识 + 风险信号设计指南。
- [x] **业务知识库补充（"两库两规"）**
      新增 RISK_CLAUSE_LIBRARY + INDUSTRY_REGULATION_LIBRARY。

### 数据库 & State 对齐
- [x] 数据库模型对齐新 State 字段（rectification_tracking / review_result / needs_revision / check_strategy / revision_count）
- [x] 修复 needs_revision 字段类型不匹配（JSON → Boolean）

### 工程化优化
- [x] 结构化日志系统（logger.py，所有 Agent 已从 print 迁移到 logger）
- [x] LLM 调用成本监控（CostCallbackHandler + 工作流输出成本摘要）
- [x] 提取配置参数（config.py，MAX_LLM_RETRIES / MAX_REVIEW_REVISIONS / 风险模式等）
- [x] 统一格式化函数（formatters.py，消除3个Agent中的重复代码）
- [x] 修复 interview_records 初始化类型不一致（Dict → List）
- [x] 修复环境变量污染问题（DeepSeek 不再覆盖 OPENAI_API_KEY）
- [x] 审批流程标注（approval.py 标记为"待集成到 LangGraph"）

---

## 📋 剩余待办

### P2 - 低优先级（可以选择性做）

- [ ] **Agent 质量评估体系**
      缺少衡量 Agent 质量的机制：
      - checklist 覆盖度评分
      - risk assessment 准确性
      - 报告质量评分
      需要一套自动化评估脚本

- [ ] **边界情况处理**
      - 未知/不支持的 business_type
      - 空数据（空清单、空回答）
      - LLM 彻底不合作时的兜底
      目前不够 robust

- [ ] **审批流程集成到 LangGraph**
      src/workflow/approval.py（A-B-C三级审批）独立存在，
      尚未接入 LangGraph 工作流。需要决定是否整合。

- [ ] **单元测试覆盖**
      为每个 Agent 写单元测试（Mock LLM）
      已有 test_optimization.py 覆盖基础功能

---

## Phase 3: 部署 & 渠道集成

- [ ] **GitHub 仓库创建 + 代码推送**
- [ ] **平台云服务器拉取 + 部署**
- [ ] **飞书应用配置 + 事件订阅**
- [ ] **钉钉渠道恢复（Stream模式）**

---

> 最后更新: 2026-05-18
