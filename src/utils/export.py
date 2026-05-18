"""
数据导出工具模块

LangGraph学习：
- 这个模块负责将检查结果导出为不同格式
- 支持Excel和Markdown两种格式
- 便于数据归档和分享
"""

import os
import json
from datetime import datetime
from typing import Dict, Optional

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font, Alignment, PatternFill, Border, Side


def export_to_excel(state: Dict, output_dir: str = "data") -> str:
    """
    导出检查结果到Excel文件
    
    参数：
    - state: 检查结果的State
    - output_dir: 输出目录
    
    返回：
    - 生成的Excel文件路径
    """
    print("\n" + "="*50)
    print("数据导出 - Excel格式")
    print("="*50)
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 生成文件名
    check_id = state.get("check_id", "UNKNOWN")
    business_type = state.get("business_type", "未知")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{check_id}_{business_type}_{timestamp}.xlsx"
    filepath = os.path.join(output_dir, filename)
    
    print(f"正在生成Excel文件: {filename}")
    
    # 创建工作簿
    wb = Workbook()
    
    # 定义样式
    header_font = Font(bold=True, color="FFFFFF", size=12)
    header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
    header_alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    cell_alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    thin_border = Border(
        left=Side(style='thin'),
        right=Side(style='thin'),
        top=Side(style='thin'),
        bottom=Side(style='thin')
    )
    
    # Sheet 1: 基本信息
    ws1 = wb.active
    ws1.title = "基本信息"
    
    basic_info = [
        ["检查项目", "内容"],
        ["检查ID", state.get("check_id", "")],
        ["业务类型", state.get("business_type", "")],
        ["检查时间", datetime.now().strftime("%Y-%m-%d %H:%M:%S")],
        ["整改状态", state.get("rectification_status", "")],
    ]
    
    for row_idx, (key, value) in enumerate(basic_info, 1):
        ws1.cell(row=row_idx, column=1, value=key)
        ws1.cell(row=row_idx, column=2, value=value)
        
        # 设置样式
        if row_idx == 1:
            ws1.cell(row=row_idx, column=1).font = header_font
            ws1.cell(row=row_idx, column=1).fill = header_fill
            ws1.cell(row=row_idx, column=2).font = header_font
            ws1.cell(row=row_idx, column=2).fill = header_fill
    
    ws1.column_dimensions['A'].width = 15
    ws1.column_dimensions['B'].width = 50
    
    # Sheet 2: 风险评估结果
    ws2 = wb.create_sheet("风险评估")
    
    risk_assessment = state.get("risk_assessment")
    if risk_assessment:
        risk_data = [
            ["风险评估项目", "内容"],
            ["风险等级", risk_assessment.get("risk_level", "")],
            ["发生概率", risk_assessment.get("probability", "")],
            ["风险敞口", risk_assessment.get("exposure", "")],
            ["评估理由", risk_assessment.get("reasoning", "")],
        ]
        
        for row_idx, (key, value) in enumerate(risk_data, 1):
            cell1 = ws2.cell(row=row_idx, column=1, value=key)
            cell2 = ws2.cell(row=row_idx, column=2, value=value)
            
            if row_idx == 1:
                cell1.font = header_font
                cell1.fill = header_fill
                cell2.font = header_font
                cell2.fill = header_fill
        
        # 风险点详情
        ws2.cell(row=7, column=1, value="风险点详情")
        ws2.cell(row=7, column=1).font = header_font
        ws2.cell(row=7, column=1).fill = header_fill
        
        risk_details = risk_assessment.get("details", [])
        for idx, detail in enumerate(risk_details, 1):
            detail_text = detail if isinstance(detail, str) else str(detail)
            ws2.cell(row=7+idx, column=1, value=f"风险点 {idx}")
            ws2.cell(row=7+idx, column=2, value=detail_text)
    
    ws2.column_dimensions['A'].width = 15
    ws2.column_dimensions['B'].width = 80
    
    # Sheet 3: 访谈清单和记录
    ws3 = wb.create_sheet("访谈记录")
    
    ws3.cell(row=1, column=1, value="访谈清单")
    ws3.cell(row=1, column=1).font = header_font
    ws3.cell(row=1, column=1).fill = header_fill
    
    interview_checklist = state.get("interview_checklist", [])
    for idx, question in enumerate(interview_checklist, 1):
        ws3.cell(row=1+idx, column=1, value=f"问题 {idx}")
        ws3.cell(row=1+idx, column=2, value=question)
    
    start_row = len(interview_checklist) + 3
    ws3.cell(row=start_row, column=1, value="访谈记录")
    ws3.cell(row=start_row, column=1).font = header_font
    ws3.cell(row=start_row, column=1).fill = header_fill
    
    interview_records = state.get("interview_records", {})
    record_row = start_row + 1
    for question, answer in interview_records.items():
        ws3.cell(row=record_row, column=1, value=question)
        ws3.cell(row=record_row, column=2, value=answer)
        ws3.cell(row=record_row, column=1).alignment = cell_alignment
        ws3.cell(row=record_row, column=2).alignment = cell_alignment
        record_row += 1
    
    ws3.column_dimensions['A'].width = 50
    ws3.column_dimensions['B'].width = 50
    
    # Sheet 4: 文件清单和摘要
    ws4 = wb.create_sheet("文件清单")
    
    ws4.cell(row=1, column=1, value="文件名")
    ws4.cell(row=1, column=1).font = header_font
    ws4.cell(row=1, column=1).fill = header_fill
    ws4.cell(row=1, column=2, value="内容摘要")
    ws4.cell(row=1, column=2).font = header_font
    ws4.cell(row=1, column=2).fill = header_fill
    
    document_checklist = state.get("document_checklist", [])
    for idx, doc in enumerate(document_checklist, 1):
        ws4.cell(row=1+idx, column=1, value=doc)
        ws4.cell(row=1+idx, column=1).alignment = cell_alignment
    
    start_row = len(document_checklist) + 3
    ws4.cell(row=start_row, column=1, value="文件摘要")
    ws4.cell(row=start_row, column=1).font = header_font
    ws4.cell(row=start_row, column=1).fill = header_fill
    
    collected_documents = state.get("collected_documents", {})
    doc_row = start_row + 1
    for doc_name, summary in collected_documents.items():
        ws4.cell(row=doc_row, column=1, value=doc_name)
        ws4.cell(row=doc_row, column=2, value=summary)
        ws4.cell(row=doc_row, column=1).alignment = cell_alignment
        ws4.cell(row=doc_row, column=2).alignment = cell_alignment
        doc_row += 1
    
    ws4.column_dimensions['A'].width = 40
    ws4.column_dimensions['B'].width = 60
    
    # Sheet 5: 整改措施
    ws5 = wb.create_sheet("整改措施")
    
    ws5.cell(row=1, column=1, value="序号")
    ws5.cell(row=1, column=1).font = header_font
    ws5.cell(row=1, column=1).fill = header_fill
    ws5.cell(row=1, column=2, value="整改措施")
    ws5.cell(row=1, column=2).font = header_font
    ws5.cell(row=1, column=2).fill = header_fill
    
    rectification_measures = state.get("rectification_measures", [])
    for idx, measure in enumerate(rectification_measures, 1):
        ws5.cell(row=1+idx, column=1, value=idx)
        measure_text = measure if isinstance(measure, str) else str(measure)
        ws5.cell(row=1+idx, column=2, value=measure_text)
        ws5.cell(row=1+idx, column=2).alignment = cell_alignment
    
    ws5.column_dimensions['A'].width = 10
    ws5.column_dimensions['B'].width = 80
    
    # Sheet 6: 最终报告
    ws6 = wb.create_sheet("最终报告")
    
    ws6.cell(row=1, column=1, value="最终报告")
    ws6.cell(row=1, column=1).font = header_font
    ws6.cell(row=1, column=1).fill = header_fill
    
    final_report = state.get("final_report", "")
    ws6.cell(row=2, column=1, value=final_report)
    ws6.cell(row=2, column=1).alignment = cell_alignment
    
    ws6.column_dimensions['A'].width = 100
    
    # 保存文件
    wb.save(filepath)
    
    print(f"Excel文件已生成: {filepath}")
    print(f"文件大小: {os.path.getsize(filepath)} 字节")
    
    return filepath


