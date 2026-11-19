"""单篇文档导出助手（W3-B）—— Markdown 文本 / 单篇 Word。

背景
----
W3 结果区支持"按篇复制 / 下载 .md / 下载 Word"。整份 Word 由
``src/exporters/word_exporter.export_to_word`` 渲染；单篇导出需要先解决两个
问题，本模块只负责做桥接，不复制任何 Markdown→Word 渲染逻辑：

1. **封面污染**：``export_to_word`` 默认会加整份报告封面（标题/公司/缺陷摘要
   表）。单篇下载时这些信息属于"别的文档"，会让人误以为单篇文件也代表整份
   报告 —— 因此单篇导出走 ``include_cover=False``。
2. **标题与章节范围**：内置章节映射只覆盖 13 篇报告类产出物，且标题带
   "一、二、…"序号；而结果区有 14 篇（多一篇 ``quality`` 质量评分，
   属内部工作底稿）。单篇导出用 ``titles={key: 标题}`` 只渲染一篇并显式给出
   标题，不依赖内置映射。

对外接口（与 web 端 ``/api/export/<case_id>/doc/<key>`` 对接）
--------------------------------------------------------------
- ``DOC_TITLES``：14 个 doc key → 中文标题（顺序固定，与 specialist_web 的
  ``const DOCS`` 完全一致）。
- ``list_docs(docs)``：列出 14 篇的可用性与字数，未生成不抛错。
- ``single_doc_markdown(docs, key)``：取单篇 Markdown；非法 key / 未生成抛
  ``KeyError``（调用方转 404）。
- ``single_doc_filename(case_id, key, ext)``：安全文件名（中文标题 + case_id
  前 8 位 + 扩展名）。
- ``export_single_doc_word(docs, key, summary, company)``：单篇 .docx bytes；
  复用 ``export_to_word``；python-docx 缺失时抛 ``ImportError``。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional

# 14 篇产出物：key -> 中文标题。顺序 = 页面 ``DOC_GROUPS`` 的扁平平铺顺序
# （web 端导航按"方案与底稿 / 结论与整改 / 声明与跟踪 / 量化与质量"分组，
# 组内顺序即此顺序），固定不变。修改这里必须同步 specialist_web.py 的
# DOC_GROUPS（有测试做 key/标题对齐校验）。
DOC_TITLES: Dict[str, str] = {
    "scope": "检查方案",
    "rcm": "风险控制矩阵",
    "walkthrough": "穿行测试",
    "sampling": "抽样记录",
    "defect_table": "缺陷认定表",
    "remediation": "整改建议书",
    "verification": "验证报告",
    "report": "检查报告",
    "mgmt_response": "管理层回复",
    "tracker": "整改跟踪台账",
    "policy": "政策雷达",
    "ic_system": "内控制度",
    "dashboard": "量化看板",
    "quality": "质量评分",
}

# 固定顺序（tuple 元组，避免调用方误改 DOC_TITLES 影响遍历顺序）
DOC_ORDER = tuple(DOC_TITLES)

# 与生成结果里的占位符保持一致：这些内容视为"未生成"
_EMPTY_MARKERS = frozenset({"", "（未生成）", "未生成", "(未生成)"})

# 文件名里禁止出现的字符：路径分隔符 + Windows 非法字符 + 控制字符
_UNSAFE_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|\r\n\t\x00-\x1f]')
_MULTI_UNDERSCORE = re.compile(r"_+")
_CASE_TOKEN_CHARS = re.compile(r"[^0-9A-Za-z_-]")
_EXT_CHARS = re.compile(r"[^0-9a-z]")


# ---------------------------------------------------------------------------
# 内部工具
# ---------------------------------------------------------------------------

def _normalize_docs(docs: Any) -> Dict[str, Any]:
    """容忍 None/非 dict 的 docs（页面未生成任何产出物时也可能调到这里）。"""
    return docs if isinstance(docs, dict) else {}


def _content_text(docs: Any, key: str) -> str:
    """取某篇正文并归一为 str；缺失/None 返回空串。"""
    content = _normalize_docs(docs).get(key)
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return str(content)


def _is_available(content: str) -> bool:
    return content.strip() not in _EMPTY_MARKERS


def _safe_filename_part(text: Any, fallback: str = "unknown") -> str:
    """把任意文本变成安全的文件名片段（去掉分隔符/非法字符）。"""
    safe = _UNSAFE_FILENAME_CHARS.sub("_", str(text or ""))
    safe = _MULTI_UNDERSCORE.sub("_", safe)
    safe = safe.strip(" ._-")
    return safe or fallback


def _safe_case_token(case_id: Any) -> str:
    """case_id 前 8 位的安全形式：只留字母数字/下划线/连字符，去掉路径成分。"""
    token = _CASE_TOKEN_CHARS.sub("_", str(case_id or ""))
    token = _MULTI_UNDERSCORE.sub("_", token).strip(" ._-")
    return (token or "unknown")[:8]


def _safe_ext(ext: Any) -> str:
    """扩展名归一：去点、小写、只留字母数字；非法/空则回落 ``bin``。"""
    cleaned = _EXT_CHARS.sub("", str(ext or "").strip().lstrip(".").lower())
    return cleaned or "bin"


# ---------------------------------------------------------------------------
# 公开接口
# ---------------------------------------------------------------------------

def list_docs(docs: Optional[Dict[str, str]]) -> List[Dict[str, Any]]:
    """按固定顺序列出 14 篇产出物的可用性与字数。

    Args:
        docs: ``{doc_key: markdown_text}``；可以是 None / 缺项 / 含空内容，
            本函数**不抛错**（页面刷新时 docs 可能尚未生成）。

    Returns:
        ``[{"key": str, "title": str, "available": bool, "chars": int}, ...]``
        顺序恒为 ``DOC_ORDER``；未生成时 ``available=False, chars=0``。
    """
    result: List[Dict[str, Any]] = []
    for key in DOC_ORDER:
        content = _content_text(docs, key)
        available = _is_available(content)
        result.append({
            "key": key,
            "title": DOC_TITLES[key],
            "available": available,
            "chars": len(content) if available else 0,
        })
    return result


def single_doc_markdown(docs: Optional[Dict[str, str]], key: str) -> str:
    """返回单篇 Markdown 原文。

    Raises:
        KeyError: key 不在 14 篇之内（非法），或该篇尚未生成/为空。
            调用方据此返回 404，不要吞掉异常后返回空正文。
    """
    if key not in DOC_TITLES:
        raise KeyError(f"未知文档 key：{key!r}（可选：{', '.join(DOC_ORDER)}）")
    content = _content_text(docs, key)
    if not _is_available(content):
        raise KeyError(f"文档尚未生成：{key!r}（{DOC_TITLES[key]}）")
    return content


def single_doc_filename(case_id: str, key: str, ext: str) -> str:
    """生成单篇下载文件名：``中文标题_caseId前8位.ext``。

    安全性：
    - 标题/ case_id / 扩展名都做净化，去掉 ``/ \\ : * ? " < > |`` 与控制字符，
      不会产生目录穿越（调用方可以放心作为 ``download_name``）；
    - 扩展名只留小写字母数字（``".MD"`` / ``"m/d"`` 都归一为合法形式）；
    - case_id 为空或全是非法字符时回落 ``unknown``。

    Raises:
        KeyError: key 不在 14 篇之内。
    """
    if key not in DOC_TITLES:
        raise KeyError(f"未知文档 key：{key!r}（可选：{', '.join(DOC_ORDER)}）")
    title = _safe_filename_part(DOC_TITLES[key], fallback=key)
    token = _safe_case_token(case_id)
    return f"{title}_{token}.{_safe_ext(ext)}"


def export_single_doc_word(
    docs: Optional[Dict[str, str]],
    key: str,
    summary: Optional[Dict[str, Any]] = None,
    company: str = "",
) -> bytes:
    """把单篇 Markdown 渲染成 .docx bytes（只含这一篇，不带整份报告封面）。

    Args:
        docs: ``{doc_key: markdown_text}``（多篇也只渲染 key 指定的一篇）。
        key: 14 篇之一；非法/未生成抛 ``KeyError``。
        summary: 整份报告摘要。单篇导出**不使用**它——保留参数只为与
            ``export_to_word`` 的调用形态对齐/未来扩展；传 None 即可。
        company: 公司名（单篇导出不使用，同上）。

    Returns:
        .docx 文件字节串（非空）。

    Raises:
        KeyError: key 非法或该篇未生成。
        ImportError: 环境缺少 python-docx（由调用方决定降级/提示安装）。
    """
    content = single_doc_markdown(docs, key)
    # 延迟导入：web 进程可能不装 python-docx，此时仍应能 import 本模块，
    # 只有真正下载 Word 时才抛 ImportError（由调用方转 503/提示安装）。
    try:
        from src.exporters.word_exporter import export_to_word
    except ImportError as exc:  # pragma: no cover - 取决于部署环境
        raise ImportError(
            "缺少 python-docx，无法导出 Word：请安装 requirements.txt 中的 "
            "python-docx（或改用 Markdown 下载）。") from exc

    return export_to_word(
        {key: content},
        summary or {},
        company,
        include_cover=False,
        titles={key: DOC_TITLES[key]},
    )
