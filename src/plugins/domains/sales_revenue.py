"""
销售与收款域 —— 《企业内部控制应用指引第9号——销售业务》

销售是收入确认的上游，也是舞弊高发环节（虚构收入、提前确认、渠道压货、
销售退回不处理）。本域按"客户准入—定价—发货—开票—收款—退回"全链条设置检查点。

W5-B 复合题拆分（2026-11）
------------------------
本域把题干含并列连词（并/且/、/或/以及/；）的 9 道复合题拆成 20 道原子子题，
旧 Rule 全部保留（老 case 仍由旧 Rule 求值，结论口径不变、不重复认定）：
新问卷只展示原子子题，旧 key 不再出题；旧 key → 第一个子题见
``src.plugins.KEY_ALIASES``。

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

# —— 激励 / 返利（并入自「Skill 03 - 激励估算」）——
# 转化说明：原 Skill 教"怎么算激励金额"（业务作业），这里检查的是
# "激励政策、计算、发放三个环节有没有控制"。返利与激励是销售舞弊高发区：
# 政策口头化、计算无复核、发放与核算同一人，三者任一失守都可能是利益输送。
_P_INCENTIVE_POLICY = (
    "激励与返利政策书面化并经审批：明确对象、门槛、计算公式、上限与例外审批路径；"
    "政策变更须重新审批并留档，禁止口头承诺",
    "销售运营 / 财务部", 20,
    "确保激励有据可依，杜绝口头承诺与随意调整",
)
_P_INCENTIVE_CALC = (
    "激励计算双人复核：由政策口径外的独立岗位复核计算参数（业绩口径、期间、剔除项）"
    "与计算结果，复核记录与计算表一并归档",
    "财务部 / 销售运营", 30,
    "防止计算错误或人为调整导致多付、少付",
)
_P_INCENTIVE_PAY = (
    "激励发放与核算分离：计提、审批、支付由不同岗位执行；实际支付额与计提额差异"
    "须说明原因并经审批，禁止账外或以个人账户支付",
    "财务部", 30,
    "防止发放环节成为账外资金与利益输送通道",
)


def _atomic(parent: Rule, key: str, question: str, description: str) -> Rule:
    """从复合题父规则派生原子子题（继承归类/依据/整改/信号；trigger 不继承）。"""
    return Rule(
        key=key,
        area=parent.area,
        question=question,
        description=description,
        coso_element=parent.coso_element,
        signals=dict(parent.signals),
        trigger=(),
        positive=parent.positive,
        loss_hint=parent.loss_hint,
        basis_hint=parent.basis_hint,
        remediation=parent.remediation,
        frequency=parent.frequency,
        responsible=parent.responsible,
        standard_ref=parent.standard_ref,
    )


# —— 旧 Rule（保留：老 case 的旧 key 仍可求值，rule_index/domain_of_key 仍可解析）——
_R_CREDIT = Rule(
    key="customer_credit_limit", area="销售管理",
    question="赊销客户是否经资信调查并核定信用额度与账期？",
    description="未建立客户信用额度管理，赊销无授信依据，坏账风险不可控",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=200, basis_hint="应用指引第9号——销售业务",
    remediation=_P_CREDIT, frequency="每笔赊销", responsible="销售部/财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_PRICE = Rule(
    key="price_discount_approval", area="销售管理",
    question="折扣、返利与特批价是否按金额分级审批（有无书面价目表）？",
    description="销售定价与折扣缺乏分级审批，业务人员可自行定价，存在毛利流失与利益输送风险",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=150, basis_hint="应用指引第9号——销售业务",
    remediation=_P_PRICE, frequency="每笔订单", responsible="销售部/财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_SHIP = Rule(
    key="shipment_invoice_segregation", area="销售管理",
    question="发货、开票、记账是否由不同岗位依据不同单据执行？",
    description="发货与开票未分离且无客户签收核对，收入确认缺乏独立佐证，存在虚构收入风险",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=300, basis_hint="应用指引第9号——销售业务",
    remediation=_P_SHIP, frequency="日常", responsible="仓储/财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_AR = Rule(
    key="ar_aging_reconciliation", area="销售管理",
    question="是否按月编制应收账款账龄表并定期与客户函证对账？",
    description="应收账款无账龄管理与函证对账，余额真实性与可收回性缺乏证据",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=180, basis_hint="应用指引第9号——销售业务",
    remediation=_P_AR, frequency="月度", responsible="财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_REVENUE_CUT = Rule(
    key="revenue_cutoff_test", area="财务报告",
    question="期末是否做收入截止性测试（核对期后发货与签收）？",
    description="未执行收入截止性测试，存在提前或延后确认收入、跨期调节利润的风险",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=250, basis_hint="应用指引第9号——销售业务",
    remediation=_P_REVENUE_CUT, frequency="每期期末", responsible="财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_RETURN = Rule(
    key="sales_return_approval", area="销售管理",
    question="销售退回与折让是否经审批并开具红字发票？",
    description="销售退回无审批与红字发票支撑，存在以退回调节收入、收入冲减无据的风险",
    coso_element="控制活动",
    signals={"absence_of_control": True},
    loss_hint=120, basis_hint="应用指引第9号——销售业务",
    remediation=_P_RETURN, frequency="每笔退回", responsible="销售部/财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_REBATE = Rule(
    key="rebate_offbook_payment", area="销售管理",
    question="返利与销售返点是否有书面协议、按期计提且无账外支付？",
    description="返利无书面协议或存在账外支付，存在账外资金、商业贿赂与税务合规风险",
    coso_element="控制环境",
    signals={"absence_of_control": True, "major_violation": True},
    loss_hint=200, basis_hint="应用指引第9号——销售业务",
    remediation=_P_REBATE, frequency="每期", responsible="财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_CUSTOMER_MASTER = Rule(
    key="customer_master_segregation", area="销售管理",
    question="客户档案新增/变更是否由销售之外的独立岗位复核？",
    description="销售人员可自行维护客户主数据，存在虚构客户、截留货款与资金体外循环风险",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=150, basis_hint="应用指引第9号——销售业务",
    remediation=_P_CUSTOMER_MASTER, frequency="每次变更", responsible="销售运营",
    standard_ref="应用指引第9号——销售业务",
)
_R_INCENTIVE_POLICY = Rule(
    key="incentive_policy_approval", area="销售管理",
    question="激励与返利政策是否书面化、经审批，是否存在口头承诺？",
    description="激励政策未书面化或未经审批，存在口头承诺与随意调整，费用失控且无追责依据",
    coso_element="控制环境",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=120, basis_hint="应用指引第9号——销售业务",
    remediation=_P_INCENTIVE_POLICY, frequency="每次制定/变更", responsible="销售运营/财务部",
    standard_ref="应用指引第9号——销售业务",
)
_R_INCENTIVE_CALC = Rule(
    key="incentive_calculation_review", area="销售管理",
    question="激励金额计算是否由独立岗位复核（业绩口径、期间、剔除项）？",
    description="激励计算无独立复核，业绩口径与参数可人为调整，存在多付或定向输送风险",
    coso_element="控制活动",
    signals={"absence_of_control": True, "is_key_control": True},
    loss_hint=150, basis_hint="应用指引第9号——销售业务",
    remediation=_P_INCENTIVE_CALC, frequency="每期结算", responsible="财务部/销售运营",
    standard_ref="应用指引第9号——销售业务",
)
_R_INCENTIVE_PAY = Rule(
    key="incentive_payment_segregation", area="销售管理",
    question="激励的计提、审批、支付是否由不同岗位执行且无账外支付？",
    description="激励发放与核算未分离或存在账外支付，可能形成账外资金与利益输送",
    coso_element="控制活动",
    signals={"absence_of_control": True, "major_violation": True},
    loss_hint=200, basis_hint="应用指引第9号——销售业务",
    remediation=_P_INCENTIVE_PAY, frequency="每次支付", responsible="财务部",
    standard_ref="应用指引第9号——销售业务",
)

# —— W5 新增原子子题（一题一个控制点；题干不含并列连词）——
_ATOMIC_RULES = (
    # customer_credit_limit → 资信调查 + 授信核定
    _atomic(_R_CREDIT, "customer_credit_limit_credit_check",
            "赊销客户是否经资信调查？",
            "赊销前未做客户资信调查，赊销决策无客观依据"),
    _atomic(_R_CREDIT, "customer_credit_limit_credit_limit",
            "赊销客户是否核定信用额度？",
            "赊销客户未核定信用额度，超额度发货无人拦截"),
    # price_discount_approval → 书面价目表 + 折扣分级审批
    _atomic(_R_PRICE, "price_discount_approval_price_list",
            "销售是否有财务备案的书面价目表？",
            "无书面价目表，销售定价缺少基准，价格可被随意调整"),
    _atomic(_R_PRICE, "price_discount_approval_discount_approval",
            "销售折扣是否按金额分级审批？",
            "销售折扣未经分级审批，业务人员可自行让价，存在利益输送风险"),
    # shipment_invoice_segregation → 发货 + 开票 + 记账
    _atomic(_R_SHIP, "shipment_invoice_segregation_ship",
            "发货是否依据经审批的销售订单执行？",
            "发货无经审批的销售订单支撑，存在无单发货与虚构出货风险"),
    _atomic(_R_SHIP, "shipment_invoice_segregation_invoice",
            "开票是否由独立于发货的岗位执行？",
            "开票与发货由同一岗位执行，虚构收入缺乏岗位制衡"),
    _atomic(_R_SHIP, "shipment_invoice_segregation_bookkeeping",
            "收入记账是否由独立于开票的岗位执行？",
            "开票与收入记账未分离，收入确认缺少独立复核"),
    # ar_aging_reconciliation → 账龄表 + 客户函证
    _atomic(_R_AR, "ar_aging_reconciliation_aging",
            "是否按月编制应收账款账龄表？",
            "未按月编制应收账龄表，超期款项与坏账风险无法及时暴露"),
    _atomic(_R_AR, "ar_aging_reconciliation_confirmation",
            "是否定期向客户函证应收账款余额？",
            "未向客户函证应收余额，应收账款的真实性与可收回性缺乏外部证据"),
    # sales_return_approval → 退回审批 + 红字发票
    _atomic(_R_RETURN, "sales_return_approval_approval",
            "销售退回是否经销售负责人审批？",
            "销售退回无销售负责人审批，可能被用于随意调节收入"),
    _atomic(_R_RETURN, "sales_return_approval_red_invoice",
            "销售退回是否开具红字发票？",
            "销售退回未开具红字发票，收入冲减缺乏税务凭据"),
    # rebate_offbook_payment → 书面协议 + 按期计提 + 公司账户结算
    _atomic(_R_REBATE, "rebate_offbook_payment_agreement",
            "返利是否有书面协议？",
            "返利无书面协议，返点条件与金额可被口头随意约定"),
    _atomic(_R_REBATE, "rebate_offbook_payment_accrual",
            "返利是否按期计提？",
            "返利未按期计提，费用与负债跨期失真"),
    _atomic(_R_REBATE, "rebate_offbook_payment_settlement",
            "返利支付是否通过公司账户结算？",
            "返利以个人账户或现金支付，存在账外资金与商业贿赂风险"),
    # incentive_policy_approval → 书面化 + 审批
    _atomic(_R_INCENTIVE_POLICY, "incentive_policy_approval_written",
            "激励政策是否书面化？",
            "激励政策仅口头约定，计算与发放缺少书面依据"),
    _atomic(_R_INCENTIVE_POLICY, "incentive_policy_approval_approval",
            "激励政策是否经审批？",
            "激励政策未经审批，可被随意调整而无人把关"),
    # incentive_calculation_review → 独立复核 + 复核留痕
    _atomic(_R_INCENTIVE_CALC, "incentive_calculation_review_independent",
            "激励金额计算是否由独立岗位复核？",
            "激励金额由计算人自行确认，缺少独立复核"),
    _atomic(_R_INCENTIVE_CALC, "incentive_calculation_review_record",
            "激励计算表与复核记录是否归档？",
            "激励计算与复核过程未留痕，事后无法追溯调整依据"),
    # incentive_payment_segregation → 岗位分离 + 公司账户结算
    _atomic(_R_INCENTIVE_PAY, "incentive_payment_segregation_segregation",
            "激励支付是否由独立于计提的人员执行？",
            "激励计提与支付由同一人执行，存在多付与利益输送风险"),
    _atomic(_R_INCENTIVE_PAY, "incentive_payment_segregation_settlement",
            "激励支付是否通过公司账户结算？",
            "激励以账外方式支付，可能形成账外资金与税务风险"),
)

PLUGIN = Plugin(
    id="sales_revenue",
    name="销售与收款（应用指引第9号）",
    version="1.1.0",
    description="客户信用、定价折扣、发货开票分离、应收账龄与函证、收入截止性、"
                "销售退回、返利、客户主数据；W5 起复合题拆为原子子题。",
    scope_keywords=("销售", "贸易", "电商", "零售", "经销", "渠道", "出口"),
    rules=(
        _R_CREDIT,
        _R_PRICE,
        _R_SHIP,
        _R_AR,
        _R_REVENUE_CUT,
        _R_RETURN,
        _R_REBATE,
        _R_CUSTOMER_MASTER,
        _R_INCENTIVE_POLICY,
        _R_INCENTIVE_CALC,
        _R_INCENTIVE_PAY,
        *_ATOMIC_RULES,
    ),
)
