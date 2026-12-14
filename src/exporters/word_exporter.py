"""
Word 报告导出 — python-docx 生成格式化 .docx

导出 12 类输出文档为一份完整的内控专项检查报告 Word 文件。
"""

import io
from typing import Dict, Any, List, Optional

from docx import Document
from docx.shared import Pt, Inches, Cm, RGBColor
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.enum.table import WD_TABLE_ALIGNMENT


_DOC_TITLES = {
    "scope": "一、检查方案",
    "rcm": "二、风险控制矩阵（RCM）",
    "walkthrough": "三、穿行测试底稿",
    "sampling": "四、抽样测试记录",
    "defect_table": "五、缺陷认定表",
    "remediation": "六、整改建议书",
    "verification": "七、整改验证报告",
    "report": "八、专项检查报告",
    "mgmt_response": "九、管理层回复",
    "tracker": "十、整改跟踪台账",
    "ic_system": "十一、内控制度（从零建设）",
    "policy": "十二、政策雷达",
    "dashboard": "十三、内控量化看板",
    # 注：`quality`（产出质量评分）是对外交付物的自检结果，属内部工作底稿，
    #     不进客户版 Word；需要时走 scripts/deliver.py package。
}


def export_to_word(
    docs: Dict[str, str],
    summary: Dict[str, Any],
    company: str = "",
    *,
    include_cover: bool = True,
    titles: Optional[Dict[str, str]] = None,
    interview_guide: Optional[str] = None,
) -> bytes:
    """
    将 12 类输出文档导出为一份 .docx 文件。

    Args:
        docs: {doc_key: markdown_text}
        summary: 检查摘要 (findings, major, important, general, effectiveness)
        company: 公司名称
        include_cover: 是否生成整份报告的封面（标题/公司/摘要表）。默认 True，
            保持既有"整份报告导出"行为不变；单篇文档导出传 False，避免把
            整份报告的摘要与公司名带进单篇文件（W3-B 单篇导出）。
        titles: 可选的 {doc_key: 章节标题} 覆盖，同时决定渲染哪些章节及其顺序。
            默认 None = 使用内置 13 章标题（整份报告）；单篇导出用它只渲染
            指定一篇，并支持内置映射里没有的产出物（如 quality 质量评分）。
        interview_guide: 可选的《内控访谈作业指导》全文（附录）。仅整份报告
            且传了内容时才追加，单篇导出不受影响。

    Returns:
        .docx 文件 bytes
    """
    doc = Document()

    # 全局样式
    style = doc.styles["Normal"]
    style.font.name = "宋体"
    style.font.size = Pt(11)
    style.paragraph_format.line_spacing = 1.5
    style.paragraph_format.space_after = Pt(4)

    # 封面（整份报告才需要；单篇导出跳过，防止 summary 污染）
    if include_cover:
        _add_cover(doc, summary, company)

    # 逐章导出
    first_section = True
    for key, title in (titles or _DOC_TITLES).items():
        content = docs.get(key, "")
        if not content or content == "（未生成）":
            continue
        # 整份报告：每章前分页（封面之后必须换页，行为与既有版本一致）；
        # 单篇导出（include_cover=False）：首篇前不分页，避免文件开头多一张空白页。
        if include_cover or not first_section:
            doc.add_page_break()
        first_section = False
        h = doc.add_heading(title, level=1)
        h.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _add_markdown_content(doc, content)

    # 附录：内控访谈作业指导（只跟整份报告走，单篇导出不加）
    if include_cover and interview_guide and interview_guide.strip():
        doc.add_page_break()
        heading = doc.add_heading("附录：内控访谈作业指导", level=1)
        heading.alignment = WD_ALIGN_PARAGRAPH.LEFT
        lead = doc.add_paragraph("访谈不是结论来源，是线索来源。以下为访谈作业的统一口径，供现场执行与底稿引用。")
        lead.runs[0].font.size = Pt(10)
        for line in interview_guide.strip().splitlines():
            text = line.rstrip()
            if not text:
                continue
            para = doc.add_paragraph()
            run = para.add_run(text)
            run.font.name = "宋体"
            run.font.size = Pt(9.5)
            para.paragraph_format.space_after = Pt(2)
            para.paragraph_format.line_spacing = 1.25

    buf = io.BytesIO()
    doc.save(buf)
    buf.seek(0)
    return buf.getvalue()


