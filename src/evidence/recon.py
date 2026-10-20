"""总账 / 银行对账的**确定性**解析（并入自 P0 版 Reader 子 Agent）。

为什么要有这个模块
------------------
不变式 I1 写着"每条缺陷都要挂在已采集证据上"，但在此之前，引擎能采集的证据
只有三种：问卷回答、上传文档名、访谈记录。**没有任何一条来自被检查方的账务数据**——
换句话说，"对账有没有做、做得对不对"这类问题，引擎只能听对方说。

对账差异是内控检查里最硬的证据之一：它不依赖自述，直接来自两套账的比对。

关于原 P0 版
------------
原 `reader.py` 的 `_read_balance_file` 是**模拟实现**（直接返回写死的测试数据，
源码注释写着"P0原型: 模拟解析CSV/Excel"）。因此移植的不是那 405 行，而是它的
算法骨架（差异匹配、原因分类、置信度），**真实的文件解析在本模块补齐**。

设计约束
--------
1. **差异是证据，不是缺陷**。对账有差异只说明"两套管不一致"，
   不能直接定性为内控缺陷，更不参与金额定级——那会重蹈"先猜金额再定级"的覆辙。
2. **不信任输入**。文件是不可信源，解析出的账户名必须消毒到 Schema 允许的字符
   （`[A-Za-z0-9._:-]`），中文科目名只保留编码部分；解析不出就记错误，不猜。
3. **输出强制过 Schema**（`gl_recon_reader`）。连错误输出也必须合规，
   这样下游永远不用处理"半个结果"。
4. 任何异常只降级不抛出：对账失败 = 这项证据没拿到，绝不能变成假证据。
"""

import csv
import os
import re
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from src.guardrails.schemas import validate_output

SCHEMA_NAME = "gl_recon_reader"

# 账户列候选表头（小写比对）
_ACCOUNT_HEADERS = (
    "account", "account_code", "code", "科目", "科目编码", "科目代码", "账户",
    "账户编码", "账号", "银行账号", "编号",
)
# 余额列候选表头
_BALANCE_HEADERS = (
    "balance", "amount", "ending_balance", "期末余额", "余额", "金额",
    "账面余额", "对账单余额", "银行余额",
)

# Schema 只允许 ASCII 安全字符，中文科目名必须落到编码上
_SAFE_ACCOUNT_RE = re.compile(r"[^A-Za-z0-9._:-]")
_SAFE_NOTE_RE = re.compile(r"[^A-Za-z0-9\s.,:;()_-]")

# 差异原因分类：沿用 P0 骨架，补齐中文科目关键词
_CAUSE_KEYWORDS = (
    ("temporal_cutoff", ("accru", "defer", "unreal", "fair value",
                         "预提", "计提", "递延", "待摊", "未实现", "公允价值")),
    ("reclass", ("reclass", "transfer", "intercompany", "interco",
                 "重分类", "内部往来", "关联", "调拨", "往来")),
    ("system_drift", ("fx", "foreign", "exchange", "rate",
                      "汇兑", "汇率", "外币", "折算")),
    ("duplicate", ("duplicate", "重复", "两笔", "重复入账")),
)


def _safe_account(raw: str, max_len: int = 64) -> str:
    """账户标识消毒：只保留 Schema 允许的字符。中文科目名会被剥掉汉字部分。"""
    s = _SAFE_ACCOUNT_RE.sub("", str(raw or "").strip())
    return s[:max_len]


def _safe_note(raw: str, max_len: int = 500) -> str:
    s = _SAFE_NOTE_RE.sub("", str(raw or "").strip())
    return s[:max_len]


def _to_number(raw: Any) -> Optional[float]:
    """余额解析：容忍千分位、货币符号、括号负数、空值。解析不出返回 None（不猜）。"""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip()
    if not s:
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    s = re.sub(r"[^\d.\-]", "", s.replace(",", ""))
    if s in ("", "-", ".", "-."):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _pick_columns(header: List[str]) -> Tuple[Optional[int], Optional[int]]:
    """从表头推断账户列与余额列。推断不出返回 (None, None)。"""
    norm = [str(h or "").strip().lower() for h in header]
    acc_idx = None
    bal_idx = None
    for i, h in enumerate(norm):
        if acc_idx is None and any(k in h for k in _ACCOUNT_HEADERS):
            acc_idx = i
        if bal_idx is None and any(k in h for k in _BALANCE_HEADERS):
            bal_idx = i
    if acc_idx is None and bal_idx is None and len(header) >= 2:
        # 无表头或表头识别不出：退化为前两列（账户, 余额）
        return 0, 1
    return acc_idx, bal_idx


