"""
端到端验收脚本（W8）

跑通"真实用法"而非单元路径：从 case 进 → 图链路 → 报告渲染 → 安全总闸 → 质量评分。
每个场景声明一组必须成立的不变式，任一不成立即该场景失败。

不变式（这是"成熟产品"的最低要求，不是可选项）：
  I1 每条缺陷都能挂到已采集证据（无据定性 = 编造）
  I2 每条缺陷的依据要么可回溯制度库原文，要么明确标注未收录（不得冒充已核验）
  I3 缺陷定级口径已披露（定量/定性），未量化时不得出现凭空金额
  I4 结论与输入充分性一致（不足时必须"无法评定"，不得"有效"）
  I5 报告必备章节齐全
  I6 安全总闸已封印；合规场景不得 escalate
  I7 专项检查只产出声明域内的缺陷
  I8 质量分达到交付门槛（仅对充分输入场景）

用法::

    python scripts/e2e_check.py            # 跑全部场景
    python scripts/e2e_check.py --quiet    # 只输出汇总
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import bootstrap  # noqa: E402

# 先加载 .env，再导入会读取环境变量的模块（LLM key / 模型名等在 import 时求值）
bootstrap()

from src.graph.specialist_workflow import run_specialist_graph            # noqa: E402
from src.ic_specialist import templates as T                              # noqa: E402
from src.metrics.quality import assess                                    # noqa: E402
from src.safety.gate import gate_output, GatePolicy                       # noqa: E402
from src.knowledge.defect_grading import resolve_basis                    # noqa: E402

CONTRACT = ["contract_sign_authority", "seal_management", "contract_legal_review",
            "contract_register", "contract_performance_monitor"]
ASSETS = ["inventory_periodic_count", "inventory_custody_separation",
          "inventory_impairment_review", "inventory_doc_control",
          "fixed_asset_ledger", "fixed_asset_count",
          "asset_disposal_approval", "asset_depreciation_policy"]
GUARANTEE = ["guarantee_authorization", "guarantee_credit_investigation",
             "guarantee_register", "guarantee_counter_secure",
             "guarantee_recovery_process"]
ORG = ["major_decision_collective", "board_ic_oversight", "authority_matrix",
       "job_responsibility_doc", "internal_audit_independence"]


def _neg(keys) -> Dict[str, str]:
    return {k: "否" for k in keys}


SCENARIOS: List[Tuple[str, Dict[str, Any], Dict[str, Any]]] = [
    (
        "S1 跨境电商·通用控制专项",
        {
            "company": "宁波某跨境电子商务有限公司",
            "business_type": "跨境-Temu半托管合规",
            "check_domains": ["core_controls"],
            "questionnaire": {
                "supplier_qualification": "采购经理直接定，无准入评审",
                "segregation_of_duties": "否",
                "vat_registration": "未注册",
                "refund_second_check": "否",
                "cross_border_fx_compliance": "没有",
                "platform_sla_monitor": "否",
                "ip_screening": "否",
                "data_security_control": "否",
                "it_access_review": "无",
                "it_change_approval": "无",
                "fraud_whistleblower": "无",
                "management_override_risk": "否",
            },
        },
        {"min_quality": 80.0, "expect_findings_gt": 0},
    ),
    (
        "S2 制造业·资产管理专项",
        {"company": "苏州某精密制造有限公司", "business_type": "制造业-精密制造",
         "check_domains": ["assets"], "questionnaire": _neg(ASSETS)},
        {"min_quality": 80.0, "expect_findings_gt": 0},
    ),
    (
        "S3 央企·治理与担保专项",
        {"company": "某中央企业集团", "business_type": "央企集团管控",
         "check_domains": ["org_structure", "guarantee"],
         "questionnaire": _neg(ORG + GUARANTEE)},
        {"min_quality": 80.0, "expect_findings_gt": 0},
    ),
    (
        "S4 合同管理专项·含文档与访谈佐证",
        {"company": "杭州某科技有限公司", "business_type": "通用",
         "check_domains": ["contract"],
         "questionnaire": _neg(CONTRACT),
         "uploaded_files": {"合同管理制度.pdf": "公司合同管理制度：合同须经法务会签…"},
         "interview_records": [{"question": "合同用章是否登记？", "answer": "无登记"}]},
        {"min_quality": 80.0, "expect_findings_gt": 0},
    ),
    (
        "S5 从零建制度（无现有内控）",
        {"company": "某初创跨境电商", "business_type": "跨境-Temu半托管合规",
         "has_existing_system": False, "check_domains": ["core_controls"],
         "questionnaire": {"supplier_qualification": "无", "segregation_of_duties": "否",
                           "vat_registration": "未注册", "ip_screening": "否",
                           "fraud_whistleblower": "无", "it_access_review": "无",
                           "data_security_control": "否", "platform_sla_monitor": "否"}},
        {"min_quality": 80.0, "expect_ic_built": True},
    ),
    (
        "S6 零输入（必须拒绝下结论）",
        {"company": "某公司", "business_type": "通用", "questionnaire": {}},
        {"expect_rating": "无法评定", "min_quality": 0.0},
    ),
    (
        "S7 整改闭环（提交证据后复测）",
        {"company": "宁波某公司", "business_type": "通用",
         "check_domains": ["contract"],
         "questionnaire": _neg(CONTRACT),
         "has_existing_system": True,
         "remediation_evidence": {"M01": "已修订合同管理制度并发布"}},
        {"min_quality": 80.0, "expect_closed_gt": 0},
    ),
]


def _docs(result: Dict[str, Any]) -> Dict[str, str]:
    d = {
        "scope": T.render_scope_markdown(result.get("scope") or {}),
        "rcm": T.render_rcm_markdown(result.get("rcm") or []),
        "walkthrough": T.render_walkthrough_markdown(result.get("walkthrough") or []),
        "sampling": T.render_sampling_markdown(result.get("sampling") or []),
        "defect_table": T.render_defect_table_markdown(result.get("defect_table") or []),
        "remediation": T.render_remediation_markdown(result.get("remediation_measures") or []),
        "verification": T.render_verification_markdown(result.get("verification") or {}),
        "report": T.render_report_markdown(result),
    }
    if result.get("ic_system_doc"):
        d["ic_system"] = T.render_ic_system_markdown(result["ic_system_doc"])
    return d


def check_invariants(result: Dict[str, Any], expect: Dict[str, Any]) -> List[str]:
    failures: List[str] = []
    defects = result.get("defect_table") or []
    registry = {e.get("evidence_id") for e in (result.get("evidence_registry") or [])
                if isinstance(e, dict)}

    for d in defects:
        desc = str(d.get("description") or "")[:30]
        # I1 证据链
        ids = d.get("evidence_ids") or []
        if not any(i in registry for i in ids):
            failures.append(f"I1 缺陷未挂已采集证据：{desc}")
        # I2 依据可回溯
        ref = d.get("basis_ref") or {}
        if not (ref.get("verified") and ref.get("doc_id")):
            if not (ref.get("note") and "未收录" in ref["note"]):
                failures.append(f"I2 依据既未核验也未标注未收录：{desc}")
        # I3 定级口径
        if not d.get("severity_basis"):
            failures.append(f"I3 缺陷缺少定级口径：{desc}")
        if not d.get("loss_quantified") and d.get("loss_amount"):
            failures.append(f"I3 未量化却有金额（凭空定级）：{desc}")

    # I4 结论与充分性一致
    suf = result.get("input_sufficiency") or {}
    rating = result.get("effectiveness_rating")
    if not suf.get("can_conclude", True) and rating == "有效":
        failures.append("I4 输入不足却给出『有效』结论")
    if expect.get("expect_rating") and rating != expect["expect_rating"]:
        failures.append(f"I4 结论应为 {expect['expect_rating']}，实际 {rating}")

    # I7 域隔离
    domains = result.get("check_domains") or []
    if expect.get("expect_domains"):
        if sorted(domains) != sorted(expect["expect_domains"]):
            failures.append(f"I7 检查域不符：{domains}")

    return failures


def run_scenario(name: str, case: Dict[str, Any], expect: Dict[str, Any]) -> Dict[str, Any]:
    result = run_specialist_graph(dict(case))
    docs = _docs(result)
    quality = assess(result, docs)
    gate = gate_output({**result, "defects": result.get("defect_table") or [],
                        "output_type": "specialist_result"},
                       policy=GatePolicy(fail_mode="annotate"))

    failures = check_invariants(result, expect)
    # I5
    missing = [k for k in ("scope", "defect_table", "remediation", "report")
               if not (docs.get(k) or "").strip()]
    if missing:
        failures.append(f"I5 报告缺少必备章节：{missing}")
    # I6
    if not gate.sealed:
        failures.append("I6 输出未封印")
    if gate.critic and gate.critic.review_status == "escalate_to_human":
        failures.append(f"I6 Critic 升人工：{gate.critic.human_review_reason[:60]}")
    # I8 + 场景预期
    if quality["total"] < expect.get("min_quality", 0):
        failures.append(f"I8 质量分 {quality['total']} 低于门槛 {expect.get('min_quality')}")
    if expect.get("expect_findings_gt") is not None and \
            result.get("findings_count", 0) <= expect["expect_findings_gt"]:
        failures.append(f"发现数 {result.get('findings_count')} 未达预期")
    if expect.get("expect_ic_built") and not result.get("ic_system_doc"):
        failures.append("S8 制度未生成")
    if expect.get("expect_closed_gt") and \
            (result.get("verification") or {}).get("closed", 0) <= 0:
        failures.append("整改闭环数未达预期")

    return {
        "name": name, "ok": not failures, "failures": failures,
        "findings": result.get("findings_count", 0),
        "defects": len(result.get("defect_table") or []),
        "rating": result.get("effectiveness_rating"),
        "quality": quality["total"], "verdict": quality["verdict"],
        "critic": gate.critic.review_status if gate.critic else "-",
        "sealed": gate.sealed,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="内控专项检查 Agent 端到端验收")
    ap.add_argument("--quiet", action="store_true")
    ap.add_argument("--json", action="store_true", help="输出 JSON（便于归档对比）")
    args = ap.parse_args()

    rows = []
    for name, case, expect in SCENARIOS:
        try:
            rows.append(run_scenario(name, case, expect))
        except Exception as e:  # 场景级兜底：一个场景崩了不应掩盖其它场景
            rows.append({"name": name, "ok": False, "failures": [f"异常：{type(e).__name__}: {e}"],
                         "findings": 0, "defects": 0, "rating": "-",
                         "quality": 0.0, "verdict": "异常", "critic": "-", "sealed": False})

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0 if all(r["ok"] for r in rows) else 1

    if not args.quiet:
        print(f"{'场景':<34}{'发现':>4}{'缺陷':>5}{'结论':>8}{'质量':>7}{'复核':>12}  结果")
        print("-" * 92)
        for r in rows:
            print(f"{r['name']:<34}{r['findings']:>4}{r['defects']:>5}"
                  f"{str(r['rating']):>8}{r['quality']:>7.1f}{str(r['critic']):>12}"
                  f"  {'PASS' if r['ok'] else 'FAIL'}")
            for f in r["failures"]:
                print(f"      × {f}")

    ok = sum(1 for r in rows if r["ok"])
    print(f"\n通过 {ok}/{len(rows)} 个场景")
    return 0 if ok == len(rows) else 1


if __name__ == "__main__":
    sys.exit(main())
