"""
[已归档] Streamlit Web 界面 - 旧版多 Agent 合规检查系统

⚠️ 此文件引用的是旧 LangChain 管道（src.graph.workflow + src.agents.*），
   已被新一代 S0-S8 专项检查管道（src.graph.specialist_workflow）替代。

当前推荐入口：
  - Web 工作台:  python -m src.specialist_web          # 端口 8501
  - CLI 演示:    python scripts/run_specialist_check.py
  - LangGraph:   from src.graph.specialist_workflow import run_specialist_graph

如需恢复旧管道或参考旧界面设计，此文件保留作为历史参考。
"""

import streamlit as st
import pandas as pd
from datetime import datetime

# 页面配置
st.set_page_config(
    page_title="合规检查系统",
    page_icon="🔍",
    layout="wide"
)

# 初始化数据库
try:
    from src.database import init_db, get_session, CRUDOperations
    init_db()
except Exception as e:
    st.error(f"数据库初始化失败: {e}")

# 业务选项
BUSINESS_MODES = ["default", "物流", "社区驿站", "即时零售平台"]
BUSINESS_TYPES = [
    "采购管理", "供应商管理", "销售管理", "市场营销",
    "仓储管理", "物流管理", "客服管理", "费用管理",
    "资金管理", "税务合规", "资产管理", "招聘入职",
    "薪酬福利", "离职管理", "行政采购", "信息安全",
    "反腐合规", "出口管制", "隐私保护", "访问权限",
    "数据质量", "变更管理", "业务连续性"
]
COLLECTOR_TYPES = ["simulate", "cli"]


# --- 页面 1: 首页 ---
def show_home():
    st.title("🏠 合规检查系统")
    st.write("---")

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("📋 新建检查")
        st.write("开始一次新的合规检查")
        if st.button("👉 开始检查", type="primary", use_container_width=True):
            st.session_state.page = "new_check"
            st.rerun()

    with col2:
        st.subheader("📚 历史记录")
        st.write("查看过往的检查记录")
        if st.button("👉 查看历史", use_container_width=True):
            st.session_state.page = "history"
            st.rerun()

    # 系统说明
    st.write("---")
    st.subheader("📖 系统说明")
    st.info("""
    本系统基于 LangGraph 构建，使用多 Agent 协作完成合规检查：

    1. **协调 Agent** - 初始化检查流程
    2. **清单生成 Agent** - 生成访谈清单和文件清单
    3. **信息收集 Agent** - 收集访谈记录和文件摘要
    4. **风险评估 Agent** - 评估风险等级和敞口
    5. **整改建议 Agent** - 生成整改措施
    6. **跟进 Agent** - 生成最终报告
    """)


