"""
合规检查系统 - 统一启动器

支持三种运行模式：
1. Web 界面 (Streamlit)
2. 钉钉机器人 (Webhook)
3. 命令行演示
"""

import sys
import os

def show_menu():
    """显示主菜单"""
    print("\n" + "=" * 60)
    print("🏠 合规检查系统 - 启动器")
    print("=" * 60)
    print()
    print("请选择运行模式：")
    print()
    print("  1. 🌐 Web 界面 (Streamlit)")
    print("     - 浏览器访问，图形化操作")
    print("     - 推荐用于日常使用")
    print()
    print("  2. 💬 钉钉机器人")
    print("     - 通过钉钉发起检查")
    print("     - 需要公网可访问的服务器")
    print()
    print("  3. 📝 命令行演示")
    print("     - 快速测试功能")
    print("     - 使用模拟数据")
    print()
    print("  0. ❌ 退出")
    print()
    print("=" * 60)


def init_database():
    """初始化数据库"""
    try:
        from src.database import init_db
        init_db()
        print("✅ 数据库初始化完成")
        return True
    except Exception as e:
        print(f"⚠️  数据库初始化失败: {e}")
        return False


def run_streamlit():
    """启动 Streamlit Web 界面"""
    print("\n🚀 启动 Web 界面...")
    print("📍 浏览器访问: http://localhost:8501")
    print("按 Ctrl+C 停止\n")
    os.system("streamlit run streamlit_app.py")


def run_dingtalk():
    """启动钉钉机器人"""
    print("\n🚀 启动钉钉机器人...")
    print("📍 Webhook 地址: http://localhost:5000/webhook")
    print("按 Ctrl+C 停止\n")
    os.system("python src/dingtalk/webhook_server.py")


def run_demo():
    """运行命令行演示"""
    print("\n🚀 运行命令行演示...")

    # 设置环境变量
    os.environ.setdefault('COLLECTOR_TYPE', 'simulate')

    try:
        from src.graph.workflow import run_compliance_check
        from src.utils.export import export_all_formats

        print("\n" + "=" * 60)
        print("演示：电商集团内部控制 - 合规检查系统")
        print("=" * 60)

        # 询问业务类型
        print("\n支持的业务类型：")
        types = [
            "采购管理", "供应商管理", "销售管理", "市场营销",
            "仓储管理", "物流管理", "客服管理", "费用管理"
        ]
        for i, t in enumerate(types, 1):
            print(f"  {i}. {t}")

        choice = input("\n请选择业务类型 (1-8，默认 1): ").strip()
        if not choice:
            choice = "1"

        try:
            idx = int(choice) - 1
            if 0 <= idx < len(types):
                business_type = types[idx]
            else:
                business_type = "采购管理"
        except ValueError:
            business_type = "采购管理"

        # 运行检查
        result = run_compliance_check(
            business_type=business_type,
            check_id=None,
            use_conditional=True,
            collector_name='simulate',
            save_to_db=True
        )

        # 导出
        export_all_formats(result, "data")

        print("\n✅ 演示完成！")
        print("查看 data/ 目录下的输出文件")

    except KeyboardInterrupt:
        print("\n\n⏹️  用户中断")
    except Exception as e:
        print(f"\n\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()


def main():
    """主函数"""
    # 初始化
    print("\n" + "=" * 60)
    print("🏠 合规检查系统")
    print("=" * 60)
    print("\n⚙️  正在初始化...")

    # 检查依赖
    try:
        import flask
        import streamlit
        import sqlalchemy
        print("✅ 依赖检查通过")
    except ImportError as e:
        print(f"⚠️  缺少依赖: {e.name}")
        install = input("是否自动安装依赖? (y/n): ").strip().lower()
        if install == 'y':
            os.system("pip install -r requirements.txt")
        else:
            print("请先安装依赖: pip install -r requirements.txt")
            return

    # 初始化数据库
    init_database()

    # 显示菜单并处理选择
    while True:
        show_menu()
        choice = input("请输入选项 (0-3): ").strip()

        if choice == '1':
            run_streamlit()
        elif choice == '2':
            run_dingtalk()
        elif choice == '3':
            run_demo()
        elif choice == '0':
            print("\n👋 再见！\n")
            break
        else:
            print("\n❌ 无效选项，请重新选择")


if __name__ == "__main__":
    main()
