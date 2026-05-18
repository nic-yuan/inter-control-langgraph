import sys
sys.path.insert(0, '.')

from src.graph.workflow import run_compliance_check


def main():
    """
    主入口
    
    LangGraph学习：
    - 这是程序的起点
    - 初始化并启动整个合规检查工作流
    """
    print("="*70)
    print("阿里巴巴内部控制 - 合规检查系统")
    print("="*70)
    
    # 获取用户输入
    business_type = input("\n请输入业务类型（如：采购管理、供应商管理、财务管理等）: ").strip()
    
    if not business_type:
        print("业务类型不能为空！")
        return
    
    # 可选：输入检查ID
    check_id = input("请输入检查ID（直接回车将自动生成）: ").strip()
    
    # 运行合规检查
    result = run_compliance_check(business_type, check_id or None)
    
    # 输出结果摘要
    print("\n" + "="*70)
    print("检查结果摘要")
    print("="*70)
    
    print(f"\n检查ID: {result.get('check_id')}")
    print(f"业务类型: {result.get('business_type')}")
    print(f"风险等级: {result.get('risk_assessment', {}).get('risk_level', '未知')}")
    print(f"风险概率: {result.get('risk_assessment', {}).get('probability', 0)}")
    print(f"风险敞口: {result.get('risk_assessment', {}).get('exposure', '未知')}")
    print(f"风险点数量: {len(result.get('risk_assessment', {}).get('details', []))}")
    print(f"整改措施数量: {len(result.get('rectification_measures', []))}")
    print(f"整改状态: {result.get('rectification_status')}")
    
    if result.get('final_report'):
        print(f"\n最终报告长度: {len(result.get('final_report', ''))} 字符")
        print("\n最终报告预览（前500字符）:")
        print("-"*70)
        print(result.get('final_report', '')[:500])
        print("-"*70)
        print("...\n")


if __name__ == "__main__":
    main()