# --- 页面 2: 新建检查 ---
def show_new_check():
    st.title("📋 新建合规检查")
    st.write("---")

    with st.form("check_form"):
        col1, col2 = st.columns(2)

        with col1:
            business_mode = st.selectbox(
                "业务模式",
                options=BUSINESS_MODES,
                index=0
            )

        with col2:
            business_type = st.selectbox(
                "业务类型",
                options=BUSINESS_TYPES,
                index=0
            )

        collector_type = st.selectbox(
            "信息收集方式",
            options=COLLECTOR_TYPES,
            index=0,
            help="simulate: 使用 LLM 模拟数据; cli: 命令行交互（需要终端输入）"
        )

        use_conditional = st.checkbox(
            "使用条件分支工作流",
            value=True,
            help="根据风险等级自动判断是否需要整改"
        )

        custom_check_id = st.text_input(
            "检查ID（可选）",
            placeholder="自动生成"
        )

        st.write("---")
        submitted = st.form_submit_button("🚀 开始检查", type="primary", use_container_width=True)

    if submitted:
        try:
            from src.graph.workflow import run_compliance_check
            from src.utils.export import export_all_formats

            with st.spinner("正在执行合规检查..."):
                # 运行工作流
                result = run_compliance_check(
                    business_type=business_type,
                    check_id=custom_check_id if custom_check_id else None,
                    use_conditional=use_conditional,
                    collector_name=collector_type,
                    save_to_db=True,
                    business_mode=business_mode
                )

                # 导出文件
                export_results = export_all_formats(result, "data")

            # 显示结果
            st.success("✅ 合规检查完成！")
            st.session_state.last_result = result
            st.session_state.check_id = result.get("check_id")

            # 显示摘要
            st.write("---")
            st.subheader("📊 检查摘要")

            risk_assessment = result.get("risk_assessment", {})
            col1, col2, col3 = st.columns(3)

            with col1:
                risk_level = risk_assessment.get("risk_level", "未知")
                color = "🔴" if risk_level == "高" else "🟡" if risk_level == "中" else "🟢"
                st.metric("风险等级", f"{color} {risk_level}")

            with col2:
                prob = risk_assessment.get("probability", 0)
                st.metric("风险概率", f"{prob:.0%}")

            with col3:
                exposure = risk_assessment.get("exposure", "未知")
                st.metric("风险敞口", exposure)

            # 按钮选项
            st.write("---")
            col1, col2, col3 = st.columns(3)

            with col1:
                if st.button("📄 查看详情", use_container_width=True):
                    st.session_state.page = "detail"
                    st.rerun()

            with col2:
                if st.button("🏠 返回首页", use_container_width=True):
                    st.session_state.page = "home"
                    st.rerun()

        except Exception as e:
            st.error(f"执行失败: {e}")
            st.exception(e)


# --- 页面 3: 历史记录 ---
def show_history():
    st.title("📚 检查历史")
    st.write("---")

    try:
        with get_session() as session:
            reports = CRUDOperations.list_check_reports(session, limit=100)

        if not reports:
            st.info("暂无检查记录，去创建一个吧！")
            if st.button("👉 新建检查"):
                st.session_state.page = "new_check"
                st.rerun()
            return

        # 转换为 DataFrame
        data = []
        for report in reports:
            data.append({
                "ID": report.check_id,
                "业务类型": report.business_type,
                "风险等级": report.risk_level or "-",
                "状态": report.status,
                "创建时间": report.created_at.strftime("%Y-%m-%d %H:%M") if report.created_at else "-"
            })

        df = pd.DataFrame(data)

        # 筛选器
        col1, col2 = st.columns(2)
        with col1:
            filter_status = st.selectbox(
                "状态筛选",
                options=["全部"] + list(df["状态"].unique()),
                index=0
            )
        with col2:
            filter_risk = st.selectbox(
                "风险等级筛选",
                options=["全部"] + [x for x in df["风险等级"].unique() if x != "-"],
                index=0
            )

        # 应用筛选
        if filter_status != "全部":
            df = df[df["状态"] == filter_status]
        if filter_risk != "全部":
            df = df[df["风险等级"] == filter_risk]

        # 显示表格
        st.dataframe(df, use_container_width=True, hide_index=True)

        # 选择查看详情
        selected_id = st.selectbox(
            "选择要查看的检查ID",
            options=df["ID"].tolist()
        )

        if st.button("📄 查看详情", type="primary"):
            st.session_state.check_id = selected_id
            st.session_state.page = "detail"
            st.rerun()

        if st.button("🏠 返回首页"):
            st.session_state.page = "home"
            st.rerun()

    except Exception as e:
        st.error(f"加载历史记录失败: {e}")


