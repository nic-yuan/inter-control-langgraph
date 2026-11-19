# 数据导出功能使用指南

> ⚠️ **本文档已过期（2026-11-19 标注）**：描述的 `src/utils/export.py` 与 `demo.py` 在现行代码中
> **不存在**。现行导出方式为：`GET /api/export/<case_id>?format=word|html`（Word 报告 / 打印用 HTML），
> 页面上的「导出 Word 报告」「打印 / PDF」按钮即调用它（打印时用浏览器"另存为 PDF"）。
> 服务端 PDF/Excel 导出尚未实现（见 BACKLOG）。本文仅作历史参考。

## 概述

数据导出模块负责将合规检查结果导出为不同格式，便于归档、分享和分析。

## 支持的导出格式

### 1. Excel格式 (.xlsx)

**特点**：
- 结构化展示，多个Sheet分别存放不同类型的数据
- 支持筛选、排序、图表分析
- 适合详细分析和数据处理

**生成的文件包含以下Sheet**：
- 基本信息：检查ID、业务类型、时间、整改状态
- 风险评估：风险等级、概率、敞口、风险点详情
- 访谈记录：访谈问题和回答
- 文件清单：文件名称和内容摘要
- 整改措施：具体整改建议
- 最终报告：完整检查报告

**使用方式**：
```python
from src.utils.export import export_to_excel

excel_path = export_to_excel(result_state, "data")
```

### 2. Markdown格式 (.md)

**特点**：
- 纯文本格式，体积小
- 适合快速浏览和版本控制
- 可直接转换为PDF、Word等格式
- Git友好，便于追踪变更

**使用方式**：
```python
from src.utils.export import export_to_markdown

md_path = export_to_markdown(result_state, "data")
```

### 3. JSON格式 (.json)

**特点**：
- 保留完整的数据结构
- 适合程序读取和处理
- 便于后续数据库导入

**使用方式**：
```python
from src.utils.export import export_to_json

json_path = export_to_json(result_state, "data")
```

### 4. 一键导出所有格式

**使用方式**：
```python
from src.utils.export import export_all_formats

results = export_all_formats(result_state, "data")
# 返回包含所有格式文件路径的字典
```

## 自动导出

在 `demo.py` 中，已集成自动导出功能：
- 检查完成后自动导出所有格式
- 文件保存在 `data/` 目录下
- 文件名格式：`{check_id}_{business_type}_{timestamp}.{format}`

## 生成的文件示例

运行演示后，会在 `data/` 目录下生成：

```
data/
├── DEMO_001_采购管理_20260517_090815.xlsx  (21.7 KB)
├── DEMO_001_采购管理_20260517_090816.md   (21.8 KB)
└── DEMO_001_采购管理_20260517_090816.json  (25.6 KB)
```

## 文件命名规则

- `check_id`: 检查任务ID
- `business_type`: 业务类型
- `timestamp`: 时间戳（格式：YYYYMMDD_HHMMSS）

## 导出内容

所有导出文件包含以下完整信息：

1. **基本信息**
   - 检查ID
   - 业务类型
   - 检查时间
   - 整改状态

2. **风险评估**
   - 风险等级（高/中/低）
   - 发生概率（0-1）
   - 风险敞口
   - 风险点详情

3. **访谈清单和记录**
   - 所有访谈问题
   - 每个问题的回答

4. **文件清单和摘要**
   - 需要收集的文件列表
   - 每个文件的内容摘要

5. **整改措施**
   - 所有具体的整改建议

6. **最终报告**
   - 完整的合规检查报告

## 注意事项

1. **目录权限**：确保程序有写入 `data/` 目录的权限
2. **磁盘空间**：大量导出时注意磁盘空间
3. **数据清理**：定期清理不需要的导出文件
4. **备份策略**：重要检查结果建议同时备份多个格式

## 后续扩展

计划中的扩展功能：
- [ ] 导出为PDF格式
- [ ] 导出为Word格式
- [ ] 支持数据库存储
- [ ] 批量导出功能
- [ ] 导出模板自定义