def export_to_markdown(state: Dict, output_dir: str = "data") -> str:
    """
    导出检查结果到Markdown文件
    
    参数：
    - state: 检查结果的State
    - output_dir: 输出目录
    
    返回：
    - 生成的Markdown文件路径
    """
    print("\n" + "="*50)
    print("数据导出 - Markdown格式")
    print("="*50)
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 生成文件名
    check_id = state.get("check_id", "UNKNOWN")
    business_type = state.get("business_type", "未知")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{check_id}_{business_type}_{timestamp}.md"
    filepath = os.path.join(output_dir, filename)
    
    print(f"正在生成Markdown文件: {filename}")
    
    # 构建Markdown内容
    md_content = []
    
    # 标题
    md_content.append(f"# 合规检查报告\n")
    md_content.append(f"**报告编号**: {state.get('check_id', '')}\n")
    md_content.append(f"**业务类型**: {state.get('business_type', '')}\n")
    md_content.append(f"**检查时间**: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    md_content.append(f"**整改状态**: {state.get('rectification_status', '')}\n")
    md_content.append("\n---\n\n")
    
    # 1. 风险评估
    md_content.append("## 1. 风险评估结果\n\n")
    
    risk_assessment = state.get("risk_assessment")
    if risk_assessment:
        md_content.append(f"- **风险等级**: {risk_assessment.get('risk_level', '')}\n")
        md_content.append(f"- **发生概率**: {risk_assessment.get('probability', '')}\n")
        md_content.append(f"- **风险敞口**: {risk_assessment.get('exposure', '')}\n")
        md_content.append(f"- **评估理由**: {risk_assessment.get('reasoning', '')}\n")
        
        md_content.append("\n### 1.1 风险点详情\n\n")
        risk_details = risk_assessment.get("details", [])
        for idx, detail in enumerate(risk_details, 1):
            detail_text = detail if isinstance(detail, str) else str(detail)
            md_content.append(f"{idx}. {detail_text}\n")
    else:
        md_content.append("未进行风险评估\n")
    
    md_content.append("\n---\n\n")
    
    # 2. 访谈清单
    md_content.append("## 2. 访谈清单\n\n")
    
    interview_checklist = state.get("interview_checklist", [])
    for idx, question in enumerate(interview_checklist, 1):
        md_content.append(f"{idx}. {question}\n")
    
    md_content.append("\n---\n\n")
    
    # 3. 访谈记录
    md_content.append("## 3. 访谈记录\n\n")
    
    interview_records = state.get("interview_records", {})
    for idx, (question, answer) in enumerate(interview_records.items(), 1):
        md_content.append(f"### Q{idx}: {question}\n\n")
        md_content.append(f"**A**: {answer}\n\n")
    
    md_content.append("\n---\n\n")
    
    # 4. 文件清单
    md_content.append("## 4. 文件清单\n\n")
    
    document_checklist = state.get("document_checklist", [])
    for idx, doc in enumerate(document_checklist, 1):
        md_content.append(f"{idx}. {doc}\n")
    
    md_content.append("\n---\n\n")
    
    # 5. 整改措施
    md_content.append("## 5. 整改措施\n\n")
    
    rectification_measures = state.get("rectification_measures", [])
    for idx, measure in enumerate(rectification_measures, 1):
        measure_text = measure if isinstance(measure, str) else str(measure)
        md_content.append(f"{idx}. {measure_text}\n")
    
    md_content.append("\n---\n\n")
    
    # 6. 最终报告
    md_content.append("## 6. 最终报告\n\n")
    
    final_report = state.get("final_report", "")
    md_content.append(final_report)
    
    # 写入文件
    with open(filepath, 'w', encoding='utf-8') as f:
        f.writelines(md_content)
    
    print(f"Markdown文件已生成: {filepath}")
    print(f"文件大小: {os.path.getsize(filepath)} 字节")
    
    return filepath


def export_to_json(state: Dict, output_dir: str = "data") -> str:
    """
    导出检查结果到JSON文件（方便后续处理）
    
    参数：
    - state: 检查结果的State
    - output_dir: 输出目录
    
    返回：
    - 生成的JSON文件路径
    """
    print("\n" + "="*50)
    print("数据导出 - JSON格式")
    print("="*50)
    
    # 确保输出目录存在
    os.makedirs(output_dir, exist_ok=True)
    
    # 生成文件名
    check_id = state.get("check_id", "UNKNOWN")
    business_type = state.get("business_type", "未知")
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{check_id}_{business_type}_{timestamp}.json"
    filepath = os.path.join(output_dir, filename)
    
    print(f"正在生成JSON文件: {filename}")
    
    # 序列化State（处理一些特殊类型）
    state_json = {}
    for key, value in state.items():
        if isinstance(value, (str, int, float, bool, type(None))):
            state_json[key] = value
        elif isinstance(value, (list, dict)):
            state_json[key] = value
        else:
            # 其他类型转为字符串
            state_json[key] = str(value)
    
    # 写入文件
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(state_json, f, ensure_ascii=False, indent=2)
    
    print(f"JSON文件已生成: {filepath}")
    print(f"文件大小: {os.path.getsize(filepath)} 字节")
    
    return filepath


def export_all_formats(state: Dict, output_dir: str = "data") -> Dict[str, str]:
    """
    导出所有格式的文件
    
    参数：
    - state: 检查结果的State
    - output_dir: 输出目录
    
    返回：
    - 包含所有格式文件路径的字典
    """
    print("\n" + "="*60)
    print("开始导出数据（所有格式）")
    print("="*60)
    
    results = {}
    
    try:
        results['excel'] = export_to_excel(state, output_dir)
    except Exception as e:
        print(f"[ERROR] Excel导出失败: {e}")
        results['excel'] = None
    
    try:
        results['markdown'] = export_to_markdown(state, output_dir)
    except Exception as e:
        print(f"[ERROR] Markdown导出失败: {e}")
        results['markdown'] = None
    
    try:
        results['json'] = export_to_json(state, output_dir)
    except Exception as e:
        print(f"[ERROR] JSON导出失败: {e}")
        results['json'] = None
    
    print("\n" + "="*60)
    print("数据导出完成！")
    print("="*60)
    print(f"Excel: {results.get('excel', '失败')}")
    print(f"Markdown: {results.get('markdown', '失败')}")
    print(f"JSON: {results.get('json', '失败')}")
    
    return results
