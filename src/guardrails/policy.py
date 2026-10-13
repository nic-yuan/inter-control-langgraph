"""护栏统一入口（W2）。

把「Schema 契约校验」+「三条红线检查」合并为一次 screen()，输出可落盘、可展示、
可断言的结果。W3 的 `chat_json()` 出口与报告落盘前闸门都挂在这里。

用法：
    from src.guardrails import screen
    rep = screen(payload)
    if not rep["passed"]:
        ...  # 打回或升人工
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from .redlines import Finding, RedlineReport, check_redlines
from .schemas import validate_output


def screen(payload: Any, output_type: str = "",
           *, require_schema: bool = True) -> Dict[str, Any]:
    """对一份输出做完整护栏筛查。

    Args:
        payload: 待检查的输出字典
        output_type: 显式指定 Schema；留空时取 payload["output_type"]
        require_schema: False 时 Schema 缺失只记 warning，不直接判失败
    Returns:
        {
          "passed": bool,                 # 可否出街
          "output_type": str,
          "schema_ok": bool,
          "schema_errors": [...],
          "redlines": {"R1_...": "PASS"/"FAIL"/"NOT_CHECKED", ...},
          "findings": [Finding...],
          "blocking": [...],              # 阻塞项清单（人类可读），供报告"护栏声明"章节引用
        }
    """
    ot = output_type or (payload.get("output_type") if isinstance(payload, dict) else "") or ""
    schema_ok, schema_errors = validate_output(payload, ot) if isinstance(payload, dict) else (False, ["payload 不是 object"])

    report: RedlineReport = check_redlines(payload)
    by_redline = report.by_redline()

    blocking: List[str] = []
    if not schema_ok:
        if require_schema or ot:
            blocking.append("输出未通过 Schema 契约校验：" + "；".join(schema_errors[:5]))
    for rl, res in by_redline.items():
        if res == "FAIL":
            codes = sorted({f.code for f in report.findings if f.redline == rl and f.result == "FAIL"})
            blocking.append(f"{rl} 未通过（{', '.join(codes)}）")

    return {
        "passed": not blocking,
        "output_type": ot,
        "schema_ok": schema_ok,
        "schema_errors": schema_errors,
        "redlines": by_redline,
        "findings": [f.as_dict() for f in report.findings],
        "blocking": blocking,
    }


def redline_checks_payload(payload: Any) -> List[Dict[str, Any]]:
    """生成 specialist_report.schema.json 中 guardrails.redline_checks 所需的条目。"""
    rep = check_redlines(payload)
    out = []
    for rl, res in rep.by_redline().items():
        detail = ""
        fails = [f for f in rep.findings if f.redline == rl and f.result == "FAIL"]
        if fails:
            detail = "；".join(f"{f.code}: {f.detail}" for f in fails[:3])
        out.append({"redline": rl, "result": res, "detail": detail or None})
    return out


GUARDRAILS_STATEMENT = (
    "【AI护栏声明】"
    "1. 本报告由内控审计智能体生成，仅供内部参考，不构成审计意见或鉴证结论；"
    "2. 智能体不执行任何审批、签发或账务调整，所有定性结论与处置决定须经人工复核；"
    "3. 缺陷识别基于已获取的资料与抽样结果，不保证 100% 覆盖，未覆盖部分不视为无缺陷；"
    "4. 人是最终责任人，请审慎复核后使用。"
)


def with_guardrails(payload: Dict[str, Any]) -> Dict[str, Any]:
    """把护栏声明与红线检查结果写入输出（原地修改并返回）。

    用于报告落盘前的统一装配，保证每份输出都带护栏声明。
    """
    if not isinstance(payload, dict):
        return payload
    gr = payload.get("guardrails")
    if not isinstance(gr, dict):
        gr = {}
    gr.setdefault("statement", GUARDRAILS_STATEMENT)
    gr.setdefault("redline_checks", redline_checks_payload(payload))
    payload["guardrails"] = gr
    return payload
