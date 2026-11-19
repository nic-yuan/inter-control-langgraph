"""Excel 台账导出（W7-A）—— 缺陷台账 / 整改跟踪表。

背景
----
交付包此前只有 Markdown 底稿；事务所真正往下派活时用的是 Excel 台账（筛选、排序、
逐条跟踪整改状态）。本模块用 openpyxl 生成两类 .xlsx：

- ``export_defect_ledger(results)``：缺陷台账（多案例/单案例一张表），列：
  案例ID / 公司 / 缺陷编号 / 领域 / 等级 / 类型 / 描述 / 依据 / 责任 / 时限 / 状态；
- ``export_rectification_tracker(results_or_case)``：整改跟踪表，列：
  缺陷编号 / 措施 / 责任 / 时限 / 验证状态 / 闭环日期。

设计约束
--------
1. 输入容错：支持直接传 ``run_specialist_check`` / ``run_specialist_graph`` 的 result
   dict、存库案例 dict（含 ``result_json``/``result``）、以及它们的 list；
   单案例直接传 dict 也可。
2. **空数据不抛错**：返回只有表头的合法 xlsx（下游汇总脚本不应因"本期无缺陷"崩溃）。
3. 单元格值做类型归一（datetime/date → ISO 日期串、dict/list → JSON 串、None → 空），
   避免 openpyxl 因非法类型报错；数字保持数字。
4. 表头深色底白字、冻结首行、列宽按内容自适应（中文按 2 列宽估算）。
"""

from __future__ import annotations

import json
from datetime import date, datetime
from io import BytesIO
from typing import Any, Dict, Iterable, List, Sequence

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# 表头样式：与报告同一主色（深蓝 #0C447C）
HEADER_FILL = PatternFill("solid", fgColor="0C447C")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=10)
HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=False)

DEFECT_COLUMNS: List[str] = [
    "案例ID", "公司", "缺陷编号", "领域", "等级", "类型",
    "描述", "依据", "责任", "时限", "状态",
]
TRACKER_COLUMNS: List[str] = [
    "缺陷编号", "措施", "责任", "时限", "验证状态", "闭环日期",
]

# 长文本列：按内容自适应时给较大上限，并允许换行
_WIDTH_CAP = 50
_WIDTH_MIN = 8


# ---------------------------------------------------------------------------
# 输入归一化
# ---------------------------------------------------------------------------

def _cell(value: Any) -> Any:
    """把任意值归一成 openpyxl 可安全写入的单元格值。"""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M")
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, (int, float)):
        return value
    if isinstance(value, (dict, list, tuple)):
        try:
            return json.dumps(value, ensure_ascii=False, default=str)
        except (TypeError, ValueError):
            return str(value)
    return str(value)


def _parse_result_field(raw: Any) -> Dict[str, Any]:
    """存库案例的 result_json 可能是 JSON 字符串、也可能是已解析 dict。"""
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            return parsed if isinstance(parsed, dict) else {}
        except (json.JSONDecodeError, TypeError):
            return {}
    return {}


def _normalize_cases(results_or_case: Any) -> List[Dict[str, Any]]:
    """把各种输入形态归一成 [{case_id, company, result}]。"""
    if results_or_case is None:
        return []
    items = results_or_case if isinstance(results_or_case, (list, tuple)) else [results_or_case]
    cases: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        # 存库案例：{"id": ..., "company": ..., "result_json": "{...}"}
        inner = _parse_result_field(item.get("result_json") or item.get("result"))
        result = inner or item
        case_id = _cell(item.get("case_id") or item.get("id") or result.get("case_id") or "")
        company = _cell(item.get("company") or (item.get("summary") or {}).get("company")
                        or result.get("company")
                        or (result.get("summary") or {}).get("company") or "")
        cases.append({"case_id": case_id, "company": company, "result": result})
    return cases


