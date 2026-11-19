"""
导入《企业内部控制应用指引》（全套 18 项）官方原文到制度库。

来源：财政部会计司官网 PDF（财会〔2010〕11号 附件1）
      https://kjs.mof.gov.cn/zhengcefabu/201005/P020230421440664863663.pdf

设计约束（与制度库的既有约定一致）：
- **只做格式转换，不改写字句**——引用核验要求可回溯原文；
- 元数据（文号/发布日期/来源）来自官方发布信息，缺失则标注"未标注"；
- 原文在报告中的引用一律以本目录下的文件为准，模型不得凭记忆复述条文。

用法（离线产物已入库，仅在需要重新抽取时运行）：
    python scripts/import_yyzy.py <pdf路径>
"""

import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import bootstrap  # noqa: E402

# 先加载 .env（与其它脚本一致；本脚本本身不读 LLM 配置，但保持入口行为一致）
bootstrap()

DOCS_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "src", "knowledge", "regulations", "docs", "应用指引")

SOURCE = "财政部会计司官网（财会〔2010〕11号 附件1）"
SOURCE_URL = ("https://kjs.mof.gov.cn/zhengcefabu/201005/"
              "P020230421440664863663.pdf")
DOC_NO = "财会〔2010〕11号"
PUBLISH_DATE = "2010年4月15日"

_HEADING_RE = re.compile(
    r"^企业内部控制应用指引第\s*(\d+)\s*号(?:——|--|—|-)\s*(.+?)\s*$", re.MULTILINE)
_NEW_PARA_RE = re.compile(r"^(第[一二三四五六七八九十]+章|第[一二三四五六七八九十百]+条|（[一二三四五六七八九十]+）|附件)")


def _extract_pages(pdf_path: str):
    import pdfplumber
    pages = []
    with pdfplumber.open(pdf_path) as pdf:
        for p in pdf.pages:
            t = p.extract_text() or ""
            lines = [l.rstrip() for l in t.splitlines()]
            # 去掉独立成行的页码
            while lines and re.fullmatch(r"\d{1,3}", lines[-1].strip()):
                lines = lines[:-1]
            pages.append("\n".join(lines))
    return "\n".join(pages)


def _reflow(text: str):
    """把 PDF 的按宽度折行还原为段落（中文直接拼接，不加空格）。"""
    paras, cur = [], ""
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        if _NEW_PARA_RE.match(s):
            if cur:
                paras.append(cur)
            cur = s
        else:
            cur = cur + s if cur else s
    if cur:
        paras.append(cur)
    return paras


def _to_markdown(title_no: str, title_name: str, paras) -> str:
    title = f"企业内部控制应用指引第{title_no}号——{title_name}"
    head = [
        f"# {title}",
        "",
        f"> 来源：{SOURCE}",
        f"> 文号：{DOC_NO}（附件1：企业内部控制应用指引）",
        f"> 发布日期：{PUBLISH_DATE}",
        f"> 原文链接：{SOURCE_URL}",
        "> 归属：应用指引（国家级通用制度）",
        "",
        "## 正文",
        "",
    ]
    body = []
    for p in paras:
        m = re.match(r"^(第[一二三四五六七八九十]+章)[ ]*(.*)$", p)
        if m:
            body.append(f"### {m.group(1)} {m.group(2)}".rstrip())
            body.append("")
            continue
        m = re.match(r"^(第[一二三四五六七八九十百]+条)[ ]*(.*)$", p)
        if m:
            body.append(f"**{m.group(1)}** {m.group(2)}")
            body.append("")
            continue
        body.append(p)
        body.append("")
    return "\n".join(head + body).rstrip() + "\n"


def split_sections(raw: str):
    """按"第N号"切分为 18 段。跳过正文中的交叉引用（前接《）。"""
    marks = []
    for m in _HEADING_RE.finditer(raw, re.M if hasattr(re, "M") else 0):
        start = m.start()
        if start > 0 and raw[start - 1] in "《（(":
            continue
        no, name = m.group(1), m.group(2)
        if not (1 <= int(no) <= 18):
            continue
        marks.append((int(no), name, start))
    seen, ordered = set(), []
    for no, name, pos in marks:
        if no in seen:
            continue
        seen.add(no)
        ordered.append((no, name, pos))
    ordered.sort(key=lambda x: x[0])
    out = []
    for i, (no, name, pos) in enumerate(ordered):
        end = ordered[i + 1][2] if i + 1 < len(ordered) else len(raw)
        out.append((no, name, raw[pos:end]))
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 1
    pdf_path = sys.argv[1]
    if not os.path.exists(pdf_path):
        print(f"文件不存在：{pdf_path}")
        return 1
    raw = _extract_pages(pdf_path)
    sections = split_sections(raw)
    if not sections:
        print("未切分出任何指引，请检查 PDF")
        return 1
    os.makedirs(DOCS_DIR, exist_ok=True)
    written = []
    for no, name, text in sections:
        # 第7号已由版本 D 入库且为官方原文，不重复写入避免两份冲突副本
        if no == 7:
            continue
        paras = _reflow(text)
        # 首段是标题行本身，已在 markdown 标题中呈现，避免正文重复
        if paras and _HEADING_RE.match(paras[0]):
            paras = paras[1:]
        md = _to_markdown(str(no), name, paras)
        fn = f"应用指引第{no}号-{name}.md"
        path = os.path.join(DOCS_DIR, fn)
        with open(path, "w", encoding="utf-8") as f:
            f.write(md)
        written.append((no, fn, len(md)))
    print(f"写入 {len(written)} 份：")
    for no, fn, n in written:
        print(f"  第{no:>2}号  {fn}  ({n} 字符)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
