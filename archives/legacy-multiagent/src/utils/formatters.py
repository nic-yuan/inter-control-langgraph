from typing import Any, Dict, List


def format_interview_records(records: Any) -> str:
    if isinstance(records, dict):
        return "\n".join([
            f"Q: {q}\nA: {a}"
            for q, a in records.items()
        ])
    elif isinstance(records, list):
        return "\n".join([
            f"Q{j+1}: {r.get('question', '')}\nA: {r.get('answer', '')}"
            for j, r in enumerate(records)
            if isinstance(r, dict)
        ])
    return str(records)


def format_collected_documents(documents: Any) -> str:
    if isinstance(documents, dict):
        return "\n".join([
            f"文件: {name}\n摘要: {content}"
            for name, content in documents.items()
        ])
    elif isinstance(documents, list):
        return "\n".join([
            f"文件{j+1}: {d.get('document', '')}\n摘要: {d.get('summary', d.get('content', ''))}"
            for j, d in enumerate(documents)
            if isinstance(d, dict)
        ])
    return str(documents)


def format_risk_details(details: Any) -> str:
    if not details:
        return "无详细风险点信息"

    if isinstance(details, list):
        lines = []
        for i, detail in enumerate(details, 1):
            if isinstance(detail, dict):
                risk_point = detail.get('risk_point', detail.get('risk', '未知风险点'))
                reasoning = detail.get('reasoning', '')
                coso_element = detail.get('coso_element', '')
                probability = detail.get('probability', '')
                impact = detail.get('impact', '')
                lines.append(f"{i}. {risk_point}")
                if coso_element:
                    lines.append(f"   COSO要素: {coso_element}")
                if probability:
                    lines.append(f"   可能性: {probability}")
                if impact:
                    lines.append(f"   影响: {impact}")
                if reasoning:
                    lines.append(f"   分析: {reasoning}")
            elif isinstance(detail, str):
                lines.append(f"{i}. {detail}")
        return "\n".join(lines)
    return str(details)


def format_risk_assessment(risk_assessment: Any) -> str:
    if not risk_assessment:
        return "未进行风险评估"

    lines = []
    lines.append(f"风险等级: {risk_assessment.get('risk_level', '未知')}")
    lines.append(f"发生概率: {risk_assessment.get('probability', 0)}")
    lines.append(f"风险敞口: {risk_assessment.get('exposure', '未知')}")
    lines.append(f"评估理由: {risk_assessment.get('reasoning', '无')}")

    details = risk_assessment.get('details', [])
    if details:
        lines.append("\n风险点详情:")
        if isinstance(details, list):
            for i, detail in enumerate(details, 1):
                if isinstance(detail, dict):
                    risk_point = detail.get('risk_point', detail.get('risk', '未知风险点'))
                    reasoning = detail.get('reasoning', '')
                    coso_element = detail.get('coso_element', '')
                    lines.append(f"{i}. {risk_point}")
                    if coso_element:
                        lines.append(f"   COSO要素: {coso_element}")
                    if reasoning:
                        lines.append(f"   分析: {reasoning}")
                elif isinstance(detail, str):
                    lines.append(f"{i}. {detail}")
        else:
            lines.append(str(details))

    return "\n".join(lines)


def format_rectification_measures(measures: Any) -> str:
    if not measures:
        return "无"

    if isinstance(measures, list) and len(measures) > 0:
        lines = []
        for i, measure in enumerate(measures, 1):
            if isinstance(measure, dict):
                measure_text = measure.get('measure', str(measure))
                target_risk = measure.get('target_risk', '')
                action_type = measure.get('action_type', '')
                timeline = measure.get('timeline', '')
                responsibility = measure.get('responsibility', '')

                lines.append(f"{i}. {measure_text}")
                if target_risk:
                    lines.append(f"   目标风险: {target_risk}")
                if action_type:
                    lines.append(f"   措施类型: {action_type}")
                if responsibility:
                    lines.append(f"   责任部门: {responsibility}")
                if timeline:
                    lines.append(f"   完成时限: {timeline}")
            elif isinstance(measure, str):
                lines.append(f"{i}. {measure}")

        return "\n".join(lines)

    return str(measures)
