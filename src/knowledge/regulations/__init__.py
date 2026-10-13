"""
制度知识库（Regulation Library）· W1 合并产物

来源：版本 D（Coze迁移-内控智能体/阿里内控智能体/知识库）的 19 份制度文件，
2026-10-13 合并进基座，作为"条款引用可回溯"的 ground-truth。

设计约束（对应整合原则 P5）：
- 只做结构化索引与原文摘录，**不生成、不改写条文内容**——引用核验要求可回溯原文；
- 元数据以文件头部声明为准（文号/来源/发布实施日期），缺失则标注"未标注"；
- 模板类文件（专项检查方案/清单模板）已标注"非官方发布"，使用时应与正式法规区分。

用法：
    from src.knowledge.regulations import search_regulations, get_regulation, render_brief
    search_regulations("国资委 责任追究")
    render_brief(["gzw37", "ck30"])
"""

import os
import re
from typing import Any, Dict, List, Optional

DOCS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")

# 文件名 → 稳定标识（不要改动：已被 director / defect_grading 引用）
FILE_TO_ID = {
    "国资委37号令-违规经营投资责任追究.md": "gzw37",
    "国资委101号文-内控体系建设与监督实施意见.md": "gzw101",
    "国资委60号文-内部审计监督.md": "gzw60",
    "国资委2025年内控通知.md": "gzw2025",
    "财会30号-强化上市公司内控建设.md": "ck30",
    "企业内部控制基本规范.md": "jbgs",
    "企业内部控制评价指引.md": "pjzy",
    "企业内部控制审计指引.md": "sjzy",
    "企业内部控制应用指引第7号-采购业务.md": "yyzy7",
    # W5：全套 18 项应用指引官方原文（财政部会计司 PDF 抽取，仅格式转换未改写字句）
    "应用指引第1号-组织架构.md": "yyzy1",
    "应用指引第2号-发展战略.md": "yyzy2",
    "应用指引第3号-人力资源.md": "yyzy3",
    "应用指引第4号-社会责任.md": "yyzy4",
    "应用指引第5号-企业文化.md": "yyzy5",
    "应用指引第6号-资金活动.md": "yyzy6",
    "应用指引第8号-资产管理.md": "yyzy8",
    "应用指引第9号-销售业务.md": "yyzy9",
    "应用指引第10号-研究与开发.md": "yyzy10",
    "应用指引第11号-工程项目.md": "yyzy11",
    "应用指引第12号-担保业务.md": "yyzy12",
    "应用指引第13号-业务外包.md": "yyzy13",
    "应用指引第14号-财务报告.md": "yyzy14",
    "应用指引第15号-全面预算.md": "yyzy15",
    "应用指引第16号-合同管理.md": "yyzy16",
    "应用指引第17号-内部信息传递.md": "yyzy17",
    "应用指引第18号-信息系统.md": "yyzy18",
    "内控规范体系问题解释第1号.md": "jd1",
    "内控规范体系问题解释第2号.md": "jd2",
    "COSO内部控制框架.md": "coso_ic",
    "COSO内部控制整合框架.md": "coso_integrated",
    "IIA全球内部审计标准.md": "iia_standards",
    "国税总局25号公告-税前扣除管理办法.md": "sat25",
    "资产损失认定标准.md": "assetloss_standard",
    "资产损失认定管理办法.md": "assetloss_method",
    "专项检查方案模板.md": "tpl_special_plan",
    "专项检查清单模板.md": "tpl_special_checklist",
}

