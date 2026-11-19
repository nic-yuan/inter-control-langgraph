"""安全的 Markdown → HTML 渲染器（W1 · 工作台产出物可读性修复）。

背景：工作台右栏此前把 `docs` 里的 Markdown 直接塞进 `<pre>`，报告/风险控制矩阵
在界面上就是一堆 `#`、`|`、`**`，不可读；而如果直接引第三方渲染器，又会把
LLM 生成的文本当 HTML 信任（XSS：`<script>`、`javascript:` 链接）。

因此这里做一个**先转义、后打标签**的最小渲染器：

- 输入文本先整体做 HTML 转义，之后所有标签都由本模块生成；
- 支持：标题 `#`–`####`、粗体 `**`、行内 `` `code` ``、围栏 ``` ``` 代码块、
  无序/有序列表、pipe 表格（识别表头分隔行）、引用、水平线、链接 `[t](u)`、段落；
- 链接只允许 http/https/mailto/相对路径，`javascript:` / `data:` 等一律降级为纯文本；
- 空文本返回空串（调用方据此判断“无内容”）。

只做展示层需要的语法子集，不追求 CommonMark 兼容。
"""

from __future__ import annotations

import html
import re
from typing import List, Tuple

# 围栏代码块起始/结束：``` 或 ```python
_FENCE_RE = re.compile(r"^\s*```\s*([A-Za-z0-9_+\-]*)\s*$")
# 标题：1~4 个 #（5 个以上按段落处理，避免把 ####### 误当标题）
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
# 水平线：--- / *** / ___（至少 3 个）
_HR_RE = re.compile(r"^\s*(?:(?:-\s*){3,}|(?:\*\s*){3,}|(?:_\s*){3,})$")
# 无序列表项
_UL_RE = re.compile(r"^\s*[-*+]\s+(.+?)\s*$")
# 有序列表项：1. / 1) （数字可多段，如 "1.2" 不算）
_OL_RE = re.compile(r"^\s*(\d{1,9})[.)]\s+(.+?)\s*$")
# 引用行
_QUOTE_RE = re.compile(r"^\s*>\s?(.*)$")
# 表格分隔行：| --- | :---: | ---: |（也允许首尾无 |，单列表 |---| 也算）
_TABLE_SEP_RE = re.compile(
    r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$"
)
# 行内代码
_CODE_SPAN_RE = re.compile(r"`([^`]+)`")
# 粗体
_BOLD_RE = re.compile(r"\*\*(.+?)\*\*")
# 链接 [文本](地址)
_LINK_RE = re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)")
# 代码占位符（\x00 不会被用户文本/转义结果产生）
_PLACEHOLDER = "\x00MDCODE{}Z\x00"
_PLACEHOLDER_RE = re.compile(r"\x00MDCODE(\d+)Z\x00")


# ---------------------------------------------------------------------------
# 行内渲染
# ---------------------------------------------------------------------------

def _safe_url(url: str) -> bool:
    """链接地址白名单：http/https/mailto/相对路径；其余（javascript: 等）拒绝。"""
    u = (url or "").strip().lower()
    if not u:
        return False
    # 有 scheme 的只允许这三种；没有 scheme 视为相对路径
    m = re.match(r"^([a-z][a-z0-9+.\-]*):", u)
    if m:
        return m.group(1) in ("http", "https", "mailto")
    # 相对路径 / 锚点 / 查询串均放行
    return True


def _render_inline(escaped: str) -> str:
    """对**已转义**文本做行内标记（粗体 / 行内代码 / 链接）。"""
    codes: List[str] = []

    def _keep_code(m: re.Match) -> str:
        codes.append(m.group(1))
        return _PLACEHOLDER.format(len(codes) - 1)

    # 1) 行内代码先占位，避免其中 ** 被当成粗体
    out = _CODE_SPAN_RE.sub(_keep_code, escaped)

    # 2) 粗体
    out = _BOLD_RE.sub(r"<strong>\1</strong>", out)

    # 3) 链接（文本已转义；地址先还原成原始值做白名单判定，再转义回属性）
    def _link(m: re.Match) -> str:
        text = m.group(1)
        raw_url = html.unescape(m.group(2)).strip()
        if not _safe_url(raw_url):
            return m.group(0)  # 不安全地址：原样保留（已转义文本），不生成 <a>
        href = html.escape(raw_url, quote=True)
        return (f'<a href="{href}" target="_blank" rel="noopener noreferrer">'
                f"{text}</a>")

    out = _LINK_RE.sub(_link, out)

    # 4) 还原行内代码
    def _restore(m: re.Match) -> str:
        return f"<code>{codes[int(m.group(1))]}</code>"

    return _PLACEHOLDER_RE.sub(_restore, out)


def _esc(text: str) -> str:
    """统一转义入口（含引号，便于安全放进属性）。"""
    return html.escape(text, quote=True)


# ---------------------------------------------------------------------------
# 表格
# ---------------------------------------------------------------------------

def _split_row(line: str) -> List[str]:
    """按 | 拆单元格（去掉首尾空列，不处理转义竖线）。"""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def _parse_alignments(sep_line: str) -> List[str]:
    """从分隔行解析对齐方式：left / center / right。"""
    aligns: List[str] = []
    for cell in _split_row(sep_line):
        c = cell.strip()
        left, right = c.startswith(":"), c.endswith(":")
        if left and right:
            aligns.append("center")
        elif right:
            aligns.append("right")
        elif left:
            aligns.append("left")
        else:
            aligns.append("")
    return aligns


