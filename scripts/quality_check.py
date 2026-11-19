"""
产出质量自检 CLI

对一次检查的产出打分，作为交付前的最后一道闸门：分不够就不该把报告交给客户。

用法::

    # 用内置场景自检（无外部依赖）
    python scripts/quality_check.py

    # 用 JSON 案例文件
    python scripts/quality_check.py --case case.json

    # 只输出总分（便于 CI 断言）
    python scripts/quality_check.py --quiet
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import bootstrap  # noqa: E402

# 先加载 .env，再导入会读取环境变量的模块（LLM key / 模型名等在 import 时求值）
bootstrap()

from src.ic_specialist.director import run_specialist_check          # noqa: E402
from src.ic_specialist import templates as T                          # noqa: E402
from src.metrics.quality import assess, render_markdown               # noqa: E402

# 内置自检场景：覆盖"好/中/差"三档，用于回归看护
BUILTIN_CASES = {
    "零输入（应判定不可交付）": {},
    "低覆盖（应判定需补充）": {
        "company": "甲公司",
        "questionnaire": {"segregation_of_duties": "否", "it_access_review": "无"},
    },
    "合同管理专项（应判定可交付）": {
        "company": "甲公司",
        "check_domains": ["contract"],
        "questionnaire": {k: "否" for k in (
            "contract_sign_authority", "seal_management", "contract_legal_review",
            "contract_register", "contract_performance_monitor")},
    },
    "多域专项（应判定可交付）": {
        "company": "乙公司",
        "check_domains": ["org_structure", "hr_payroll"],
        "questionnaire": {k: "否" for k in (
            "major_decision_collective", "board_ic_oversight", "authority_matrix",
            "job_responsibility_doc", "internal_audit_independence",
            "key_post_rotation", "payroll_independent_review",
            "performance_appraisal", "exit_handover_control",
            "key_post_background_check")},
        "uploaded_files": ["内控手册.pdf"],
    },
}


def _render_docs(result: Dict[str, Any]) -> Dict[str, str]:
    docs = {
        "scope": T.render_scope_markdown(result.get("scope", {})),
        "rcm": T.render_rcm_markdown(result.get("rcm", [])),
        "walkthrough": T.render_walkthrough_markdown(result.get("walkthrough", [])),
        "sampling": T.render_sampling_markdown(result.get("sampling", [])),
        "defect_table": T.render_defect_table_markdown(result.get("defect_table", [])),
        "remediation": T.render_remediation_markdown(result.get("remediation_measures", [])),
        "verification": T.render_verification_markdown(result.get("verification", {})),
        "report": T.render_report_markdown(result),
    }
    if result.get("ic_system_doc"):
        docs["ic_system"] = T.render_ic_system_markdown(result["ic_system_doc"])
    return docs


def run(case: Dict[str, Any]) -> Dict[str, Any]:
    result = run_specialist_check(case)
    return assess(result, _render_docs(result))


def main() -> int:
    ap = argparse.ArgumentParser(description="内控检查产出质量自检")
    ap.add_argument("--case", help="JSON 案例文件路径；不传则跑内置场景")
    ap.add_argument("--quiet", action="store_true", help="只输出总分")
    ap.add_argument("--min", type=float, default=0.0,
                    help="最低可接受总分，低于则退出码为 1（用于 CI）")
    args = ap.parse_args()

    if args.case:
        with open(args.case, "r", encoding="utf-8") as f:
            cases = {"自定义案例": json.load(f)}
    else:
        cases = BUILTIN_CASES

    worst = 100.0
    for name, case in cases.items():
        rep = run(case)
        worst = min(worst, rep["total"])
        if args.quiet:
            print(f"{rep['total']}\t{rep['verdict']}\t{name}")
            continue
        print(f"\n{'=' * 60}\n{name}\n{'=' * 60}")
        print(render_markdown(rep))

    if args.min and worst < args.min:
        print(f"\n最低分为 {worst}，低于门槛 {args.min}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
