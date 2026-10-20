# 合规检查系统 - 使用说明

## 🚀 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

### 2. 配置环境变量

复制 `.env.example` 为 `.env`，并填入你的 DeepSeek API Key：

```bash
cp .env.example .env
# 编辑 .env 文件
```

### 3. 运行系统

你有三种方式来使用系统：

#### 方式一：Web 界面（推荐）

```bash
streamlit run streamlit_app.py
```

然后在浏览器打开 http://localhost:8501

#### 方式二：命令行演示（模拟数据）

```bash
# 默认使用模拟数据
python demo.py

# 指定业务类型
python demo.py --business=供应商管理

# 使用 CLI 交互模式（需要手动输入访谈记录）
python demo.py --collector=cli
```

#### 方式三：交互式命令行

```bash
python src/main.py
```

---

## 📋 功能说明

### 多 Agent 协作流程

系统使用 LangGraph 构建，包含 6 个专业 Agent：

1. **协调 Agent** - 初始化检查流程
2. **清单生成 Agent** - 生成访谈清单和文件清单
3. **信息收集 Agent** - 收集访谈记录和文件摘要
4. **风险评估 Agent** - 评估风险等级和敞口
5. **整改建议 Agent** - 生成整改措施
6. **跟进 Agent** - 生成最终报告

### 信息收集方式

系统支持两种信息收集方式：

1. **Simulate（模拟模式）** - 使用 LLM 自动生成模拟数据，用于快速演示
2. **CLI（交互模式）** - 通过命令行手动输入真实的访谈记录

### 数据持久化

- 检查结果自动保存到 SQLite 数据库（`data/compliance_check.db`）
- 同时导出为 Excel、Markdown 和 JSON 格式（`data/` 目录）

---

## 🌐 Web 界面使用

启动 Web 界面后，你可以：

1. **首页** - 选择新建检查或查看历史
2. **新建检查** - 填写业务信息，启动合规检查
3. **历史记录** - 查看所有过往的检查记录，支持筛选
4. **检查详情** - 查看完整的检查报告，包括风险评估、访谈记录、整改措施等

---

## 🏗️ 项目结构

```
.
├── src/
│   ├── agents/              # Agent 实现
│   │   ├── orchestrator.py
│   │   ├── checklist_agent.py
│   │   ├── collection_agent.py
│   │   ├── risk_agent.py
│   │   ├── rectification_agent.py
│   │   └── followup_agent.py
│   ├── collectors/          # 信息收集器（新增）
│   │   ├── base.py          # 基类
│   │   ├── simulate.py      # 模拟收集器
│   │   ├── cli.py           # CLI 收集器
│   │   └── registry.py      # 收集器注册
│   ├── database/            # 数据库模块（新增）
│   │   ├── __init__.py
│   │   ├── database.py      # 数据库连接
│   │   ├── models.py        # ORM 模型
│   │   └── crud.py          # CRUD 操作
│   ├── graph/               # LangGraph 工作流
│   │   └── workflow.py
│   ├── utils/               # 工具函数
│   │   ├── export.py        # 数据导出
│   │   └── llm.py           # LLM 封装
│   └── state.py             # 状态定义
├── data/                    # 数据目录
│   └── compliance_check.db  # SQLite 数据库
├── streamlit_app.py         # Web 界面（新增）
├── demo.py                  # 演示脚本
├── requirements.txt         # 依赖列表
└── .env                     # 环境变量
```

---

## 📊 技术栈

- **LangGraph** - 多 Agent 工作流框架
- **LangChain** - LLM 应用开发框架
- **Streamlit** - Web 应用框架
- **SQLAlchemy** - ORM 数据库框架
- **SQLite** - 轻量级数据库
- **DeepSeek** - LLM 服务

---

## 🎯 下一步改进

根据你的需求，可以进一步：

1. 添加 Web 收集器 - 在 Streamlit 界面上直接输入访谈记录
2. 钉钉机器人集成 - 通过钉钉进行交互和通知
3. 审批流程集成 - 实现完整的 A→B→C 三级审批
4. 更多业务模式 - 扩展支持更多的业务类型
5. 用户权限管理 - 添加用户认证和权限控制

---

## 💡 提示

- 首次运行会自动创建数据库和表
- 检查结果会自动保存到数据库和文件
- 使用 `--help` 查看命令行选项
