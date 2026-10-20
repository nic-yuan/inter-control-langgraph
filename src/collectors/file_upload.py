"""
文件上传与文本提取模块

支持 PDF、DOCX、XLSX、TXT 四种格式的上传与文本提取。
提取后的文本交由 src.llm 模块进行内控分析。

**依赖必须与 requirements.txt 对齐**：本模块原先使用 PyPDF2 解析 PDF，
而 requirements.txt 里锁的是 pdfplumber —— 结果 PDF 上传一律返回
「PyPDF2 未安装」。改库后务必同步维护 SUPPORTED_EXTS，
Web 端 `accept` 属性允许的格式，后端必须都能解析。
"""

# 后端实际支持的扩展名。Web 端 templates 里的 accept 属性必须与此一致，
# 否则会出现"能选文件、但点了没用"的假可用状态。
SUPPORTED_EXTS = (".txt", ".pdf", ".docx", ".xlsx", ".xls")

import os
import io
from typing import Dict, Optional, Tuple

from src.utils.logger import get_logger

logger = get_logger(__name__)


def extract_text(file_bytes: bytes, filename: str) -> Tuple[str, Optional[str]]:
    """从文件字节中提取纯文本。

    Args:
        file_bytes: 文件内容（bytes）
        filename: 原始文件名（用于判断扩展名）

    Returns:
        (extracted_text, error_message) — 成功时 error=None
    """
    ext = os.path.splitext(filename)[1].lower()

    if ext == ".txt":
        try:
            text = file_bytes.decode("utf-8")
        except UnicodeDecodeError:
            try:
                text = file_bytes.decode("gbk")
            except Exception:
                return "", f"无法解码文件 {filename}（尝试了 UTF-8 和 GBK）"
        return text, None

    if ext == ".pdf":
        # 用 pdfplumber：它是 requirements.txt 里锁定的 PDF 库（PyPDF2 未安装）
        try:
            import pdfplumber
        except ImportError:
            return "", "pdfplumber 未安装，请执行: pip install pdfplumber"
        try:
            pages = []
            with pdfplumber.open(io.BytesIO(file_bytes)) as pdf:
                for page in pdf.pages:
                    t = page.extract_text()
                    if t:
                        pages.append(t)
            if not any(p.strip() for p in pages):
                return "", f"PDF 文件 {filename} 未能提取到文本（可能是扫描件或图片版）"
            return "\n\n".join(pages), None
        except Exception as e:
            return "", f"PDF 解析失败 ({filename}): {e}"

    if ext == ".doc":
        # 旧版二进制 .doc 不是 zip 包，python-docx 打不开。
        # 与其抛一个看不懂的异常，不如直接告诉用户怎么办。
        return "", ("不支持旧版 .doc 二进制格式，请在 Word 中另存为 .docx 后重新上传"
                    f"（{filename}）")

    if ext == ".docx":
        try:
            from docx import Document
            doc = Document(io.BytesIO(file_bytes))
            paragraphs = [p.text for p in doc.paragraphs if p.text.strip()]
            if not paragraphs:
                return "", f"DOCX 文件 {filename} 似乎为空或纯图片"
            return "\n\n".join(paragraphs), None
        except ImportError:
            return "", "python-docx 未安装，请执行: pip install python-docx"
        except Exception as e:
            return "", f"DOCX 解析失败 ({filename}): {e}"

    if ext in (".xlsx", ".xls"):
        # 表格类材料（盘点表、对账表、合同台账）在实务中最常见，
        # 逐个工作表按行拼成文本，便于后续按材料类型分流。
        try:
            from openpyxl import load_workbook
        except ImportError:
            return "", "openpyxl 未安装，请执行: pip install openpyxl"
        try:
            wb = load_workbook(io.BytesIO(file_bytes), data_only=True, read_only=True)
            chunks = []
            for ws in wb.worksheets:
                rows = []
                for row in ws.iter_rows(values_only=True):
                    cells = [str(c).strip() for c in row if c is not None and str(c).strip()]
                    if cells:
                        rows.append(" | ".join(cells))
                if rows:
                    chunks.append(f"[工作表 {ws.title}]\n" + "\n".join(rows))
            wb.close()
            if not chunks:
                return "", f"表格文件 {filename} 未读到有效内容"
            return "\n\n".join(chunks), None
        except Exception as e:
            return "", f"表格解析失败 ({filename}): {e}"

    return "", f"不支持的文件格式：{ext}（支持 {' '.join(SUPPORTED_EXTS)}）"


def process_uploads(
    files: Dict[str, bytes],
) -> Dict[str, str]:
    """批量处理上传文件，返回 {文件名: 提取文本}。

    Args:
        files: {filename: file_bytes}

    Returns:
        {filename: extracted_text}
    """
    result = {}
    for name, data in files.items():
        text, err = extract_text(data, name)
        if err:
            logger.warning("文件 %s 提取失败: %s", name, err)
            result[name] = f"[提取失败] {err}"
        else:
            logger.info("文件 %s 提取成功，%d 字符", name, len(text))
            result[name] = text
    return result