def _style(align: str) -> str:
    return f' style="text-align:{align}"' if align else ""


def _render_table(header_line: str, sep_line: str,
                  body_lines: List[str]) -> str:
    headers = _split_row(header_line)
    aligns = _parse_alignments(sep_line)
    # 单元格数对齐（短补空、长截断）
    n = len(headers)
    aligns = (aligns + [""] * n)[:n]

    parts = ["<table>", "<thead><tr>"]
    for i, cell in enumerate(headers):
        parts.append(f"<th{_style(aligns[i])}>{_render_inline(_esc(cell))}</th>")
    parts.append("</tr></thead><tbody>")
    for line in body_lines:
        cells = _split_row(line)
        cells = (cells + [""] * n)[:n]
        parts.append("<tr>")
        for i, cell in enumerate(cells):
            parts.append(f"<td{_style(aligns[i])}>{_render_inline(_esc(cell))}</td>")
        parts.append("</tr>")
    parts.append("</tbody></table>")
    return "".join(parts)


# ---------------------------------------------------------------------------
# 块级渲染
# ---------------------------------------------------------------------------

def _is_table_start(lines: List[str], i: int) -> bool:
    """`i` 是表头行、`i+1` 是分隔行，且表头/分隔行都含 |（单列表也支持）。"""
    if i + 1 >= len(lines):
        return False
    header, sep = lines[i], lines[i + 1]
    return "|" in header and "|" in sep and bool(_TABLE_SEP_RE.match(sep))


def _is_block_start(lines: List[str], i: int) -> bool:
    """判断某行是否开启新的块（用于结束段落/列表/表格体）。"""
    line = lines[i]
    if not line.strip():
        return True
    if _FENCE_RE.match(line) or _HEADING_RE.match(line) or _HR_RE.match(line):
        return True
    if _UL_RE.match(line) or _OL_RE.match(line) or _QUOTE_RE.match(line):
        return True
    return _is_table_start(lines, i)


def _render_blocks(text: str) -> str:
    lines = text.split("\n")
    out: List[str] = []
    i = 0
    n = len(lines)

    while i < n:
        line = lines[i]

        # 空行
        if not line.strip():
            i += 1
            continue

        # 围栏代码块
        m = _FENCE_RE.match(line)
        if m:
            lang = m.group(1)
            code_lines: List[str] = []
            i += 1
            while i < n and not _FENCE_RE.match(lines[i]):
                code_lines.append(lines[i])
                i += 1
            i += 1  # 跳过结束围栏（未闭合则自然到末尾）
            cls = f' class="language-{_esc(lang)}"' if lang else ""
            out.append(f"<pre><code{cls}>{_esc(chr(10).join(code_lines))}</code></pre>")
            continue

        # 表格
        if _is_table_start(lines, i):
            header_line, sep_line = lines[i], lines[i + 1]
            i += 2
            body: List[str] = []
            while i < n and lines[i].strip() and "|" in lines[i] \
                    and not _is_block_start(lines, i):
                body.append(lines[i])
                i += 1
            out.append(_render_table(header_line, sep_line, body))
            continue

        # 标题
        m = _HEADING_RE.match(line)
        if m:
            level = len(m.group(1))
            out.append(f"<h{level}>{_render_inline(_esc(m.group(2)))}</h{level}>")
            i += 1
            continue

        # 水平线（放在列表之前，避免 --- 被当成空列表项）
        if _HR_RE.match(line):
            out.append("<hr>")
            i += 1
            continue

        # 引用：连续 > 行，内部按块级递归渲染
        m = _QUOTE_RE.match(line)
        if m:
            inner: List[str] = []
            while i < n:
                qm = _QUOTE_RE.match(lines[i])
                if not qm:
                    break
                inner.append(qm.group(1))
                i += 1
            inner_html = _render_blocks("\n".join(inner))
            out.append(f"<blockquote>{inner_html}</blockquote>")
            continue

        # 无序列表
        if _UL_RE.match(line):
            items: List[str] = []
            while i < n and _UL_RE.match(lines[i]):
                items.append(_render_inline(_esc(_UL_RE.match(lines[i]).group(1))))
                i += 1
            out.append("<ul>" + "".join(f"<li>{x}</li>" for x in items) + "</ul>")
            continue

        # 有序列表
        if _OL_RE.match(line):
            items = []
            while i < n and _OL_RE.match(lines[i]):
                items.append(_render_inline(_esc(_OL_RE.match(lines[i]).group(2))))
                i += 1
            out.append("<ol>" + "".join(f"<li>{x}</li>" for x in items) + "</ol>")
            continue

        # 段落：连续非块起始行
        para: List[str] = []
        while i < n and not _is_block_start(lines, i):
            para.append(lines[i])
            i += 1
        if para:
            out.append("<p>" + _render_inline(_esc("\n".join(para))) + "</p>")
        else:
            # 理论上不会发生（非块起始行已收入段落），兜底避免死循环
            i += 1

    return "\n".join(out)


def render(text: str) -> str:
    """把 Markdown 文本渲染为安全 HTML；空文本返回空串。"""
    if not text:
        return ""
    s = str(text).replace("\r\n", "\n").replace("\r", "\n")
    if not s.strip():
        return ""
    return _render_blocks(s)


__all__ = ["render"]
