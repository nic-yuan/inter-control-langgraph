&quot;&quot;&quot;
演示：内控专项检查 Agent（新一代 S0-S8 管道）

快速体验两种模式：
1. 从零建制度 — 模拟一家完全没有内控的跨境商家
2. 已有制度整改 — 模拟一家有制度但存在缺陷的物流公司

用法：
  cd agent && PYTHONPATH=. python demo.py
&quot;&quot;&quot;

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from src.graph.specialist_workflow import run_specialist_graph
from src.ic_specialist import templates as T
from src.policy_radar import format_alerts


# 样例 1：完全没有内控制度的跨境 Temu 半托管商家
SCRATCH_CASE = {
    &quot;company&quot;: &quot;星海跨境贸易（深圳）有限公司&quot;,
    &quot;business_type&quot;: &quot;跨境-Temu半托管合规&quot;,
    &quot;platforms&quot;: [&quot;Temu&quot;],
    &quot;markets&quot;: [&quot;美国&quot;, &quot;欧洲&quot;],
    &quot;has_existing_system&quot;: False,
    &quot;as_of&quot;: &quot;2026-07-13&quot;,
    &quot;questionnaire&quot;: {
        &quot;supplier_qualification&quot;: &quot;无独立准入评审，采购经理直接定&quot;,
        &quot;segregation_of_duties&quot;: &quot;否&quot;,
        &quot;vat_registration&quot;: &quot;未注册目的国 VAT&quot;,
        &quot;refund_second_check&quot;: &quot;否&quot;,
        &quot;cross_border_fx_compliance&quot;: &quot;未做外汇合规核对&quot;,
        &quot;platform_sla_monitor&quot;: &quot;否&quot;,
        &quot;ip_screening&quot;: &quot;否&quot;,
        &quot;data_security_control&quot;: &quot;否&quot;,
    },
}


# 样例 2：有制度但存在职责分离缺陷的物流公司
EXISTING_CASE = {
    &quot;company&quot;: &quot;迅达物流有限公司&quot;,
    &quot;business_type&quot;: &quot;物流管理&quot;,
    &quot;platforms&quot;: [],
    &quot;markets&quot;: [&quot;中国&quot;],
    &quot;has_existing_system&quot;: True,
    &quot;as_of&quot;: &quot;2026-07-13&quot;,
    &quot;questionnaire&quot;: {
        &quot;segregation_of_duties&quot;: &quot;否&quot;,
        &quot;supplier_qualification&quot;: &quot;有准入评审但未年审&quot;,
    },
    &quot;remediation_evidence&quot;: {&quot;M01&quot;: &quot;已上线跨部门评审机制&quot;},
}


def run_demo(name, case, use_llm=False):
    print(&quot;=&quot; * 70)
    print(f&quot;演示：{name}&quot;)
    print(&quot;=&quot; * 70)

    out = run_specialist_graph(case, hitl=False, use_llm=use_llm)
    s = out[&quot;summary&quot;]
    docs = out[&quot;docs&quot;]

    print(f&quot;\n被检查单位：{s['company']}&quot;)
    print(f&quot;业务类型：{case['business_type']}&quot;)
    print(f&quot;控制发现：{s['findings']} 项&quot;)
    print(f&quot;缺陷认定：重大 {s['major']} / 重要 {s['important']} / 一般 {s['general']}&quot;)
    print(f&quot;整改验证：{s['verification_closed']}/{s['verification_total']} 已闭环&quot;)
    print(f&quot;建制度：{'是（S8）' if s['ic_built'] else '否'}&quot;)
    print(f&quot;政策雷达：{s['policy_count']} 条待办&quot;)
    print(f&quot;产出物：{' '.join(sorted(docs.keys()))}&quot;)

    # 保存到 output/
    out_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), &quot;output&quot;)
    os.makedirs(out_dir, exist_ok=True)

    if &quot;scope&quot; in docs:
        path = os.path.join(out_dir, &quot;01_检查方案_S0.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;scope&quot;])
        print(f&quot;  已生成：检查方案&quot;)

    if &quot;defect_table&quot; in docs:
        path = os.path.join(out_dir, &quot;02_缺陷认定表_S4.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;defect_table&quot;])
        print(f&quot;  已生成：缺陷认定表&quot;)

    if &quot;remediation&quot; in docs:
        path = os.path.join(out_dir, &quot;03_整改建议书_S5.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;remediation&quot;])
        print(f&quot;  已生成：整改建议书&quot;)

    if &quot;verification&quot; in docs:
        path = os.path.join(out_dir, &quot;04_整改验证报告_S6.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;verification&quot;])
        print(f&quot;  已生成：整改验证报告&quot;)

    if &quot;report&quot; in docs:
        path = os.path.join(out_dir, &quot;05_专项检查报告_S7.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;report&quot;])
        print(f&quot;  已生成：专项检查报告&quot;)

    if &quot;ic_system&quot; in docs:
        path = os.path.join(out_dir, &quot;06_内部控制系统制度_S8.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;ic_system&quot;])
        print(f&quot;  已生成：内控制度&quot;)

    if &quot;policy&quot; in docs:
        path = os.path.join(out_dir, &quot;07_政策雷达待办.md&quot;)
        with open(path, &quot;w&quot;, encoding=&quot;utf-8&quot;) as f:
            f.write(docs[&quot;policy&quot;])
        print(f&quot;  已生成：政策雷达待办&quot;)

    print()

    return out


if __name__ == &quot;__main__&quot;:
    import argparse

    parser = argparse.ArgumentParser(description=&quot;内控专项检查 Agent 演示&quot;)
    parser.add_argument(&quot;--llm&quot;, action=&quot;store_true&quot;, help=&quot;启用 LLM 增强（白话解读+报告润色，需 DeepSeek key）&quot;)
    args = parser.parse_args()

    # 演示 1：从零建制度
    run_demo(&quot;从零建制度 — Temu 跨境商家&quot;, SCRATCH_CASE, use_llm=args.llm)

    # 演示 2：已有制度整改
    run_demo(&quot;已有制度整改 — 物流公司&quot;, EXISTING_CASE, use_llm=args.llm)

    print(&quot;=&quot; * 70)
    print(&quot;演示完成！产物已输出至 agent/output/&quot;)
    print()
    print(&quot;更多运行方式：&quot;)
    print(&quot;  python demo.py --llm              # 启用 LLM 增强（白话报告）&quot;)
    print(&quot;  python scripts/run_specialist_check.py   # CLI 确定性演示&quot;)
    print(&quot;  python -m src.specialist_web             # Web 三栏工作台 (端口 8501)&quot;)
    print(&quot;=&quot; * 70)