# 分类标签（本项目的检索分类，非法规属性）
DOC_TAGS = {
    "gzw37": ["国资委", "央企", "国企", "责任追究", "违规经营投资", "国有资产损失"],
    "gzw101": ["国资委", "央企", "国企", "内控体系", "监督", "实施意见"],
    "gzw60": ["国资委", "央企", "国企", "内部审计", "审计监督"],
    "gzw2025": ["国资委", "央企", "国企", "年度通知"],
    "ck30": ["财政部", "证监会", "上市公司", "内控评价", "内控审计"],
    "jbgs": ["财政部", "基本规范", "内控框架"],
    "pjzy": ["财政部", "上市公司", "内控评价", "缺陷认定"],
    "sjzy": ["财政部", "上市公司", "内控审计", "注册会计师"],
    "yyzy7": ["财政部", "应用指引", "采购业务"],
    "yyzy1": ["财政部", "应用指引", "组织架构", "治理结构", "三重一大"],
    "yyzy2": ["财政部", "应用指引", "发展战略"],
    "yyzy3": ["财政部", "应用指引", "人力资源", "薪酬", "轮岗"],
    "yyzy4": ["财政部", "应用指引", "社会责任", "安全生产", "环境保护"],
    "yyzy5": ["财政部", "应用指引", "企业文化", "诚信", "道德"],
    "yyzy6": ["财政部", "应用指引", "资金活动", "筹资", "投资", "营运资金"],
    "yyzy8": ["财政部", "应用指引", "资产管理", "存货", "固定资产", "无形资产"],
    "yyzy9": ["财政部", "应用指引", "销售业务", "收款", "客户信用"],
    "yyzy10": ["财政部", "应用指引", "研究与开发", "研发费用"],
    "yyzy11": ["财政部", "应用指引", "工程项目", "招标", "概预算"],
    "yyzy12": ["财政部", "应用指引", "担保业务", "或有负债"],
    "yyzy13": ["财政部", "应用指引", "业务外包", "承包方"],
    "yyzy14": ["财政部", "应用指引", "财务报告", "会计政策", "合并报表"],
    "yyzy15": ["财政部", "应用指引", "全面预算", "预算执行"],
    "yyzy16": ["财政部", "应用指引", "合同管理", "合同评审", "印章"],
    "yyzy17": ["财政部", "应用指引", "内部信息传递", "内部报告"],
    "yyzy18": ["财政部", "应用指引", "信息系统", "ITGC", "信息安全"],
    "jd1": ["财政部", "问题解释", "内控规范体系"],
    "jd2": ["财政部", "问题解释", "内控规范体系"],
    "coso_ic": ["COSO", "国际框架", "内控框架"],
    "coso_integrated": ["COSO", "国际框架", "整合框架"],
    "iia_standards": ["IIA", "国际框架", "内部审计"],
    "sat25": ["税务总局", "资产损失", "税前扣除"],
    "assetloss_standard": ["资产损失", "认定标准"],
    "assetloss_method": ["资产损失", "管理办法"],
    "tpl_special_plan": ["模板", "专项检查", "非官方"],
    "tpl_special_checklist": ["模板", "专项检查", "非官方"],
}

# 正式法规 vs 模板/整理件（模板不可作为引用依据）
OFFICIAL_DOCS = {k for k in DOC_TAGS if not k.startswith("tpl_") and k not in
                 ("assetloss_standard", "assetloss_method")}

_META_KEYS = {
    "来源": "source",
    "参考来源": "source",
    "原文来源": "source",
    "发布机构": "publisher",
    "文号": "doc_no",
    "发布时间": "publish_date",
    "发布日期": "publish_date",
    "实施日期": "effective_date",
    "生效日期": "effective_date",
    "适用范围": "scope",
    "法律效力": "legal_effect",
}
# 元数据也可能写在 markdown 表格里（如"| **发布机构** | xxx |"）
_TABLE_META_RE = re.compile(
    r"^\s*\|\s*\**\s*(" + "|".join(sorted(_META_KEYS, key=len, reverse=True))
    + r")\**\s*\|\s*(.+?)\s*\|\s*$")

# 文号兜底识别：部分文件把文号写在"来源"行里（如"国资发监督规〔2019〕101号，国务院国资委官网"）
_DOC_NO_PATTERNS = [
    re.compile(r"(国资发[^〔]{0,8}〔\d{4}〕\d+号)"),
    re.compile(r"(国资委令第\d+号)"),
    re.compile(r"(财会〔\d{4}〕\d+号(?:附件\d*)?)"),
    re.compile(r"(国家税务总局公告\d{4}年第\d+号)"),
]
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.+)$")
_META_RE = re.compile(
    r"^\s*>\s*\**\s*(" + "|".join(sorted(_META_KEYS, key=len, reverse=True))
    + r")\**\s*[：:]\**\s*(.+?)\**\s*$")