def _rows_from_csv(path: str) -> List[List[str]]:
    for enc in ("utf-8-sig", "gbk", "utf-8"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                return [r for r in csv.reader(f) if r and any(c.strip() for c in r)]
        except UnicodeDecodeError:
            continue
    raise ValueError("csv decode failed")


def _rows_from_xlsx(path: str) -> List[List[str]]:
    from openpyxl import load_workbook  # 延迟导入：只在真用到 Excel 时依赖

    wb = load_workbook(path, read_only=True, data_only=True)
    ws = wb[wb.sheetnames[0]]
    out = []
    for row in ws.iter_rows(values_only=True):
        cells = ["" if c is None else str(c) for c in row]
        if any(c.strip() for c in cells):
            out.append(cells)
    wb.close()
    return out


def read_balance_file(path: str) -> Tuple[Dict[str, Dict], List[Dict[str, str]]]:
    """读取一份余额表（CSV / Excel），返回 ({账户: {name, balance}}, 错误清单)。

    真实实现，不是模拟：解析失败或列推断不出时返回空表 + 错误，**绝不猜数据**。
    """
    errors: List[Dict[str, str]] = []
    if not path or not os.path.exists(path):
        return {}, [{"error_type": "file_read_error", "message": "file not found"}]

    ext = os.path.splitext(path)[1].lower()
    try:
        rows = _rows_from_xlsx(path) if ext in (".xlsx", ".xlsm") else _rows_from_csv(path)
    except Exception as e:  # 解析失败必须降级，不能让整次检查挂掉
        return {}, [{"error_type": "parse_error", "message": _safe_note(str(e), 200)}]

    if not rows:
        return {}, [{"error_type": "parse_error", "message": "empty file"}]

    acc_idx, bal_idx = _pick_columns(rows[0])
    start = 1 if (acc_idx is not None and bal_idx is not None) else 0
    if acc_idx is None or bal_idx is None:
        return {}, [{"error_type": "parse_error",
                     "message": "cannot locate account/balance columns"}]

    data: Dict[str, Dict] = {}
    for r in rows[start:]:
        if max(acc_idx, bal_idx) >= len(r):
            continue
        code = _safe_account(r[acc_idx])
        bal = _to_number(r[bal_idx])
        if not code or bal is None:
            # 账户名纯中文、或余额解析不出 → 记一条错误，跳过（不猜）
            errors.append({
                "error_type": "parse_error",
                "message": _safe_note(f"skipped row: account={r[acc_idx]} balance={r[bal_idx]}", 200),
                "affected_account": code or None,
            })
            continue
        data[code] = {"name": str(r[acc_idx])[:120], "balance": bal}
    return data, errors


def _classify_cause(variance: float, account: str) -> str:
    """差异原因初判：基于科目名关键词 + 差异量级。判不出就 unknown（不猜）。"""
    a = (account or "").lower()
    for cause, kws in _CAUSE_KEYWORDS:
        if any(k in a for k in kws):
            return cause
    if abs(variance) < 1.0:
        return "timing"
    return "unknown"


def _confidence(cause: str, variance_percent: float) -> float:
    if cause == "unknown":
        return 0.3
    pct = abs(variance_percent)
    if pct < 0.1:
        return 0.9
    if pct < 1.0:
        return 0.7
    return 0.5


def _reconcile(gl: Dict[str, Dict], sub: Dict[str, Dict], threshold_pct: float,
               threshold_abs: float = 100.0) -> List[Dict[str, Any]]:
    breaks: List[Dict[str, Any]] = []
    for account in sorted(set(gl) | set(sub)):
        in_gl, in_sub = account in gl, account in sub
        g = float(gl.get(account, {}).get("balance", 0.0)) if in_gl else 0.0
        s = float(sub.get(account, {}).get("balance", 0.0)) if in_sub else 0.0

        if not in_gl or not in_sub:
            # 只有一方有：这是最强的一类差异，但仍只是"待核线索"
            bal = s if not in_gl else g
            breaks.append({
                "account": account,
                "gl_balance": g,
                "sub_balance": s,
                "variance": -bal if not in_gl else bal,
                "variance_percent": 100.0 if bal else 0.0,
                "suspected_cause": "missing",
                "confidence": 0.8,
                "notes": ("only in subledger" if not in_gl else "only in GL"),
            })
            continue

        variance = g - s
        pct = (variance / s * 100) if s else 0.0
        if abs(pct) > threshold_pct or abs(variance) > threshold_abs:
            cause = _classify_cause(variance, account)
            breaks.append({
                "account": account,
                "gl_balance": g,
                "sub_balance": s,
                "variance": variance,
                "variance_percent": round(pct, 4),
                "suspected_cause": cause,
                "confidence": _confidence(cause, pct),
                "notes": "difference between GL and subledger",
            })
    return breaks[:500]  # Schema 上限


def _error_output(task_id: str, asset_class: str, recon_date: Optional[str],
                  errors: List[Dict[str, str]]) -> Dict[str, Any]:
    """错误输出也必须符合 Schema —— 下游永远不必处理"半个结果"。"""
    out = {
        "task_id": _safe_account(task_id, 64) or "UNKNOWN",
        "asset_class": _safe_account(asset_class, 32) or "unknown",
        "status": "error",
        "breaks": [],
        "summary": {"total_accounts": 0, "matching_accounts": 0, "break_count": 0},
        "errors": errors[:50],
    }
    if recon_date:
        out["recon_date"] = recon_date
    ok, err = validate_output(out, SCHEMA_NAME)
    if not ok:
        return {
            "task_id": "UNKNOWN",
            "asset_class": "unknown",
            "status": "error",
            "breaks": [],
            "summary": {"total_accounts": 0, "matching_accounts": 0, "break_count": 0},
        }
    return out


def run_reconciliation(spec: Dict[str, Any]) -> Dict[str, Any]:
    """执行一次 GL / 银行对账。任何失败都降级为 status=error，不抛异常。

    spec 字段：
        task_id（必填，仅允许 [A-Za-z0-9_-]）
        gl_file / sub_file（必填，CSV 或 Excel 路径）
        asset_class（默认 cash）、recon_date（默认今天）、
        variance_threshold（差异率阈值，默认 0.01%）、
        variance_abs_threshold（绝对额阈值，默认 100）
    """
    task_id = _safe_account(str(spec.get("task_id") or ""), 64) or "RECON"
    asset_class = _safe_account(str(spec.get("asset_class") or "cash"), 32) or "cash"
    recon_date = str(spec.get("recon_date") or datetime.now().strftime("%Y-%m-%d"))
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", recon_date):
        recon_date = datetime.now().strftime("%Y-%m-%d")

    errors: List[Dict[str, str]] = []
    try:
        gl, e1 = read_balance_file(spec.get("gl_file") or "")
        sub, e2 = read_balance_file(spec.get("sub_file") or "")
        errors.extend(e1)
        errors.extend(e2)

        if not gl and not sub:
            errors.append({"error_type": "file_read_error",
                           "message": "both balance files unusable"})
            return _error_output(task_id, asset_class, recon_date, errors)

        threshold_pct = float(spec.get("variance_threshold") or 0.01)
        threshold_abs = float(spec.get("variance_abs_threshold") or 100.0)
        breaks = _reconcile(gl, sub, threshold_pct, threshold_abs)

        total_gl = sum(float(v.get("balance", 0.0)) for v in gl.values())
        total_sub = sum(float(v.get("balance", 0.0)) for v in sub.values())
        status = "partial" if errors else ("breaks_found" if breaks else "clean")

        out = {
            "task_id": task_id,
            "asset_class": asset_class,
            "recon_date": recon_date,
            "status": status,
            "total_gl_balance": round(total_gl, 2),
            "total_sub_balance": round(total_sub, 2),
            "total_variance": round(total_gl - total_sub, 2),
            "breaks": breaks,
            "summary": {
                "total_accounts": len(set(gl) | set(sub)),
                "matching_accounts": len(set(gl) & set(sub)) - len(breaks),
                "break_count": len(breaks),
                "material_break_count": len([b for b in breaks
                                             if abs(b["variance_percent"]) > threshold_pct]),
            },
        }
        if errors:
            out["errors"] = errors[:50]

        ok, err = validate_output(out, SCHEMA_NAME)
        if not ok:
            return _error_output(task_id, asset_class, recon_date,
                                 [{"error_type": "data_validation",
                                   "message": _safe_note("; ".join(err), 400)}])
        return out
    except Exception as e:  # 兜底：绝不让对账失败拖垮整次检查
        errors.append({"error_type": "unknown", "message": _safe_note(str(e), 300)})
        return _error_output(task_id, asset_class, recon_date, errors)


def run_all(specs: Any) -> List[Dict[str, Any]]:
    """批量执行；输入非列表或空一律返回空列表。"""
    if not isinstance(specs, list):
        return []
    return [run_reconciliation(s) for s in specs if isinstance(s, dict)]


def recon_evidence_ids(results: List[Dict[str, Any]]) -> List[str]:
    """把对账差异转成证据 ID，供缺陷挂载（Critic 会校验 ID 是否真实存在）。"""
    ids: List[str] = []
    for r in results or []:
        if not isinstance(r, dict):
            continue
        tid = r.get("task_id", "RECON")
        for i, b in enumerate(r.get("breaks") or [], 1):
            ids.append(f"RECON:{tid}:{i}")
    return ids
