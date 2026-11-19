"""
端到端演示：内控专项检查引擎（确定性，无需 LLM）

用法：
  cd agent && python scripts/run_specialist_check.py

输出：在 agent/output/ 生成 5 类正式文档 + 政策雷达待办 + 专项检查报告。
"""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import bootstrap

# 先加载 .env，再导入会读取环境变量的模块（LLM key / 模型名等在 import 时求值）
bootstrap()

from src.ic_specialist.director import run_specialist_check
from src.ic_specialist import templates as T
from src.policy_radar import format_alerts


# 样例：一家"完全没有内控制度"的跨境 Temu 半托管商家
DEMO_CASE = {
    "company": "星海跨境贸易（深圳）有限公司",
    "business_type": "跨境-Temu半托管合规",
    "industry": "跨境",
    "platforms": ["Temu"],
    "markets": ["美国", "欧洲"],
    "has_existing_system": False,          # 触发 S8 从零建制度
    "as_of": "2026-07-13",
    "applicable_standards": [
        "COSO 内部控制框架（2013）",
        "企业内部控制基本规范（2008）",
        "企业内部控制应用指引（2010）",
        "企业内部控制评价指引（2010）",
        "SOX §404（如适用）",
    ],
    "questionnaire": {
        "supplier_qualification": "无独立准入评审，采购经理直接定",
        "segregation_of_duties": "否",
        "vat_registration": "未注册目的国 VAT",
        "refund_second_check": "否",
        "cross_border_fx_compliance": "未做外汇合规核对",
        "platform_sla_monitor": "否",
        "ip_screening": "否",
        "data_security_control": "否",
    },
    # 模拟：部分整改已提交证据（M03 职责分离、M05 外汇合规）
    "remediation_evidence": {"M03": True, "M05": True},
}


def main():
    out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output")
    os.makedirs(out_dir, exist_ok=True)

    print("=" * 60)
    print("内控专项检查引擎 · 端到端演示（S0–S8）")
    print("=" * 60)

    result = run_specialist_check(DEMO_CASE)

    files = {
        "01_检查方案_S0.md": T.render_scope_markdown(result["scope"]),
        "02_缺陷认定表_S4.md": T.render_defect_table_markdown(result["defect_table"]),
        "03_整改建议书_S5.md": T.render_remediation_markdown(result["remediation_measures"]),
        "04_整改验证报告_S6.md": T.render_verification_markdown(result["verification"]),
        "05_专项检查报告_S7.md": T.render_report_markdown(result),
        "07_政策雷达待办.md": format_alerts(result["policy_alerts"]),
    }
    if "ic_system_doc" in result:
        files["06_内部控制系统制度_S8.md"] = T.render_ic_system_markdown(result["ic_system_doc"])

    for name, content in files.items():
        path = os.path.join(out_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        print(f"  已生成：{name}")

    # 控制台摘要
    s = result["defect_summary"]
    print("-" * 60)
    print(f"被检查单位：{result['scope']['company']}")
    print(f"识别控制发现：{result['findings_count']} 项")
    print(f"缺陷认定：重大 {s['重大缺陷']} 项 / 重要 {s['重要缺陷']} 项 / 一般 {s['一般缺陷']} 项")
    print(f"整改项：{result['verification']['total']} 项（已闭环 {result['verification']['closed']}）")
    print(f"政策雷达待办：{len(result['policy_alerts'])} 条")
    print(f"内控制度：{'已生成（S8 从零建制度）' if 'ic_system_doc' in result else '不适用'}")
    print("=" * 60)
    print(f"全部产物已写入：{out_dir}")


if __name__ == "__main__":
    main()