def _add_cover(doc: Document, summary: Dict[str, Any], company: str):
    """添加封面页。"""
    for _ in range(4):
        doc.add_paragraph("")

    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = p.add_run("内部控制专项检查报告")
    run.font.size = Pt(26)
    run.font.bold = True
    run.font.color.rgb = RGBColor(0x0C, 0x44, 0x7C)

    p2 = doc.add_paragraph()
    p2.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r2 = p2.add_run(f"（{company or '标的公司'}）")
    r2.font.size = Pt(16)
    r2.font.color.rgb = RGBColor(0x44, 0x44, 0x44)

    for _ in range(2):
        doc.add_paragraph("")

    # 摘要信息表
    table = doc.add_table(rows=5, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    cells = [
        ("被检查单位", company or "标的公司"),
        ("检查发现总数", str(summary.get("findings", 0))),
        ("重大缺陷", f'{summary.get("major", 0)} 项'),
        ("重要缺陷", f'{summary.get("important", 0)} 项'),
        ("内控有效性结论", summary.get("effectiveness", "未评级")),
    ]
    for i, (label, value) in enumerate(cells):
        table.cell(i, 0).text = label
        table.cell(i, 1).text = value
        # 加粗标签列
        for p in table.cell(i, 0).paragraphs:
            for r in p.runs:
                r.font.bold = True

    for _ in range(3):
        doc.add_paragraph("")

    p3 = doc.add_paragraph()
    p3.alignment = WD_ALIGN_PARAGRAPH.CENTER
    from datetime import datetime
    r3 = p3.add_run(datetime.now().strftime("出具日期：%Y年%m月%d日"))
    r3.font.size = Pt(12)


def _add_markdown_content(doc: Document, md_text: str):
    """
    将 Markdown 文本按行解析为 Word 段落/表格。
    支持：标题(##/###)、表格(|...|)、列表(-/•)、普通段落。
    """
    lines = md_text.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].rstrip()

        # 跳过空行
        if not line.strip():
            i += 1
            continue

        # 标题
        if line.startswith("###"):
            h = doc.add_heading(line.lstrip("#").strip(), level=3)
            i += 1
            continue
        if line.startswith("##"):
            h = doc.add_heading(line.lstrip("#").strip(), level=2)
            i += 1
            continue
        if line.startswith("#"):
            h = doc.add_heading(line.lstrip("#").strip(), level=1)
            i += 1
            continue

        # 表格 (| col1 | col2 |)
        if line.startswith("|") and "|" in line[1:]:
            table_lines = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                table_lines.append(lines[i].strip())
                i += 1
            _add_table(doc, table_lines)
            continue

        # 列表项
        if line.startswith("- ") or line.startswith("• "):
            text = line.lstrip("-•").strip()
            p = doc.add_paragraph(text, style="List Bullet")
            i += 1
            continue

        # 数字列表
        stripped = line.lstrip()
        if len(stripped) > 2 and stripped[0].isdigit() and stripped[1] in ".、）":
            p = doc.add_paragraph(stripped, style="List Number")
            i += 1
            continue

        # 普通段落
        p = doc.add_paragraph(line)
        i += 1


def _add_table(doc: Document, table_lines: List[str]):
    """从 Markdown 表格行创建 Word 表格。"""
    if len(table_lines) < 2:
        for line in table_lines:
            doc.add_paragraph(line)
        return

    def parse_row(row_str: str) -> List[str]:
        parts = row_str.strip().strip("|").split("|")
        return [p.strip() for p in parts]

    # 第一行=表头，第二行=分隔线（跳过），其余=数据
    header = parse_row(table_lines[0])
    data_rows = [parse_row(l) for l in table_lines[2:] if l.strip()]

    num_cols = len(header)
    table = doc.add_table(rows=1 + len(data_rows), cols=num_cols)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    # 表头
    for j, h in enumerate(header):
        if j < num_cols:
            cell = table.cell(0, j)
            cell.text = h
            for p in cell.paragraphs:
                for r in p.runs:
                    r.font.bold = True
                    r.font.size = Pt(10)
                    r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
            # 背景色
            from docx.oxml.ns import nsdecls
            from docx.oxml import parse_xml
            shading = parse_xml(f'<w:shd {nsdecls("w")} w:fill="0C447C" w:val="clear"/>')
            cell._tc.get_or_add_tcPr().append(shading)

    # 数据行
    for i, row in enumerate(data_rows):
        for j, val in enumerate(row):
            if j < num_cols:
                cell = table.cell(i + 1, j)
                cell.text = val
                for p in cell.paragraphs:
                    for r in p.runs:
                        r.font.size = Pt(10)
