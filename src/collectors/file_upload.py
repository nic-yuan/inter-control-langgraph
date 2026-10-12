"""
文件上传与文本提取模块

支持 PDF、DOCX、TXT 三种格式的上传与文本提取。
提取后的文本交由 src.llm 模块进行内控分析。
"""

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
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(file_bytes))
            pages = []
            for page in reader.pages:
                t = page.extract_text()
                if t:
                    pages.append(t)
            if not pages:
                return "", f"PDF 文件 {filename} 无法提取文本（可能是扫描件或图片）"
            return "\n\n".join(pages), None
        except ImportError:
            return "", "PyPDF2 未安装，请执行: pip install PyPDF2"
        except Exception as e:
            return "", f"PDF 解析失败 ({filename}): {e}"

    if ext in (".docx", ".doc"):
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

    return "", f"不支持的文件格式：{ext}（支持 .txt .pdf .docx）"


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