def _parse_file(path: str) -> Dict[str, Any]:
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    lines = text.splitlines()

    title = ""
    meta: Dict[str, str] = {}
    headings: List[str] = []
    body_start = 0
    for i, line in enumerate(lines):
        m = _META_RE.match(line)
        if m:
            meta[_META_KEYS[m.group(1)]] = m.group(2).strip()
            continue
        m = _TABLE_META_RE.match(line)
        if m:
            key = _META_KEYS[m.group(1)]
            # 发布机构只在没有"来源"时兜底，避免覆盖更权威的来源标注
            if key != "publisher" or not meta.get("source"):
                meta[key if key != "publisher" else "source"] = m.group(2).strip()
            continue
        h = _HEADING_RE.match(line)
        if h:
            if not title and h.group(1) == "#":
                title = h.group(2).strip()
            elif h.group(1) != "#":
                headings.append(h.group(2).strip())
            continue
        if line.strip() and not title:
            title = line.strip().lstrip("# ").strip()
            body_start = i
            break
    if not body_start:
        body_start = 0

    body = "\n".join(lines[body_start:]).strip()
    # 去掉"## 正文"这类标记
    body = re.sub(r"^#+\s*正文\s*$", "", body, flags=re.M).strip()

    # 文号兜底：从"来源"行或前 20 行中提取
    if not meta.get("doc_no"):
        probe = " ".join([meta.get("source", "")] + lines[:20])
        for pat in _DOC_NO_PATTERNS:
            m = pat.search(probe)
            if m:
                meta["doc_no"] = m.group(1)
                break
    return {
        "title": title or os.path.basename(path),
        "text": text,
        "body": body,
        "headings": headings,
        "meta": meta,
    }


_INDEX: Optional[List[Dict[str, Any]]] = None


def _build_index() -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    for root, _dirs, files in os.walk(DOCS_DIR):
        for fn in sorted(files):
            if not fn.endswith(".md"):
                continue
            doc_id = FILE_TO_ID.get(fn)
            if not doc_id:
                continue
            path = os.path.join(root, fn)
            parsed = _parse_file(path)
            category = os.path.basename(root)
            items.append({
                "id": doc_id,
                "file": fn,
                "title": parsed["title"],
                "category": category,
                "path": os.path.relpath(path, DOCS_DIR).replace("\\", "/"),
                "doc_no": parsed["meta"].get("doc_no", ""),
                "source": parsed["meta"].get("source", "")
                or parsed["meta"].get("publisher", ""),
                "publish_date": parsed["meta"].get("publish_date", ""),
                "effective_date": parsed["meta"].get("effective_date", ""),
                "scope": parsed["meta"].get("scope", ""),
                "tags": DOC_TAGS.get(doc_id, []),
                "official": doc_id in OFFICIAL_DOCS,
                "headings": parsed["headings"],
                "body": parsed["body"],
                "text": parsed["text"],
            })
    items.sort(key=lambda x: x["id"])
    return items


def _index() -> List[Dict[str, Any]]:
    global _INDEX
    if _INDEX is None:
        _INDEX = _build_index()
    return _INDEX


def list_regulations() -> List[Dict[str, Any]]:
    """返回全部制度条目（不含全文，字段级索引）。"""
    return [{k: v for k, v in it.items() if k not in ("body", "text")} for it in _index()]


def get_regulation(doc_id: str) -> Optional[Dict[str, Any]]:
    for it in _index():
        if it["id"] == doc_id:
            return it
    return None


def excerpt(doc_id: str, chars: int = 400) -> str:
    """取某条制度的原文摘录（用于引用时对照，不改写）。"""
    it = get_regulation(doc_id)
    if not it:
        return ""
    return (it["body"] or "")[:chars].strip()


def search_regulations(query: str, top_k: int = 5) -> List[Dict[str, Any]]:
    """按关键词检索制度：命中标题/文号/标签/章节标题。"""
    q = (query or "").strip()
    if not q:
        return []
    terms = [t for t in re.split(r"[\s,，、]+", q) if t]
    scored = []
    for it in _index():
        haystack = " ".join([it["title"], it["doc_no"], " ".join(it["tags"]),
                             " ".join(it["headings"][:20])])
        score = sum(1 for t in terms if t in haystack)
        if score:
            scored.append((score, it))
    scored.sort(key=lambda x: -x[0])
    return [{k: v for k, v in it.items() if k not in ("body", "text")}
            for _s, it in scored[:top_k]]


