"""交付包生成与两期对比 CLI（W9）

两件会计师事务所真正需要、但此前只能手工做的事：

1. `package` —— 一键产出完整交付包（目录 + 全部底稿/报告 + 质量评分 + 证据清单）
2. `compare` —— 两期结果对比，出《整改跟踪对比表》

用法::

    # 1) 跑一次检查并打包（case.json 为输入）
    python scripts/deliver.py package --case case.json --out 交付包/

    # 2) 对比两次检查结果（result JSON）
    python scripts/deliver.py compare --prev r1.json --curr r2.json

    # 3) 直接对比存档里的两个 case_id
    python scripts/deliver.py compare --prev-id <id1> --curr-id <id2>
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import bootstrap  # noqa: E402

# 先加载 .env，再导入会读取环境变量的模块（LLM key / 模型名等在 import 时求值）
bootstrap()

from src.ic_specialist import templates as T                      # noqa: E402
from src.graph.specialist_workflow import run_specialist_graph    # noqa: E402
from src.metrics.quality import assess, render_markdown           # noqa: E402
from src.persistence.compare import (                             # noqa: E402
    compare_results, render_compare_markdown)


# 交付包内文件顺序：先总览，再底稿，再结论，最后声明
DOC_ORDER = [
    ("00_检查方案", "scope"),
    ("01_风险控制矩阵", "rcm"),
    ("02_穿行测试底稿", "walkthrough"),
    ("03_抽样测试记录", "sampling"),
    ("04_缺陷认定表", "defect_table"),
    ("05_整改建议书", "remediation"),
    ("06_整改验证报告", "verification"),
    ("07_专项检查报告", "report"),
    ("08_管理层回复函", "mgmt_response"),
    ("09_整改跟踪台账", "tracker"),
    ("10_政策雷达提示", "policy"),
    ("11_内控制度", "ic_system"),
    ("12_产出质量评分", "quality"),
    ("13_内控量化看板", "dashboard"),
]


def _docs(result: Dict[str, Any]) -> Dict[str, str]:
    docs: Dict[str, str] = {
        "scope": T.render_scope_markdown(result.get("scope") or {}),
        "rcm": T.render_rcm_markdown(result.get("rcm") or []),
        "walkthrough": T.render_walkthrough_markdown(result.get("walkthrough") or []),
        "sampling": T.render_sampling_markdown(result.get("sampling") or []),
        "defect_table": T.render_defect_table_markdown(result.get("defect_table") or []),
        "remediation": T.render_remediation_markdown(result.get("remediation_measures") or []),
        "verification": T.render_verification_markdown(result.get("verification") or {}),
        "report": result.get("docs", {}).get("report") or T.render_report_markdown(result),
    }
    d = result.get("docs") or {}
    for k in ("mgmt_response", "tracker", "policy", "ic_system", "quality", "dashboard"):
        if d.get(k):
            docs[k] = d[k]
    return docs


def build_package(case: Dict[str, Any], out_dir: str) -> Dict[str, Any]:
    """跑一次检查并把全部交付物落盘。"""
    result = run_specialist_graph(dict(case))
    docs = _docs(result)
    quality = result.get("quality") or assess(result, docs)
    os.makedirs(out_dir, exist_ok=True)

    index: List[str] = ["# 内控专项检查交付包", ""]
    for fname, key in DOC_ORDER:
        body = docs.get(key) or ""
        if not body.strip():
            continue
        path = os.path.join(out_dir, f"{fname}.md")
        with open(path, "w", encoding="utf-8") as f:
            f.write(body)
        index.append(f"- {fname}.md")

    # 证据清单：让复核方能逐条核对缺陷是否挂在真实证据上
    reg = result.get("evidence_registry") or []
    ev_lines = ["# 证据清单", "",
                "| 证据编号 | 来源类型 | 内容摘要 | 已确认 |", "|---|---|---|---|"]
    for e in reg:
        ev_lines.append(f"| {e.get('evidence_id','')} | {e.get('source_type','')} "
                        f"| {str(e.get('content',''))[:60]} | {'是' if e.get('confirmed') else '否'} |")
    with open(os.path.join(out_dir, "14_证据清单.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(ev_lines) + "\n")
    index.append("- 14_证据清单.md")

    summary = result.get("summary") or {}
    idx = index + [
        "",
        f"- 被检查单位：{summary.get('company') or (result.get('scope') or {}).get('company', '')}",
        f"- 有效性结论：{result.get('effectiveness_rating', '')}",
        f"- 缺陷：重大 {summary.get('major', 0)} / 重要 {summary.get('important', 0)} "
        f"/ 一般 {summary.get('general', 0)}",
        f"- 产出质量评分：{quality.get('total')} —— {quality.get('verdict')}",
        "",
        "> 交付前请核对质量评分中的「待改进项」；标注〔制度库未收录〕的依据须人工核对原文。",
    ]
    with open(os.path.join(out_dir, "README.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(idx) + "\n")
    # 原始结果 JSON：便于二次加工与下一次对比
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, default=str)

    return {"dir": out_dir, "files": len([1 for _, k in DOC_ORDER if (docs.get(k) or '').strip()]) + 3,
            "quality": quality.get("total"), "verdict": quality.get("verdict"),
            "rating": result.get("effectiveness_rating", "")}


def main() -> int:
    ap = argparse.ArgumentParser(description="内控专项检查：交付包生成与两期对比")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pkg = sub.add_parser("package", help="跑检查并生成完整交付包")
    p_pkg.add_argument("--case", required=True, help="输入 case JSON 文件")
    p_pkg.add_argument("--out", required=True, help="输出目录")

    p_cmp = sub.add_parser("compare", help="两期检查对比")
    p_cmp.add_argument("--prev", help="上期 result JSON")
    p_cmp.add_argument("--curr", help="本期 result JSON")
    p_cmp.add_argument("--prev-id", help="上期 case_id（读存档）")
    p_cmp.add_argument("--curr-id", help="本期 case_id（读存档）")
    p_cmp.add_argument("--out", help="输出 Markdown 文件（默认打印）")

    args = ap.parse_args()

    if args.cmd == "package":
        with open(args.case, "r", encoding="utf-8") as f:
            case = json.load(f)
        info = build_package(case, args.out)
        print(f"交付包已生成：{info['dir']}（{info['files']} 个文件）")
        print(f"有效性结论：{info['rating']}　质量评分：{info['quality']}（{info['verdict']}）")
        return 0

    if args.cmd == "compare":
        if args.prev_id and args.curr_id:
            from src.persistence import get_store
            st = get_store()
            prev, curr = st.get_case(args.prev_id), st.get_case(args.curr_id)
            if not prev or not curr:
                print("案例不存在", file=sys.stderr)
                return 2
            rp, rc = prev.get("result") or {}, curr.get("result") or {}
            pl = (prev.get("created_at") or "上期")[:10]
            cl = (curr.get("created_at") or "本期")[:10]
        else:
            if not (args.prev and args.curr):
                print("须提供 --prev/--curr 或 --prev-id/--curr-id", file=sys.stderr)
                return 2
            with open(args.prev, "r", encoding="utf-8") as f:
                rp = json.load(f)
            with open(args.curr, "r", encoding="utf-8") as f:
                rc = json.load(f)
            pl, cl = os.path.basename(args.prev), os.path.basename(args.curr)
        cmp_ = compare_results(rp, rc, pl, cl)
        md = render_compare_markdown(cmp_)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                f.write(md)
            print(f"已写入 {args.out}")
        else:
            print(md)
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
