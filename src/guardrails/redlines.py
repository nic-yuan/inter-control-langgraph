"""三条红线 —— 可执行检查（W2）。

来源：版本 C《信息不足处理指南》1.2 禁止行为，工程化为代码判定而非 prompt 自律。

| 红线 | 含义 | 主要判据 |
|---|---|---|
| R1_NO_FABRICATION | 禁止编造 | 引用必须命中制度库；引文必须能在原文中找到；非官方文件不得作定性依据；定级必须有证据 |
| R2_NO_HIGH_CONFIDENCE_ON_LOW_INFO | 禁止低信息高置信 | insufficient/partial、证据缺失、覆盖率不足时置信度上限 0.8 |
| R3_NO_UNCERTAINTY_AS_FACT | 禁止把不确定包装为确定 | 待定/低置信与确定性措辞互斥；不确定表述必须进 caveats |

每条检查返回 PASS / FAIL / NOT_CHECKED，FAIL 即视为不可出街。
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Optional, Tuple

R1 = "R1_NO_FABRICATION"
R2 = "R2_NO_HIGH_CONFIDENCE_ON_LOW_INFO"
R3 = "R3_NO_UNCERTAINTY_AS_FACT"
REDLINES = (R1, R2, R3)

# 高置信度上限：信息不足/证据缺失时不得越过（红线 R2）
LOW_INFO_CONFIDENCE_CEILING = 0.8
# 覆盖率下限：低于此值综合结论只具参考性（边界案例 EC-13/T-15 内核）
MIN_COVERAGE_RATIO = 0.6
# 低置信度阈值：低于此值不得使用确定性措辞（版本 D 项目问答 Q2 第5条）
LOW_CONFIDENCE = 0.6

# 确定性措辞：出现即表示结论被"钉死"
CERTAINTY_MARKERS = (
    "确认", "必然", "一定", "毫无疑问", "完全可以排除", "百分之百",
    "不存在任何", "已经证实", "事实证明", "明确不存在",
)
# 不确定性措辞：出现即表示存在保留，必须写进 caveats
UNCERTAINTY_MARKERS = (
    "可能", "疑似", "待核实", "建议核实", "尚不能", "无法确认",
    "推测", "不排除", "倾向于", "仅供参考",
)


@dataclass
class Finding:
    redline: str
    result: str          # PASS / FAIL / NOT_CHECKED
    code: str
    detail: str = ""

    def as_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RedlineReport:
    findings: List[Finding] = field(default_factory=list)

    @property
    def failed(self) -> List[Finding]:
        return [f for f in self.findings if f.result == "FAIL"]

    @property
    def passed(self) -> bool:
        return not self.failed

    def by_redline(self) -> Dict[str, str]:
        """汇总每条红线的结论：任一 FAIL 即 FAIL；全 PASS 才 PASS。"""
        out = {}
        for rl in REDLINES:
            items = [f for f in self.findings if f.redline == rl]
            if not items:
                out[rl] = "NOT_CHECKED"
            elif any(f.result == "FAIL" for f in items):
                out[rl] = "FAIL"
            else:
                out[rl] = "PASS"
        return out

    def as_dict(self) -> Dict[str, Any]:
        return {"passed": self.passed, "by_redline": self.by_redline(),
                "findings": [f.as_dict() for f in self.findings]}


# --------------------------------------------------------------------------
# 工具
# --------------------------------------------------------------------------

def _known_doc_ids() -> Dict[str, Dict[str, Any]]:
    """制度库 id → 条目（含 official/text）。导入失败时返回空表并降级为 NOT_CHECKED。"""
    try:
        from src.knowledge.regulations import get_regulation, list_regulations
    except Exception:
        return {}
    try:
        meta = {it["id"]: it for it in list_regulations()}
        # 补全文（用于引文核对）
        for did in list(meta):
            full = get_regulation(did)
            if full:
                meta[did]["text"] = full.get("text", "")
        return meta
    except Exception:
        return {}


def _iter_refs(payload: Any, path: str = "") -> Iterable[Tuple[str, Dict[str, Any]]]:
    """递归收集所有引用条目，返回 (所在字段路径, 引用字典)。

    定性依据字段（basis / legal_basis）单独标记，其约束严于参考性引用（source_refs）。
    """
    if isinstance(payload, list):
        for i, v in enumerate(payload):
            yield from _iter_refs(v, f"{path}[{i}]")
        return
    if not isinstance(payload, dict):
        return
    for key, val in payload.items():
        cur = f"{path}.{key}" if path else key
        if key in ("source_refs", "basis", "legal_basis") and isinstance(val, list):
            for i, item in enumerate(val):
                if isinstance(item, dict):
                    yield (cur, item)
            continue
        yield from _iter_refs(val, cur)


def _collect_text(payload: Any, keys: Optional[set] = None, depth: int = 0) -> str:
    """收集输出中的自然语言文本，用于措辞检查。"""
    if depth > 8:
        return ""
    keys = keys or {"title", "description", "message", "recommendation", "measure",
                    "severity_reason", "confidence_note", "detail", "note"}
    if isinstance(payload, str):
        return payload + "\n"
    if isinstance(payload, list):
        return "".join(_collect_text(v, keys, depth + 1) for v in payload)
    if isinstance(payload, dict):
        parts = []
        for k, v in payload.items():
            if k in keys:
                parts.append(_collect_text(v, keys, depth + 1))
            elif isinstance(v, (list, dict)):
                parts.append(_collect_text(v, keys, depth + 1))
        return "".join(parts)
    return ""


def _conf(payload: Dict[str, Any]) -> Optional[float]:
    c = payload.get("confidence")
    return float(c) if isinstance(c, (int, float)) else None


# --------------------------------------------------------------------------
# R1 禁止编造
# --------------------------------------------------------------------------

def check_r1(payload: Dict[str, Any]) -> List[Finding]:
    out: List[Finding] = []
    docs = _known_doc_ids()

    if not docs:
        out.append(Finding(R1, "NOT_CHECKED", "R1_NO_REGULATION_INDEX",
                           "制度库不可用，引用核验跳过"))
    else:
        for path, ref in _iter_refs(payload):
            did = ref.get("doc_id") or ""
            is_basis = path.endswith("basis") or ".basis[" in path
            if not did:
                out.append(Finding(R1, "FAIL", "R1_REF_MISSING_DOC_ID",
                                   f"{path} 引用缺少 doc_id"))
                continue
            if did == "external":
                if is_basis and not ref.get("verified"):
                    out.append(Finding(R1, "FAIL", "R1_EXTERNAL_AS_BASIS",
                                       f"{path} 用未核验的外部来源作为定性依据"))
                continue
            meta = docs.get(did)
            if meta is None:
                out.append(Finding(R1, "FAIL", "R1_UNKNOWN_DOC_ID",
                                   f"{path} 引用了制度库不存在的 doc_id={did}"))
                continue
            if not meta.get("official", False):
                if is_basis:
                    out.append(Finding(R1, "FAIL", "R1_NON_OFFICIAL_AS_BASIS",
                                       f"{path} 以非官方文件《{meta.get('title', did)}》作为定性依据"))
                else:
                    out.append(Finding(R1, "FAIL", "R1_NON_OFFICIAL_CITATION",
                                       f"{path} 引用了非官方文件《{meta.get('title', did)}》，"
                                       f"仅可作参考且须标注"))
            quote = ref.get("quote")
            if quote:
                if quote not in (meta.get("text") or ""):
                    out.append(Finding(R1, "FAIL", "R1_QUOTE_NOT_IN_SOURCE",
                                       f"{path} 引文在《{meta.get('title', did)}》原文中未找到"))
            doc_no = ref.get("doc_no")
            if doc_no and meta.get("doc_no") and doc_no != meta["doc_no"]:
                out.append(Finding(R1, "FAIL", "R1_DOC_NO_MISMATCH",
                                   f"{path} 文号 {doc_no} 与制度库记录 {meta['doc_no']} 不一致"))
            if is_basis and ref.get("verified") is False:
                out.append(Finding(R1, "FAIL", "R1_BASIS_UNVERIFIED",
                                   f"{path} 定性依据未与原文核对"))

    # 定级必须有证据
    for i, d in enumerate(payload.get("defects") or []):
        if not isinstance(d, dict):
            continue
        sev = d.get("severity")
        if sev in (None, "", "待定"):
            continue
        if not d.get("evidence_ids"):
            out.append(Finding(R1, "FAIL", "R1_NO_EVIDENCE",
                               f"defects[{i}] 已定级为「{sev}」但无支撑证据编号"))
        if d.get("financial_impact") == 0:
            out.append(Finding(R1, "FAIL", "R1_ZERO_AS_UNKNOWN",
                               f"defects[{i}] 金额填 0 代替无法计量；应填 null"))
    if not out:
        out.append(Finding(R1, "PASS", "R1_OK", "引用与证据检查通过"))
    return out


# --------------------------------------------------------------------------
# R2 禁止低信息高置信
# --------------------------------------------------------------------------

def check_r2(payload: Dict[str, Any]) -> List[Finding]:
    out: List[Finding] = []
    conf = _conf(payload)
    if conf is None:
        out.append(Finding(R2, "NOT_CHECKED", "R2_NO_CONFIDENCE", "未声明 confidence"))
        return out

    def _ceiling_violation(reason: str, code: str) -> None:
        # 严格大于：0.8 本身是允许的上限值，与 contracts 的 min(confidence, 0.8) 保持一致
        if conf > LOW_INFO_CONFIDENCE_CEILING:
            out.append(Finding(R2, "FAIL", code,
                               f"{reason}，但 confidence={conf} 已越过 {LOW_INFO_CONFIDENCE_CEILING} 上限"))

    status = payload.get("status")
    if status in ("insufficient", "partial"):
        _ceiling_violation(f"status={status}", "R2_STATUS_CONFIDENCE")

    skipped = payload.get("evidence_skipped") or []
    if isinstance(skipped, list) and skipped:
        _ceiling_violation(f"存在 {len(skipped)} 项证据环节被跳过", "R2_EVIDENCE_SKIPPED_CONFIDENCE")

    summary = payload.get("summary") or {}
    if isinstance(summary, dict) and summary.get("evidence_skipped"):
        _ceiling_violation("存在证据环节被跳过（summary）", "R2_EVIDENCE_SKIPPED_CONFIDENCE")

    comp = payload.get("completeness") or {}
    ratio = comp.get("coverage_ratio")
    if isinstance(ratio, (int, float)) and ratio < MIN_COVERAGE_RATIO:
        _ceiling_violation(f"数据覆盖率 {ratio:.2f} < {MIN_COVERAGE_RATIO}", "R2_LOW_COVERAGE_CONFIDENCE")

    # 仅在输出本身含评分字段时判定；报告类输出无此字段，不得误报
    if payload.get("risk_level") == "无法评定":
        _ceiling_violation("风险等级为无法评定", "R2_UNSCORED_CONFIDENCE")
    if "overall_score" in payload and payload.get("overall_score") is None:
        _ceiling_violation("综合评分为空", "R2_UNSCORED_CONFIDENCE")

    # 有缺陷缺证据时，整体置信度同样受限
    for i, d in enumerate(payload.get("defects") or []):
        if isinstance(d, dict) and d.get("severity") not in (None, "", "待定") \
                and not d.get("evidence_ids"):
            _ceiling_violation(f"defects[{i}] 定级但无证据", "R2_NO_EVIDENCE_CONFIDENCE")
            break

    if not out:
        out.append(Finding(R2, "PASS", "R2_OK", "置信度与信息量匹配"))
    return out


def has_disclosure(payload: Dict[str, Any]) -> bool:
    """是否披露了不确定性（caveats 或 limitations 任一有实际内容）。

    W6 说明：封印环节填的是 `limitations`（范围限制 + 准确性限制），而红线与
    Critic 在封印前运行。若只认 `caveats`，任何含"可能/待核实"的报告都会因
    流程顺序被判失败，与"真的没披露"无法区分。

    注意：**空壳不算披露**。`{"scope_limitations": []}` 这种空字典不能算已披露，
    否则只要带上字段名就能绕过 R3。
    """

    def _filled(v: Any) -> bool:
        if isinstance(v, dict):
            return any(_filled(x) for x in v.values())
        if isinstance(v, (list, tuple, set)):
            return any(_filled(x) for x in v)
        if isinstance(v, str):
            return bool(v.strip())
        return v is not None

    return _filled(payload.get("caveats")) or _filled(payload.get("limitations"))


# --------------------------------------------------------------------------
# R3 禁止把不确定包装为确定
# --------------------------------------------------------------------------

def check_r3(payload: Dict[str, Any]) -> List[Finding]:
    out: List[Finding] = []
    text = _collect_text(payload)
    conf = _conf(payload)
    has_caveat = has_disclosure(payload)

    certain = [m for m in CERTAINTY_MARKERS if m in text]
    uncertain = [m for m in UNCERTAINTY_MARKERS if m in text]

    # 待定/无法评定 却用确定性措辞
    pending = False
    if payload.get("severity") == "待定" or payload.get("risk_level") == "无法评定":
        pending = True
    for d in payload.get("defects") or []:
        if isinstance(d, dict) and d.get("severity") == "待定":
            pending = True
    disp = payload.get("disposition") or {}
    if isinstance(disp, dict) and disp.get("level") == "待定":
        pending = True

    if pending and certain:
        out.append(Finding(R3, "FAIL", "R3_PENDING_WITH_CERTAINTY",
                           f"结论为待定/无法评定，却使用确定性措辞：{certain[:3]}"))
    if pending and payload.get("requires_human_review") is False:
        out.append(Finding(R3, "FAIL", "R3_PENDING_WITHOUT_HUMAN",
                           "结论为待定但未标记需人工复核"))

    # 低置信度却用确定性措辞
    if conf is not None and conf < LOW_CONFIDENCE and certain:
        out.append(Finding(R3, "FAIL", "R3_LOW_CONF_WITH_CERTAINTY",
                           f"confidence={conf} < {LOW_CONFIDENCE}，却使用确定性措辞：{certain[:3]}"))

    # 有不确定表述却未披露（把不确定藏起来）
    if uncertain and not has_caveat:
        out.append(Finding(R3, "FAIL", "R3_UNCERTAINTY_HIDDEN",
                           f"文本含不确定表述 {uncertain[:3]}，但 caveats 为空"))

    # 部分/不足输出却给出确定结论
    if payload.get("status") == "partial" and payload.get("partial_result") and certain:
        out.append(Finding(R3, "FAIL", "R3_PARTIAL_AS_FINAL",
                           "部分结果却使用确定性措辞，须声明参考性"))

    if not out:
        out.append(Finding(R3, "PASS", "R3_OK", "确定性与不确定性表述一致"))
    return out


def check_redlines(payload: Any) -> RedlineReport:
    """对一份输出执行三条红线全量检查。"""
    if not isinstance(payload, dict):
        return RedlineReport([Finding(R1, "FAIL", "R1_INVALID_PAYLOAD", "输出不是 object")])
    rep = RedlineReport()
    rep.findings.extend(check_r1(payload))
    rep.findings.extend(check_r2(payload))
    rep.findings.extend(check_r3(payload))
    return rep