def search_fulltext(query: str, top_k: int = 5, context: int = 120) -> List[Dict[str, Any]]:
    """全文检索：返回命中片段（含上下文），用于引用核验时定位原文。"""
    q = (query or "").strip()
    if not q:
        return []
    hits = []
    for it in _index():
        body = it["body"] or ""
        pos = body.find(q)
        if pos < 0:
            continue
        start = max(0, pos - context)
        hits.append({
            "id": it["id"], "title": it["title"], "doc_no": it["doc_no"],
            "official": it["official"],
            "snippet": body[start:pos + len(q) + context].strip(),
        })
        if len(hits) >= top_k:
            break
    return hits


def render_brief(doc_ids: List[str], excerpt_chars: int = 260) -> str:
    """把一组制度渲染为可注入 prompt 的简报（文号 + 章节结构 + 原文摘录）。"""
    parts = []
    for did in doc_ids:
        it = get_regulation(did)
        if not it:
            continue
        head = [f"【{it['title']}】"]
        if it["doc_no"]:
            head.append(f"文号：{it['doc_no']}")
        if it["source"]:
            head.append(f"来源：{it['source']}")
        dates = " / ".join(x for x in (it["publish_date"] and f"发布 {it['publish_date']}",
                                       it["effective_date"] and f"实施 {it['effective_date']}") if x)
        if dates:
            head.append(dates)
        if it["scope"]:
            head.append(f"适用范围：{it['scope']}")
        if not it["official"]:
            head.append("⚠️ 非官方发布文件（模板/整理件），不得作为引用依据")
        struct = "；".join(it["headings"][:12])
        block = "\n".join(head)
        if struct:
            block += f"\n章节结构：{struct}"
        ex = (it["body"] or "")[:excerpt_chars].strip()
        if ex:
            block += f"\n原文摘录：{ex}…"
        parts.append(block)
    return "\n\n".join(parts)


def regulations_for_profile(company: str = "", business_type: str = "",
                            industry: str = "") -> List[Dict[str, Any]]:
    """按画像推荐适用制度：央企/国企 → 国资委系列；上市 → 财会30号+评价/审计指引。"""
    text = f"{company} {business_type} {industry}"
    ids: List[str] = []
    if any(k in text for k in ("央企", "中央企业", "国资委", "国企", "国有")):
        ids += ["gzw101", "gzw37", "gzw60", "gzw2025"]
    if any(k in text for k in ("上市", "A股", "沪深", "科创板", "创业板", "北交所", "拟上市")):
        ids += ["ck30", "pjzy", "sjzy"]
    if any(k in text for k in ("采购", "供应商")):
        ids.append("yyzy7")
    # W5：按业务域关键词追加对应应用指引（检查哪些域就推哪些依据）
    for kws, did in (
        (("组织架构", "三重一大", "治理", "集体决策"), "yyzy1"),
        (("人力", "薪酬", "轮岗", "离职", "绩效"), "yyzy3"),
        (("资金", "付款", "收款", "筹资", "投资"), "yyzy6"),
        (("存货", "固定资产", "资产", "盘点", "仓储"), "yyzy8"),
        (("销售", "客户", "信用", "退款"), "yyzy9"),
        (("研发", "技术", "专利"), "yyzy10"),
        (("工程", "基建", "招标", "施工"), "yyzy11"),
        (("担保", "或有负债", "反担保"), "yyzy12"),
        (("外包", "承包方", "劳务"), "yyzy13"),
        (("财务报告", "会计政策", "合并报表", "对账", "结账"), "yyzy14"),
        (("预算",), "yyzy15"),
        (("合同", "印章", "履约"), "yyzy16"),
        (("内部报告", "信息传递", "上报"), "yyzy17"),
        (("信息系统", "IT", "权限", "变更管理", "数据"), "yyzy18"),
    ):
        if any(k in text for k in kws):
            ids.append(did)
    if not ids:
        ids = ["jbgs", "pjzy"]
    # 去重保序
    seen, out = set(), []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return [it for it in list_regulations() if it["id"] in out]


__all__ = [
    "DOCS_DIR", "list_regulations", "get_regulation", "excerpt",
    "search_regulations", "search_fulltext", "render_brief", "regulations_for_profile",
]
