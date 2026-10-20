"""
对外投资投后管理域 —— 《企业内部控制应用指引第6号——资金活动》《第16号——合同管理》

并入来源：原「Skill 04 - 投后管理」（v3.0）。
**转化说明**：原 Skill 是投资经理的作业工具（跟踪里程碑、记重大事项、算估值），
本插件检查的是"投后管理这项内控是否存在且有效运行"——
投出去之后没人管，是实务里最常见的资产失控点：钱出去了，信息没回来，
减值没人提，等出事才发现被投企业早就变了样。

《应用指引第6号——资金活动》对投资的要求覆盖"投前论证—审批—投后跟踪—处置"，
投后是其中最容易空转的一环。
"""

from ..spec import Plugin, Rule

_P_SYSTEM = (
    "建立投后管理制度：明确投后管理责任人、信息获取方式（定期报表/董监事席位）、"
    "报告频率与决策权限，投资协议中约定信息权与检查权",
    "投资管理 / 财务部", 20,
    "确保投后有专人、有规程、有信息来源",
)
_P_MILESTONE = (
    "建立里程碑跟踪台账：记录融资、产品、营收、合规等里程碑的约定目标与实际进展，"
    "状态按 达成/进行中/有风险/延期 分类并按季更新",
    "投资管理", 30,
    "确保被投企业是否按计划发展可量化追踪",
)
_P_FINANCIAL = (
    "建立财务监控机制：按季获取财务报表与现金流数据，设定预警阈值"
    "（如现金低于 X 个月、收入低于预测 X%），触发预警即启动专项评估",
    "投资管理 / 财务部", 30,
    "确保经营恶化能被提前发现，而非等到年报",
)
_P_EVENTS = (
    "建立重大事项报告与登记：诉讼仲裁、行政处罚、核心人员离职、股权变动、"
    "对赌条件触发等须在知悉后登记并上报投资决策机构",
    "投资管理 / 法务", 20,
    "确保重大事项不遗漏、处置有记录",
)
_P_TEAM = (
    "建立核心团队稳定性监控：创始人及关键岗位变动纳入跟踪，出现核心人员离职"
    "时评估对经营与估值的影响",
    "投资管理", 30,
    "防止核心人员流失导致投资价值骤降而无人察觉",
)
_P_IMPAIRMENT = (
    "建立估值跟踪与减值测试：至少每年对被投项目做估值复核，出现减值迹象时"
    "按会计准则进行减值测试并经审批",
    "财务部", 30,
    "防止长期股权投资账面价值长期虚高",
)
_P_GOVERNANCE = (
    "落实治理参与：按投资协议派驻董监事或观察员，重大事项行使表决权并留存"
    "表决记录；未派驻的须有替代信息渠道",
    "投资管理 / 董事会办公室", 20,
    "确保出资方在重大决策中有话语权",
)
_P_EXIT = (
    "建立退出管理机制：明确退出触发条件、决策程序与估值依据，"
    "退出方案须经投资决策机构审批并留档",
    "投资管理 / 投资决策机构", 30,
    "防止退出决策随意化、无估值依据",
)

PLUGIN = Plugin(
    id="post_investment",
    name="对外投资投后管理（应用指引第6号）",
    version="1.0.0",
    description="投后管理制度与信息权、里程碑跟踪、财务监控、重大事项登记、"
                "团队稳定性、估值与减值、治理参与、退出管理。",
    scope_keywords=("投资", "投后", "股权", "被投", "基金", "并购", "参股"),
    rules=(
        Rule(
            key="post_inv_management_system", area="对外投资",
            question="是否建立投后管理制度（责任人、报告频率、信息权约定）？",
            description="投后管理无制度与责任人，出资后对被投企业缺乏持续跟踪手段",
            coso_element="控制环境",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第6号——资金活动",
            remediation=_P_SYSTEM, frequency="持续", responsible="投资管理/财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_milestone_tracking", area="对外投资",
            question="是否建立被投项目里程碑台账并按季更新状态？",
            description="无里程碑跟踪，被投企业是否按投资时的计划发展无从判断",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=100, basis_hint="应用指引第6号——资金活动",
            remediation=_P_MILESTONE, frequency="季度", responsible="投资管理",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_financial_monitoring", area="对外投资",
            question="是否按季获取被投企业财务与现金流数据并设预警阈值？",
            description="缺乏财务监控与预警，被投企业现金流断裂等风险发现严重滞后",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第6号——资金活动",
            remediation=_P_FINANCIAL, frequency="季度", responsible="投资管理/财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_material_events", area="对外投资",
            question="重大事项（诉讼/处罚/核心人员离职/股权变动）是否登记并上报？",
            description="重大事项无登记与上报机制，风险事件被遗漏或知悉过晚",
            coso_element="信息与沟通",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第6号——资金活动",
            remediation=_P_EVENTS, frequency="触发时", responsible="投资管理/法务",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_team_stability", area="对外投资",
            question="是否跟踪创始人及核心团队变动并评估影响？",
            description="核心团队变动未跟踪，投资价值可能因关键人员流失骤降而不自知",
            coso_element="风险评估",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="应用指引第6号——资金活动",
            remediation=_P_TEAM, frequency="季度", responsible="投资管理",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_valuation_impairment", area="对外投资",
            question="是否至少每年做估值复核并在出现减值迹象时做减值测试？",
            description="未做估值跟踪与减值测试，长期股权投资账面价值可能严重偏离实际",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=160, basis_hint="应用指引第6号——资金活动",
            remediation=_P_IMPAIRMENT, frequency="年度", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_governance_participation", area="对外投资",
            question="是否按协议派驻董监事或建立替代信息渠道并留存表决记录？",
            description="未落实治理参与，出资方在重大决策中无话语权，信息获取被动",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=130, basis_hint="应用指引第6号——资金活动",
            remediation=_P_GOVERNANCE, frequency="每次表决", responsible="投资管理/董办",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="post_inv_exit_management", area="对外投资",
            question="退出是否有明确触发条件、决策程序与估值依据？",
            description="退出决策无触发条件与估值依据，处置价格与时机缺乏支撑",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=140, basis_hint="应用指引第6号——资金活动",
            remediation=_P_EXIT, frequency="触发时", responsible="投资管理/投资决策机构",
            standard_ref="应用指引第6号——资金活动",
        ),
    ),
)
