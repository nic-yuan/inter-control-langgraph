"""自由文本中的制度引用核验。

为什么需要这个模块
------------------
`critic.review_item` 只能复核**结构化**输出（`defects[].basis[]`）。
但 `llm_followup_node` 产出的是自由文本 Markdown 报告，LLM 润色时
最容易出的错是**编造制度名称与文号**——结构上完全合法，红线扫不到。

本模块从文本里把引用抽出来，逐条回制度库核对，把"疑似编造"显性化。

核验策略（保守，避免误报）
--------------------------
1. **文号**：命中已知文号集合 → 通过；文号格式正确但不在库中 → 疑似编造（高危）
2. **书名号标题**：与制度库标题做包含匹配 → 通过；完全陌生 → 仅提示"未能匹配"，
   不直接判编造（制度库只覆盖 19 份，企业自有制度本就不在库中）
3. 不做模糊语义判断——审计场景误报比漏报更伤业务

与 R1 红线的关系：R1 管结构化引用，本模块管文本引用，两者互补。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

from ..knowledge.regulations import list_regulations

__all__ = [
    "Citation", "CitationScreen",
    "extract_citations", "screen_text", "render_warning",
    "KNOWN_DOC_NOS", "KNOWN_TITLES",
]

# 文号模式。覆盖制度库中实际出现的几种写法。
DOC_NO_PATTERNS = (
    re.compile(r"国资发[^〔\s]{0,8}〔\d{4}〕\d+号"),
    re.compile(r"国资委令第\d+号"),
    re.compile(r"财会〔\d{4}〕\d+号(?:附件\d*)?"),
    re.compile(r"证监会公告〔\d{4}〕\d+号"),
    re.compile(r"国税总局公告\d{4}年第\d+号"),
    re.compile(r"国家税务总局公告\d{4}年第\d+号"),
    # 兜底：任意 〔YYYY〕N号 形式
    re.compile(r"[\u4e00-\u9fff]{2,10}〔\d{4}〕\d+号"),
)

# 书名号标题
TITLE_PATTERN = re.compile(r"《([^《》]{4,60})》")


def _load_known() -> Tuple[List[str], List[str]]:
    """返回 (已知文号列表, 已知标题列表)。制度库不可用时返回空，由调用方降级。"""
    nos: List[str] = []
    titles: List[str] = []
    try:
        for d in list_regulations() or []:
            if d.get("doc_no"):
                nos.append(str(d["doc_no"]).strip())
            if d.get("title"):
                titles.append(str(d["title"]).strip())
    except Exception:
        pass
    return nos, titles


KNOWN_DOC_NOS, KNOWN_TITLES = _load_known()


@dataclass
class Citation:
    """一处引用。"""
    kind: str          # "doc_no" | "title"
    text: str          # 原文
    known: bool        # 是否在制度库中匹配到
    matched_to: str = ""   # 匹配到的库内条目

    def as_dict(self) -> Dict[str, Any]:
        return {"kind": self.kind, "text": self.text,
                "known": self.known, "matched_to": self.matched_to}


@dataclass
class CitationScreen:
    citations: List[Citation] = field(default_factory=list)
    library_available: bool = True

    @property
    def fabricated(self) -> List[Citation]:
        """疑似编造：文号格式正确但不在库中。"""
        return [c for c in self.citations
                if c.kind == "doc_no" and not c.known]

    @property
    def unmatched_titles(self) -> List[Citation]:
        """书名号标题未能在库中匹配（仅提示，不判编造）。"""
        return [c for c in self.citations
                if c.kind == "title" and not c.known]

    def as_dict(self) -> Dict[str, Any]:
        return {
            "total": len(self.citations),
            "fabricated_doc_no": [c.as_dict() for c in self.fabricated],
            "unmatched_titles": [c.as_dict() for c in self.unmatched_titles],
            "library_available": self.library_available,
        }


def _norm(s: str) -> str:
    """归一化：去空格与全角括号差异，便于文号比对。"""
    return re.sub(r"\s+", "", s or "")


def extract_citations(text: str) -> List[Tuple[str, str]]:
    """从文本中抽取引用，返回 [(kind, raw_text), ...]，已按出现顺序去重。"""
    if not isinstance(text, str) or not text:
        return []
    seen = set()
    out: List[Tuple[str, str]] = []

    for rx in DOC_NO_PATTERNS:
        for m in rx.finditer(text):
            raw = m.group(0)
            if raw not in seen:
                seen.add(raw)
                out.append(("doc_no", raw))

    for m in TITLE_PATTERN.finditer(text):
        raw = m.group(1)
        if raw not in seen:
            seen.add(raw)
            out.append(("title", raw))

    return out


def screen_text(text: str) -> CitationScreen:
    """核验一段文本中的全部制度引用。"""
    raw_items = extract_citations(text)
    if not raw_items:
        return CitationScreen()

    nos, titles = (KNOWN_DOC_NOS, KNOWN_TITLES) if KNOWN_DOC_NOS or KNOWN_TITLES else _load_known()
    library_available = bool(nos or titles)
    norm_nos = {_norm(x): x for x in nos}

    screen = CitationScreen(library_available=library_available)
    for kind, raw in raw_items:
        if kind == "doc_no":
            # 文号：先精确匹配，再退化为"库中某文号被本文号包含"
            matched = norm_nos.get(_norm(raw), "")
            if not matched:
                n_raw = _norm(raw)
                for n, orig in norm_nos.items():
                    if n and (n in n_raw or n_raw in n):
                        matched = orig
                        break
            screen.citations.append(Citation("doc_no", raw, bool(matched), matched))
        else:
            # 标题：包含匹配（报告常写简称，如《基本规范》 vs 库中《企业内部控制基本规范》）
            matched = ""
            for t in titles:
                if t and (t in raw or raw in t):
                    matched = t
                    break
            screen.citations.append(Citation("title", raw, bool(matched), matched))

    return screen


def render_warning(screen: CitationScreen) -> str:
    """把核验结果渲染为附加到报告末尾的 Markdown 警示段落。

    无可疑项时返回空串（不打扰正常报告）。
    """
    if not screen.citations:
        return ""

    lines: List[str] = []
    fab = screen.fabricated
    if fab:
        lines += ["", "---", "", "## ⚠ 引用核验提示", "",
                  "以下文号在制度库中未匹配到，可能为**编造或笔误**，使用前须人工核对原文：", ""]
        for c in fab:
            lines.append(f"- `{c.text}`")
        lines.append("")

    if not screen.library_available:
        lines += ["", "> 注：制度库不可用，引用核验未执行，报告中的制度引用均须人工核对。", ""]

    return "\n".join(lines)
