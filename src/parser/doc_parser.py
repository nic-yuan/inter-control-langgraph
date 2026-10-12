"""
文档解析器 — 从上传的 PDF / Excel / Word / TXT 文件提取文本内容

支持格式：
  PDF   — pdfplumber 提取文本和表格
  Excel — openpyxl 提取表格数据
  Word  — python-docx 提取段落和表格
  TXT   — 直接读取
"""

import os
import io
from typing import Dict, Tuple, List


def parse_file(filename: str, file_data: bytes) -> Dict[str, str]:
    """
    解析上传文件，返回 {section_key: text_content} 的映射。

    会尝试智能匹配到输入材料的 13 个字段名。

    Returns:
        dict of {material_key or "raw_text": text}
    """
    ext = os.path.splitext(filename)[1].lower()
    text = ""

    if ext == ".pdf":
        text = _parse_pdf(file_data)
    elif ext in (".xlsx", ".xls"):
        text = _parse_excel(file_data)
    elif ext in (".docx", ".doc"):
        text = _parse_docx(file_data)
    elif ext in (".txt", ".md"):
        text = file_data.decode("utf-8", errors="replace")
    else:
        # 尝试当作文本读取
        try:
            text = file_data.decode("utf-8", errors="replace")
        except Exception:
            text = ""

    # 智能匹配到输入材料字段
    matches = _match_input_materials(filename, text)
    if not matches:
        matches = {"raw_text": text[:5000]}
    else:
        # 也保留原文
        matches["_raw_text"] = text[:5000]

    return matches


def _parse_pdf(file_data: bytes) -> str:
    """用 pdfplumber 提取 PDF 文本。"""
    try:
        import pdfplumber
        with pdfplumber.open(io.BytesIO(file_data)) as pdf:
            texts = []
            for i, page in enumerate(pdf.pages):
                page_text = page.extract_text() or ""
                texts.append(page_text)
                # 也提取表格
                tables = page.extract_tables()
                for table in tables:
                    for row in table:
                        cells = [str(c) if c else "" for c in row]
                        texts.append(" | ".join(cells))
            return "\n".join(texts)
    except ImportError:
        return _parse_pdf_fallback(file_data)
    except Exception as e:
        return f"[PDF解析失败: {e}]"


def _parse_pdf_fallback(file_data: bytes) -> str:
    """无 pdfplumber 时的简单 fallback。"""
    try:
        # 尝试提取流中的文本（非常粗糙）
        text = file_data.decode("latin-1", errors="replace")
        # 简单提取括号内的文本
        import re
        matches = re.findall(r"\(([^)]+)\)", text)
        return " ".join(matches[:200]) if matches else "[无法解析PDF，请安装 pdfplumber]"
    except Exception:
        return "[PDF解析失败]"


def _parse_excel(file_data: bytes) -> str:
    """用 openpyxl 提取 Excel 表格数据。"""
    try:
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(file_data), data_only=True)
        texts = []
        for sheet_name in wb.sheetnames:
            ws = wb[sheet_name]
            texts.append(f"## 工作表：{sheet_name}")
            for row in ws.iter_rows(values_only=True):
                cells = [str(c) if c is not None else "" for c in row]
                if any(c.strip() for c in cells):
                    texts.append(" | ".join(cells))
        return "\n".join(texts)
    except ImportError:
        return "[Excel解析需要 openpyxl]"
    except Exception as e:
        return f"[Excel解析失败: {e}]"


def _parse_docx(file_data: bytes) -> str:
    """用 python-docx 提取 Word 文档。"""
    try:
        from docx import Document
        doc = Document(io.BytesIO(file_data))
        texts = []
        for para in doc.paragraphs:
            if para.text.strip():
                texts.append(para.text)
        for table in doc.tables:
            for row in table.rows:
                cells = [cell.text.strip() for cell in row.cells]
                if any(cells):
                    texts.append(" | ".join(cells))
        return "\n".join(texts)
    except Exception as e:
        return f"[Word解析失败: {e}]"


# ------------------------------------------------------------------
# 智能匹配到输入材料字段
# ------------------------------------------------------------------

_MATERIAL_KEYWORDS: Dict[str, List[str]] = {
    "org_chart": ["组织架构", "部门职责", "组织结构", "org chart", "组织图"],
    "job_description": ["岗位说明", "权限指引", "职责分配", "岗位描述", "job description"],
    "policy_manual": ["制度汇编", "内控手册", "管理制度", "内部控制制度", "policy"],
    "business_process": ["业务流程", "流程图", "系统说明", "业务过程", "process flow"],
    "major_decision_rules": ["三重一大", "议事规则", "重大决策", "决策权限"],
    "contract_registry": ["合同台账", "供应商名录", "合同清单", "contract"],
    "asset_inventory": ["资产盘点", "盘点报告", "存货盘点", "inventory"],
    "budget_execution": ["预算执行", "预算完成", "budget"],
    "bank_reconciliation": ["银行对账", "余额调节", "bank reconciliation", "对账单"],
    "prior_ic_report": ["内控评价", "内控自评", "评价报告", "internal control report"],
    "audit_reports": ["审计报告", "管理建议", "audit report", "审计意见"],
    "board_minutes": ["董事会", "总办会", "会议纪要", "会议记录", "minutes"],
    "prior_defect_log": ["缺陷整改", "整改台账", "缺陷清单", "defect log"],
}


def _match_input_materials(filename: str, text: str) -> Dict[str, str]:
    """
    根据文件名和内容关键词，智能匹配到输入材料的 13 个字段。
    返回 {material_key: text} 映射。
    """
    combined = (filename + " " + text[:2000]).lower()
    matches = {}

    for key, keywords in _MATERIAL_KEYWORDS.items():
        for kw in keywords:
            if kw.lower() in combined:
                # 截取相关段落（关键词前后 500 字符）
                idx = text.lower().find(kw.lower())
                if idx >= 0:
                    start = max(0, idx - 100)
                    end = min(len(text), idx + 1000)
                    matches[key] = text[start:end].strip()
                else:
                    # 关键词只在文件名中，用全文前2000字
                    matches[key] = text[:2000].strip()
                break

    return matches
