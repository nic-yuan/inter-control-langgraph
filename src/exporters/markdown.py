"""
Markdown导出器
"""

from typing import Dict, Any
from datetime import datetime


def export_to_markdown(data: Dict[str, Any]) -> str:
    """
    将检查报告数据导出为Markdown格式

    Args:
        data: 检查报告数据字典

    Returns:
        Markdown格式的字符串
    """
    business_mode = data.get('business_mode', '')
    business_type = data.get('business_type', '')
    check_id = data.get('id', '')
    created_at = data.get('created_at', datetime.now().isoformat())

    risk_level = data.get('risk_level', '待评估')
    risk_probability = data.get('risk_probability', 0)
    risk_exposure = data.get('risk_exposure', '')

    risk_icon = "🔴" if risk_level == "高" else "🟡" if risk_level == "中" else "🟢"

    interview_records = data.get('interview_records', [])
    document_summaries = data.get('document_summaries', [])
    risk_details = data.get('risk_details', [])
    # W0-R4 修复：v2 主链路用 remediation_measures，旧字段 rectification_measures
    # 仅作兼容读取，避免导出时整改措施恒为 0 项。
    rectification_measures = data.get('remediation_measures') or data.get('rectification_measures') or []

    md = f"""# {business_mode} {business_type} 内部控制合规检查报告

**报告编号:** {check_id[:8]}
**报告日期:** {created_at[:10]}
**业务模式:** {business_mode}
**业务类型:** {business_type}

---

## 1. 执行摘要

### 1.1 检查概述
本次合规检查覆盖{business_mode}的{business_type}业务，采用COSO内部控制框架（2013）五要素评估方法，结合中国企业内部控制规范体系进行系统性风险识别。

### 1.2 风险评估结论

**{risk_icon} 整体风险等级: {risk_level}**

| 评估维度 | 结果 |
|---------|------|
| 风险等级 | {risk_level} |
| 发生概率 | {risk_probability:.0%} |
| 风险敞口 | {risk_exposure} |
| 识别风险点 | {len(risk_details)}个 |
| 整改措施 | {len(rectification_measures)}项 |

---

## 2. 访谈记录摘要

"""

    if interview_records:
        for i, record in enumerate(interview_records[:5], 1):
            question = record.get('question', '')
            answer = record.get('answer', '')
            md += f"### 2.{i} {question}\n\n**回答:** {answer}\n\n---\n\n"
    else:
        md += "*暂无访谈记录*\n\n---\n\n"

    md += """## 3. 风险评估详情

"""

    if risk_details:
        for i, detail in enumerate(risk_details, 1):
            risk_point = detail.get('risk_point', detail.get('risk', '未知风险点'))
            coso_element = detail.get('coso_element', '')
            probability = detail.get('probability', '')
            impact = detail.get('impact', '')
            reasoning = detail.get('reasoning', '')

            md += f"""### 3.{i} {risk_point}

| 属性 | 值 |
|------|-----|
| COSO要素 | {coso_element} |
| 可能性 | {probability} |
| 影响程度 | {impact} |

{reasoning}

"""
    else:
        md += "*暂无风险评估详情*\n\n"

    md += """## 4. 整改措施建议

"""

    if rectification_measures:
        for i, measure in enumerate(rectification_measures, 1):
            measure_text = measure.get('measure', str(measure))
            action_type = measure.get('action_type', '')
            responsibility = measure.get('responsibility', '')
            timeline = measure.get('timeline', '')
            success_criteria = measure.get('success_criteria', '')

            md += f"""### 4.{i} {measure_text}

| 属性 | 内容 |
|------|------|
| 措施类型 | {action_type} |
| 责任部门 | {responsibility} |
| 完成时限 | {timeline} |
| 验收标准 | {success_criteria} |

"""
    else:
        md += "*暂无整改措施*\n\n"

    md += f"""---

## 5. 附录

### 5.1 收集的文件清单

"""
    if document_summaries:
        for i, doc in enumerate(document_summaries, 1):
            doc_name = doc.get('document', doc.get('doc_name', '未知文件'))
            summary = doc.get('summary', doc.get('content', '无摘要'))
            md += f"{i}. **{doc_name}**\n   - 摘要: {summary}\n"
    else:
        md += "*暂无收集文件*\n"

    md += f"""

### 5.2 方法论说明

本报告采用以下框架和方法：

1. **COSO内部控制框架（2013）**：控制环境、风险评估、控制活动、信息与沟通、监控五要素
2. **中国企业内部控制规范体系**：《企业内部控制基本规范》及配套应用指引
3. **Chain-of-Thought推理**：确保评估逻辑清晰可追溯

---

**报告生成时间:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}

"""

    return md
