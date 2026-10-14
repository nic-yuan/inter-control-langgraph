"""
销售与收款域 —— 《企业内部控制应用指引第9号——销售业务》

销售是收入确认的上游，也是舞弊高发环节（虚构收入、提前确认、渠道压货、
销售退回不处理）。本域按"客户准入—定价—发货—开票—收款—退回"全链条设置检查点。

注：core_controls 里只保留了"退货退款二次复核"一条，无法支撑一次销售专项，
    故单独立域。
"""

from ..spec import Plugin, Rule

_P_CREDIT = (
    "建立客户信用管理制度：新客户须经资信调查并核定信用额度与账期，"
    "超额度发货须经销售负责人与财务负责人双签",
    "销售部 / 财务部", 20,
    "确保赊销建立在客户偿付能力评估之上，控制坏账风险",
)
_P_PRICE = (
    "建立价目表与折扣审批制度：标准价目表由财务备案，任何折扣/返利/特批价"
    "须按金额分级审批，禁止业务人员自行定价",
    "销售部 / 财务部", 20,
    "确保销售定价受控，防止利益输送与毛利流失",
)
_P_SHIP = (
    "发货与开票分离：发货单由仓储依据经审批的销售订单生成，"
    "发票由财务依据发货单与客户签收记录开具，定期核对三者数量差异",
    "仓储 / 财务部", 20,
    "确保收入确认以真实发货与签收为依据，防止虚构收入",
)
_P_AR = (
    "建立应收账款账龄管理与对账制度：按月编制账龄分析表，"
    "每季度向客户书面函证余额，超期款项落实催收责任人与考核",
    "财务部 / 销售部", 20,
    "确保应收款项真实、可收回并计提充分减值",
)
_P_REVENUE_CUT = (
    "建立收入截止性测试程序：期末前后各 5—10 笔发货与签收单据与收入明细账核对，"
    "确认收入计入正确期间，防止提前或延后确认",
    "财务部", 15,
    "确保收入确认期间正确（审计重点关注）",
)
_P_RETURN = (
    "建立销售退回与折让审批制度：退回须经质检与销售负责人审批并开具红字发票，"
    "冲减收入须有对应的退回单据，禁止期末大额异常退回",
    "销售部 / 财务部 / 仓储", 20,
    "防止以退回调节收入，确保冲减有据",
)
_P_REBATE = (
    "返利与销售返点须有书面协议并按期计提：禁止账外支付、"
    "禁止以个人卡或现金支付返利，计提与实际支付定期核对",
    "财务部 / 销售部", 25,
    "防止账外资金与商业贿赂风险",
)
_P_CUSTOMER_MASTER = (
    "客户主数据维护与销售订单录入分离：新增/变更客户（名称、账号、地址）"
    "由独立岗位复核，禁止销售人员直接维护客户档案",
    "销售运营 / 财务部", 20,
    "防止虚构客户与截留货款",
)

PLUGIN = Plugin(
    id="sales_revenue",
    name="销售与收款（应用指引第9号）",
    version="1.0.0",
    description="客户信用、定价折扣、发货开票分离、应收账龄与函证、收入截止性、"
                "销售退回、返利、客户主数据。",
    scope_keywords=("销售", "贸易", "电商", "零售", "经销", "渠道", "出口"),
    rules=(
        Rule(
            key="customer_credit_limit", area="销售管理",
            question="赊销客户是否经资信调查并核定信用额度与账期？",
            description="未建立客户信用额度管理，赊销无授信依据，坏账风险不可控",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第9号——销售业务",
            remediation=_P_CREDIT, frequency="每笔赊销", responsible="销售部/财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="price_discount_approval", area="销售管理",
            question="折扣、返利与特批价是否按金额分级审批（有无书面价目表）？",
            description="销售定价与折扣缺乏分级审批，业务人员可自行定价，存在毛利流失与利益输送风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第9号——销售业务",
            remediation=_P_PRICE, frequency="每笔订单", responsible="销售部/财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="shipment_invoice_segregation", area="销售管理",
            question="发货、开票、记账是否由不同岗位依据不同单据执行？",
            description="发货与开票未分离且无客户签收核对，收入确认缺乏独立佐证，存在虚构收入风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=300, basis_hint="应用指引第9号——销售业务",
            remediation=_P_SHIP, frequency="日常", responsible="仓储/财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="ar_aging_reconciliation", area="销售管理",
            question="是否按月编制应收账款账龄表并定期与客户函证对账？",
            description="应收账款无账龄管理与函证对账，余额真实性与可收回性缺乏证据",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第9号——销售业务",
            remediation=_P_AR, frequency="月度", responsible="财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="revenue_cutoff_test", area="财务报告",
            question="期末是否做收入截止性测试（核对期后发货与签收）？",
            description="未执行收入截止性测试，存在提前或延后确认收入、跨期调节利润的风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=250, basis_hint="应用指引第9号——销售业务",
            remediation=_P_REVENUE_CUT, frequency="每期期末", responsible="财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="sales_return_approval", area="销售管理",
            question="销售退回与折让是否经审批并开具红字发票？",
            description="销售退回无审批与红字发票支撑，存在以退回调节收入、收入冲减无据的风险",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="应用指引第9号——销售业务",
            remediation=_P_RETURN, frequency="每笔退回", responsible="销售部/财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="rebate_offbook_payment", area="销售管理",
            question="返利与销售返点是否有书面协议、按期计提且无账外支付？",
            description="返利无书面协议或存在账外支付，存在账外资金、商业贿赂与税务合规风险",
            coso_element="控制环境",
            signals={"absence_of_control": True, "major_violation": True},
            loss_hint=200, basis_hint="应用指引第9号——销售业务",
            remediation=_P_REBATE, frequency="每期", responsible="财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="customer_master_segregation", area="销售管理",
            question="客户档案新增/变更是否由销售之外的独立岗位复核？",
            description="销售人员可自行维护客户主数据，存在虚构客户、截留货款与资金体外循环风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第9号——销售业务",
            remediation=_P_CUSTOMER_MASTER, frequency="每次变更", responsible="销售运营",
            standard_ref="应用指引第9号——销售业务",
        ),
    ),
)
