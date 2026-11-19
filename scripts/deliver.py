"""交付包生成与两期对比 CLI（W9，W7-A 起支持 core/full 档位）

两件会计师事务所真正需要、但此前只能手工做的事：

1. `package` —— 一键产出交付包（默认 core：9 件核心底稿+报告；`--profile full` 输出全部底稿）
2. `compare` —— 两期结果对比，出《整改跟踪对比表》

用法::

    # 1) 跑一次检查并打包（core 档：9 件核心，默认）
    python scripts/deliver.py package --case case.json --out 交付包/

    # 2) 交付全量底稿（含质量评分/看板/证据清单/管理层回复/内控制度）
    python scripts/deliver.py package --case case.json --out 交付包/ --profile full

    # 3) core 档额外输出内控量化看板
    python scripts/deliver.py package --case case.json --out 交付包/ --with-dashboard

    # 4) 对比两次检查结果（result JSON）
    python scripts/deliver.py compare --prev r1.json --curr r2.json

    # 5) 直接对比存档里的两个 case_id
    python scripts/deliver.py compare --prev-id <id1> --curr-id <id2>

档位口径（W7-A / R3 交付包瘦身）：
- ``core``（CLI 默认，客户交付最小集，9 件）：00 检查方案、01 RCM、02 穿行测试、
  03 抽样记录、04 缺陷认定表、05 整改建议书、06 整改验证报告、07 专项检查报告
  （政策雷达并入报告附录）、09 整改跟踪台账；另含 README.md 索引与 result.json。
  质量评分（12）、管理层回复（08）、内控制度（11）、证据清单（14）不随包出；
  13 看板需 ``--with-dashboard``。
- ``full``：保持 W9 以来的完整交付包（14 类底稿 + 14 证据清单 + 质量评分 + 看板等）。
- 兼容：``build_package(case, out_dir)`` 两参调用仍等价于 full（W9 回归测试依赖），
  客户命令行默认是 core —— 两处默认值不同是有意为之。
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


PROFILES = ("core", "full")
DEFAULT_PROFILE = "core"   # CLI 默认；客户只拿得到最小交付集

# core 档：9 件核心交付物（顺序即交付顺序；policy 并入 07 报告附录，不独立成文）
CORE_DOC_FILES = [
    ("00_检查方案", "scope"),
    ("01_风险控制矩阵", "rcm"),
    ("02_穿行测试底稿", "walkthrough"),
    ("03_抽样测试记录", "sampling"),
    ("04_缺陷认定表", "defect_table"),
    ("05_整改建议书", "remediation"),
    ("06_整改验证报告", "verification"),
    ("07_专项检查报告", "report"),
    ("09_整改跟踪台账", "tracker"),
]

# full 档：保持 W9 以来的完整交付包（先总览，再底稿，再结论，最后声明）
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

POLICY_APPENDIX_TITLE = "## 附录：政策雷达（详细提示）"
CORE_EMPTY_PLACEHOLDER = "（本次检查未生成该项内容）"


def _quality(result: Dict[str, Any], docs: Dict[str, str]) -> Dict[str, Any]:
    """质量评分（内部工作底稿；core 档不落盘，仅供 CLI/日志提示）。"""
    return result.get("quality") or assess(result, docs)


def _policy_appendix(docs: Dict[str, str]) -> str:
    """把政策雷达并入报告附录（core 档不再单独出 10_政策雷达提示.md）。"""
    body = (docs.get("policy") or "").strip() or "（本次无政策雷达提示）"
    return f"\n\n{POLICY_APPENDIX_TITLE}\n\n{body}\n"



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


def _write_text(out_dir: str, filename: str, body: str) -> str:
    path = os.path.join(out_dir, filename)
    with open(path, "w", encoding="utf-8") as f:
        f.write(body if body.endswith("\n") else body + "\n")
    return filename


def _write_evidence(out_dir: str, result: Dict[str, Any]) -> str:
    """证据清单：让复核方能逐条核对缺陷是否挂在真实证据上。"""
    reg = result.get("evidence_registry") or []
    ev_lines = ["# 证据清单", "",
                "| 证据编号 | 来源类型 | 内容摘要 | 已确认 |", "|---|---|---|---|"]
    for e in reg:
        ev_lines.append(f"| {e.get('evidence_id', '')} | {e.get('source_type', '')} "
                        f"| {str(e.get('content', ''))[:60]} | "
                        f"{'是' if e.get('confirmed') else '否'} |")
    return _write_text(out_dir, "14_证据清单.md", "\n".join(ev_lines) + "\n")


def _write_readme(out_dir: str, md_files: List[str], result: Dict[str, Any],
                  quality: Dict[str, Any], profile: str) -> str:
    summary = result.get("summary") or {}
    lines = ["# 内控专项检查交付包", ""]
    lines += [f"- {name}" for name in md_files]
    lines += [
        "",
        f"- 被检查单位：{summary.get('company') or (result.get('scope') or {}).get('company', '')}",
        f"- 有效性结论：{result.get('effectiveness_rating', '')}",
        f"- 缺陷：重大 {summary.get('major', 0)} / 重要 {summary.get('important', 0)} "
        f"/ 一般 {summary.get('general', 0)}",
    ]
    if profile == "full":
        lines += [
            f"- 产出质量评分：{quality.get('total')} —— {quality.get('verdict')}",
            "",
            "> 交付前请核对质量评分中的「待改进项」；标注〔制度库未收录〕的依据须人工核对原文。",
        ]
    else:
        lines += [
            "",
            "> 本包为 **core 交付最小集**：质量评分属内部工作底稿，不随包提供"
            "（见运行日志/控制台输出）；政策雷达已并入《07_专项检查报告》附录。",
            "> 标注〔制度库未收录〕的依据须人工核对原文；重大合规事项请以官方规则及专业人士意见为准。",
        ]
    return _write_text(out_dir, "README.md", "\n".join(lines) + "\n")


def build_package(case: Dict[str, Any], out_dir: str, profile: str = "full",
                  *, with_dashboard: bool = False) -> Dict[str, Any]:
    """跑一次检查并把交付物落盘。

    Args:
        case: 检查输入 case dict。
        out_dir: 输出目录（不存在会自动创建）。
        profile: ``"core"``（9 件核心，CLI 默认）/ ``"full"``（完整底稿包）。
            **Python API 默认 full**：W9 以来的既有调用方（含回归测试）两参调用
            即等价于 full；面向客户交付的命令行默认 core。
        with_dashboard: core 档是否额外输出 13_内控量化看板（full 档本就包含）。

    Returns:
        ``{"dir", "profile", "files", "md_files", "quality", "verdict", "rating"}``
    """
    profile = str(profile or DEFAULT_PROFILE).strip().lower()
    if profile not in PROFILES:
        raise ValueError(f"未知的交付包档位：{profile!r}（可选：{', '.join(PROFILES)}）")

    result = run_specialist_graph(dict(case))
    docs = _docs(result)
    quality = _quality(result, docs)
    os.makedirs(out_dir, exist_ok=True)

    md_files: List[str] = []
    if profile == "core":
        # 9 件核心：缺内容的也保留占位文件，保证交付包结构稳定（客户按清单核对）
        for fname, key in CORE_DOC_FILES:
            body = docs.get(key) or CORE_EMPTY_PLACEHOLDER
            if key == "report":
                body = body.rstrip() + _policy_appendix(docs)
            md_files.append(_write_text(out_dir, f"{fname}.md", body))
        if with_dashboard:
            dashboard = (docs.get("dashboard") or "").strip()
            if dashboard:
                md_files.append(_write_text(out_dir, "13_内控量化看板.md", dashboard))
    else:
        for fname, key in DOC_ORDER:
            body = docs.get(key) or ""
            if not body.strip():
                continue
            md_files.append(_write_text(out_dir, f"{fname}.md", body))
        md_files.append(_write_evidence(out_dir, result))

    _write_readme(out_dir, md_files, result, quality, profile)
    # 原始结果 JSON：便于二次加工与下一次对比
    with open(os.path.join(out_dir, "result.json"), "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1, default=str)

    return {
        "dir": out_dir,
        "profile": profile,
        "files": len(md_files) + 2,  # md + README.md + result.json
        "md_files": md_files,
        "quality": quality.get("total"),
        "verdict": quality.get("verdict"),
        "rating": result.get("effectiveness_rating", ""),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="内控专项检查：交付包生成与两期对比")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_pkg = sub.add_parser("package", help="跑检查并生成交付包（默认 core：9 件核心）")
    p_pkg.add_argument("--case", required=True, help="输入 case JSON 文件")
    p_pkg.add_argument("--out", required=True, help="输出目录")
    p_pkg.add_argument("--profile", choices=PROFILES, default=DEFAULT_PROFILE,
                       help="交付包档位：core=9 件核心（默认）；full=完整底稿包")
    p_pkg.add_argument("--with-dashboard", action="store_true",
                       help="core 档额外输出 13_内控量化看板（full 档本就包含）")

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
        info = build_package(case, args.out, args.profile,
                             with_dashboard=args.with_dashboard)
        print(f"交付包已生成：{info['dir']}（{info['files']} 个文件，档位 {info['profile']}）")
        print(f"有效性结论：{info['rating']}")
        if info["profile"] == "full":
            print(f"质量评分：{info['quality']}（{info['verdict']}）")
        else:
            # 质量评分属内部工作底稿：不随包交付，但要让交付人看得到
            print(f"内部质量评分（不随包交付）：{info['quality']}（{info['verdict']}）")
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