# --- 页面 4: 检查详情 ---
def show_detail():
    st.title("📄 检查详情")
    st.write("---")

    check_id = st.session_state.get("check_id")
    if not check_id:
        st.warning("请先选择一个检查")
        if st.button("🏠 返回首页"):
            st.session_state.page = "home"
            st.rerun()
        return

    try:
        with get_session() as session:
            report = CRUDOperations.get_check_report(session, check_id)

        if not report:
            st.error(f"未找到检查ID: {check_id}")
            return

        # 基本信息
        st.subheader("📋 基本信息")
        col1, col2, col3, col4 = st.columns(4)
        with col1:
            st.write("**检查ID**")
            st.code(report.check_id)
        with col2:
            st.write("**业务类型**")
            st.write(report.business_type)
        with col3:
            st.write("**风险等级**")
            risk_level = report.risk_level or "-"
            color = "red" if risk_level == "高" else "orange" if risk_level == "中" else "green"
            st.markdown(f":{color}[**{risk_level}**]")
        with col4:
            st.write("**创建时间**")
            st.write(report.created_at.strftime("%Y-%m-%d %H:%M") if report.created_at else "-")

        # 标签页
        tab1, tab2, tab3, tab4, tab5 = st.tabs([
            "📝 风险评估",
            "💬 访谈记录",
            "📁 文件清单",
            "✅ 整改措施",
            "📄 最终报告"
        ])

        with tab1:
            if report.risk_assessment:
                st.subheader("风险详情")
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("风险概率", f"{report.risk_probability:.0%}" if report.risk_probability else "-")
                with col2:
                    st.metric("风险敞口", report.risk_exposure or "-")

                if report.risk_details:
                    st.write("**风险点:**")
                    for i, risk in enumerate(report.risk_details, 1):
                        st.write(f"{i}. {risk}")
            else:
                st.info("暂无风险评估数据")

        with tab2:
            st.subheader("访谈记录")
            if report.interview_records:
                for record in report.interview_records:
                    with st.expander(f"Q{record.question_index}: {record.question}"):
                        st.write(f"**回答:** {record.answer or '-'}")
                        if record.respondent:
                            st.write(f"**受访者:** {record.respondent}")
            else:
                st.info("暂无访谈记录")

        with tab3:
            st.subheader("文件清单")
            if report.collected_documents:
                for doc in report.collected_documents:
                    with st.expander(doc.document_name):
                        st.write(f"**摘要:** {doc.content_summary or '-'}")
                        if doc.file_path:
                            st.write(f"**路径:** {doc.file_path}")
            else:
                st.info("暂无文件数据")

        with tab4:
            st.subheader("整改措施")
            if report.rectification_measures:
                for measure in report.rectification_measures:
                    with st.expander(f"措施 {measure.measure_index}"):
                        st.write(f"**内容:** {measure.measure}")
                        if measure.responsible:
                            st.write(f"**责任人:** {measure.responsible}")
                        if measure.deadline:
                            st.write(f"**截止日期:** {measure.deadline}")
                        st.write(f"**状态:** {measure.status}")
            else:
                st.info("暂无整改措施")

        with tab5:
            st.subheader("最终报告")
            if report.final_report:
                st.markdown(report.final_report)
            else:
                st.info("暂无最终报告")

        # 返回按钮
        st.write("---")
        if st.button("🏠 返回首页"):
            st.session_state.page = "home"
            st.rerun()

    except Exception as e:
        st.error(f"加载详情失败: {e}")
        st.exception(e)


# --- 主函数 ---
def main():
    # 初始化 session state
    if "page" not in st.session_state:
        st.session_state.page = "home"

    # 侧边栏
    st.sidebar.title("🔍 合规检查系统")
    st.sidebar.markdown("---")

    # 导航
    if st.sidebar.button("🏠 首页", use_container_width=True):
        st.session_state.page = "home"
        st.rerun()

    if st.sidebar.button("📋 新建检查", use_container_width=True):
        st.session_state.page = "new_check"
        st.rerun()

    if st.sidebar.button("📚 历史记录", use_container_width=True):
        st.session_state.page = "history"
        st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.info("版本: 1.0.0")

    # 显示对应页面
    if st.session_state.page == "home":
        show_home()
    elif st.session_state.page == "new_check":
        show_new_check()
    elif st.session_state.page == "history":
        show_history()
    elif st.session_state.page == "detail":
        show_detail()


if __name__ == "__main__":
    main()