def _remediation_by_defect(result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for m in result.get("remediation_measures") or []:
        if not isinstance(m, dict):
            continue
        key = str(m.get("defect_id") or "").strip()
        if key:
            out[key] = m
    return out


def _verification_by_remediation(result: Dict[str, Any]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    rows = ((result.get("verification") or {}).get("rows") or []) if isinstance(
        result.get("verification"), dict) else []
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = str(row.get("id") or "").strip()
        if key:
            out[key] = row
    return out


# ---------------------------------------------------------------------------
# 样式与写表
# ---------------------------------------------------------------------------

def _display_width(text: Any) -> int:
    """终端/Excel 估算宽度：CJK 字符按 2 计。"""
    s = str(text or "")
    width = 0
    for ch in s:
        width += 2 if ord(ch) > 0x2E80 else 1
    return width


def _write_table(ws, columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> int:
    """写表头 + 数据行，返回数据行数。"""
    for col_idx, title in enumerate(columns, start=1):
        cell = ws.cell(row=1, column=col_idx, value=title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = HEADER_ALIGN

    widths = [max(_display_width(c), _WIDTH_MIN) for c in columns]
    row_count = 0
    for row_idx, row in enumerate(rows, start=2):
        row_count += 1
        for col_idx, value in enumerate(row, start=1):
            safe = _cell(value)
            cell = ws.cell(row=row_idx, column=col_idx, value=safe)
            cell.alignment = Alignment(vertical="top", wrap_text=isinstance(safe, str)
                                       and _display_width(safe) > _WIDTH_CAP)
            widths[col_idx - 1] = max(widths[col_idx - 1], min(_display_width(safe), _WIDTH_CAP))

    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = max(_WIDTH_MIN, min(width + 2, _WIDTH_CAP + 4))
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(columns))}{max(1, row_count + 1)}"
    return row_count


def _save_workbook(wb: Workbook) -> bytes:
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# 公开接口
# ---------------------------------------------------------------------------

def export_defect_ledger(results: Any) -> bytes:
    """导出缺陷台账 .xlsx（多案例合并到一张表，按案例分组顺序排列）。

    Args:
        results: 单个 result dict / 存库案例 dict，或它们的 list。

    Returns:
        .xlsx 文件字节串；无数据时返回只有表头的合法工作簿（不抛错）。
    """
    cases = _normalize_cases(results)
    rows: List[List[Any]] = []
    for case in cases:
        result = case["result"]
        remediation = _remediation_by_defect(result)
        verification = _verification_by_remediation(result)
        for defect in result.get("defect_table") or []:
            if not isinstance(defect, dict):
                continue
            defect_id = _cell(defect.get("id"))
            rem = remediation.get(str(defect.get("id") or "").strip()) or {}
            ver = verification.get(str(rem.get("id") or "").strip()) or {}
            status = _cell(ver.get("status") or defect.get("status")
                           or ("待整改/验证" if rem else ""))
            rows.append([
                case["case_id"],
                case["company"],
                defect_id,
                _cell(defect.get("area")),
                _cell(defect.get("severity")),
                _cell(defect.get("defect_type")),
                _cell(defect.get("description")),
                _cell(defect.get("basis")),
                _cell(rem.get("responsible")),
                _cell(rem.get("deadline")),
                status,
            ])

    wb = Workbook()
    ws = wb.active
    ws.title = "缺陷台账"
    _write_table(ws, DEFECT_COLUMNS, rows)
    return _save_workbook(wb)


def export_rectification_tracker(results_or_case: Any) -> bytes:
    """导出整改跟踪表 .xlsx。

    单案例 → 一个 sheet（整改跟踪表）；多案例 → 每案例一个 sheet，避免不同案例
    的缺陷编号（D-01）互相混淆。

    Args:
        results_or_case: 单案例 result/存库案例 dict，或 list。

    Returns:
        .xlsx 文件字节串；无整改数据时返回只有表头的合法工作簿（不抛错）。
    """
    cases = _normalize_cases(results_or_case)
    if not cases:
        wb = Workbook()
        _write_table(wb.active, TRACKER_COLUMNS, [])
        wb.active.title = "整改跟踪表"
        return _save_workbook(wb)

    wb = Workbook()
    wb.remove(wb.active)
    multiple = len(cases) > 1
    for idx, case in enumerate(cases, start=1):
        result = case["result"]
        rows: List[List[Any]] = []
        defects = {_cell(d.get("id")): d for d in (result.get("defect_table") or [])
                   if isinstance(d, dict)}
        verification = _verification_by_remediation(result)
        for rem in result.get("remediation_measures") or []:
            if not isinstance(rem, dict):
                continue
            defect_id = _cell(rem.get("defect_id"))
            ver = verification.get(str(rem.get("id") or "").strip()) or {}
            closed_at = _cell(ver.get("closed_at") or ver.get("closed_date")
                              or ver.get("actual_date") or "")
            rows.append([
                defect_id,
                _cell(rem.get("measure")),
                _cell(rem.get("responsible")),
                _cell(rem.get("deadline")),
                _cell(ver.get("status") or "待整改/验证"),
                closed_at,
            ])
        # 没有整改措施但有缺陷时，也保留缺陷行（措施留空），避免"漏项=已整改"
        if not rows:
            for defect in defects.values():
                rows.append([
                    _cell(defect.get("id")),
                    _cell(defect.get("remediation") or ""),
                    "",
                    "",
                    "待整改/验证",
                    "",
                ])
        title = f"整改跟踪表_{case['case_id'][:8]}" if multiple and case["case_id"] else (
            f"整改跟踪表_{idx}" if multiple else "整改跟踪表")
        ws = wb.create_sheet(title=str(title)[:31])
        _write_table(ws, TRACKER_COLUMNS, rows)
    return _save_workbook(wb)
