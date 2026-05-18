"""
演示完整的合规检查工作流，并导出数据

支持两种模式：
1. CLI 交互模式 - 允许用户输入真实的访谈记录
2. 模拟模式 - 使用 LLM 生成模拟数据
"""

import sys
sys.path.insert(0, '.')

import argparse
from src.graph.workflow import run_compliance_check
from src.utils.export import export_all_formats


def demo(collector_type="simulate", business_type="采购管理", use_conditional=True):
    """
    演示完整的合规检查工作流

    Args:
        collector_type: 收集器类型 ('simulate' 或 'cli')
        business_type: 业务类型
        use_conditional: 是否使用条件分支工作流
    """

    print("\n" + "="*70)
    print("演示：阿里巴巴内部控制 - 合规检查系统")
    print("="*70 + "\n")

    print(f"📋 业务类型: {business_type}")
    print(f"🔍 收集模式: {collector_type}")
    print(f"🔧 工作流模式: {'条件分支' if use_conditional else '线性'}")
    print("-"*70 + "\n")

    # 运行合规检查
    result = run_compliance_check(
        business_type=business_type,
        check_id="DEMO_001",
        use_conditional=use_conditional,
        collector_name=collector_type,
        save_to_db=True
    )

    # 输出结果摘要
    print("\n" + "="*70)
    print("检查结果摘要")
    print("="*70)

    print(f"\n检查ID: {result.get('check_id')}")
    print(f"业务类型: {result.get('business_type')}")

    risk_assessment = result.get('risk_assessment')
    if risk_assessment:
        risk_level = risk_assessment.get('risk_level', '未知')
        risk_level_icon = "🔴" if risk_level == "高" else "🟡" if risk_level == "中" else "🟢"
        print(f"风险等级: {risk_level_icon} {risk_level}")
        print(f"风险概率: {risk_assessment.get('probability', 0):.0%}")
        print(f"风险敞口: {risk_assessment.get('exposure', '未知')}")
        risk_details = risk_assessment.get('details', [])
        print(f"风险点数量: {len(risk_details)}")
        if risk_details:
            print("\n风险点:")
            for i, risk in enumerate(risk_details[:3], 1):
                print(f"  {i}. {risk}")
            if len(risk_details) > 3:
                print(f"  ... 还有 {len(risk_details) - 3} 个风险点")
    else:
        print("风险等级: 未评估")

    rectification_measures = result.get('rectification_measures', [])
    print(f"\n整改措施数量: {len(rectification_measures)}")
    if rectification_measures:
        print("\n整改措施:")
        for i, measure in enumerate(rectification_measures[:3], 1):
            print(f"  {i}. {measure}")
        if len(rectification_measures) > 3:
            print(f"  ... 还有 {len(rectification_measures) - 3} 个措施")

    print(f"整改状态: {result.get('rectification_status')}")

    final_report = result.get('final_report')
    if final_report:
        print(f"\n最终报告长度: {len(final_report)} 字符")
        print("\n最终报告预览（前 500 字符）:")
        print("-"*70)
        print(final_report[:500])
        print("-"*70)
        print("...\n")

    # 导出数据
    print("\n" + "="*70)
    print("导出检查结果")
    print("="*70)

    export_results = export_all_formats(result, "data")

    print("\n生成的文件:")
    for format_type, filepath in export_results.items():
        if filepath:
            print(f"  ✅ {format_type.upper()}: {filepath}")

    print("\n" + "="*70)
    print("演示完成！")
    print("="*70 + "\n")

    print("💡 提示:")
    print("  - 运行 'streamlit run streamlit_app.py' 启动 Web 界面")
    print("  - 使用 --collector=cli 进行真实的交互收集")
    print("  - 查看 data/ 目录下的导出文件")
    print()

    return result, export_results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="合规检查系统演示")
    parser.add_argument(
        "--collector",
        type=str,
        default="simulate",
        choices=["simulate", "cli"],
        help="信息收集方式: simulate (模拟) 或 cli (交互)"
    )
    parser.add_argument(
        "--business",
        type=str,
        default="采购管理",
        help="业务类型，例如: 采购管理、供应商管理等"
    )
    parser.add_argument(
        "--simple",
        action="store_true",
        help="使用简单线性工作流（而非条件分支）"
    )

    args = parser.parse_args()

    try:
        demo(
            collector_type=args.collector,
            business_type=args.business,
            use_conditional=not args.simple
        )
    except KeyboardInterrupt:
        print("\n\n⏹  用户中断")
        sys.exit(0)
    except Exception as e:
        print(f"\n\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
