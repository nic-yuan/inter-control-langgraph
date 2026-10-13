"""
工程项目域 —— 《企业内部控制应用指引第11号——工程项目》

工程项目金额大、周期长、变更频繁，是资金流失与腐败高发领域。
控制要点：立项、概预算、招标、变更签证、竣工决算五个关口。
"""

from ..spec import Plugin, Rule

_P_APPROVAL = (
    "建立工程立项审批制度：项目须纳入年度投资计划，编制项目建议书与可行性研究报告，"
    "按权限审批后实施；禁止先建后批",
    "工程部 / 总办会", 30,
    "确保工程项目经论证与审批后实施",
)
_P_BUDGET = (
    "编制工程概预算并经审批；建立预算执行台账，超预算支出须事前审批；"
    "进度款支付与形象进度、监理签认挂钩",
    "工程部 / 财务部", 30,
    "确保工程投资受预算约束、付款与进度匹配",
)
_P_BIDDING = (
    "依法依规组织招标：达到法定规模标准的项目必须招标，编制招标文件与评标办法，"
    "评标委员会独立评审并全程留痕；关联方参与须回避并披露",
    "工程部 / 采购部 / 法务", 30,
    "确保承包方选择公开公平、程序合规",
)
_P_CHANGE = (
    "建立工程变更与现场签证管理：变更须经设计、监理、造价与审批人共同签认，"
    "累计变更超阈值须重新审批；禁止事后补签",
    "工程部 / 造价", 20,
    "防止工程变更与签证失控导致投资超概",
)
_P_SETTLEMENT = (
    "工程完工须组织竣工验收并编制竣工决算，委托审计（或内审）对决算进行审核，"
    "凭决算与验收资料办理尾款与资产转固",
    "工程部 / 财务部 / 内审", 45,
    "确保工程成本真实、资产及时转固",
)

PLUGIN = Plugin(
    id="engineering",
    name="工程项目（应用指引第11号）",
    version="1.0.0",
    description="工程立项、概预算控制、招标合规、变更签证、竣工验收与决算审计。",
    scope_keywords=("工程", "基建", "施工", "建筑", "装修", "厂房", "产线建设"),
    rules=(
        Rule(
            key="eng_project_approval", area="工程项目",
            question="工程项目是否纳入年度计划并经可行性论证与审批后实施？",
            description="工程立项未审批或未纳入年度投资计划，存在先建后批与投资失控风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=250, basis_hint="应用指引第11号——工程项目",
            remediation=_P_APPROVAL, frequency="每次立项", responsible="工程部/总办会",
            standard_ref="应用指引第11号——工程项目",
        ),
        Rule(
            key="eng_budget_control", area="工程项目",
            question="工程概预算是否经审批，超预算支出是否事前审批？",
            description="概预算未经审批且超预算无审批，工程投资缺乏约束，存在资金超付风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=300, basis_hint="应用指引第11号——工程项目",
            remediation=_P_BUDGET, frequency="按进度款", responsible="工程部/财务部",
            standard_ref="应用指引第11号——工程项目",
        ),
        Rule(
            key="eng_bidding_compliance", area="工程项目",
            question="达到法定规模标准的工程项目是否依法招标，评标是否独立留痕？",
            description="应招标未招标或招标程序不规范，承包方选择缺乏公正性与合规性",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True, "major_violation": True},
            loss_hint=400, basis_hint="应用指引第11号——工程项目",
            remediation=_P_BIDDING, frequency="每次招标", responsible="工程部/采购部",
            standard_ref="应用指引第11号——工程项目",
        ),
        Rule(
            key="eng_change_control", area="工程项目",
            question="工程变更与现场签证是否经设计、监理、造价与审批人共同签认？",
            description="工程变更与签证无审批，存在虚增工程量与投资超概风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第11号——工程项目",
            remediation=_P_CHANGE, frequency="每次变更", responsible="工程部/造价",
            standard_ref="应用指引第11号——工程项目",
        ),
        Rule(
            key="eng_completion_settlement", area="工程项目",
            question="工程是否组织竣工验收并编制竣工决算且经审计审核？",
            description="竣工验收与决算审计缺失，工程成本不实、资产未及时转固",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第11号——工程项目",
            remediation=_P_SETTLEMENT, frequency="每次竣工", responsible="工程部/财务部/内审",
            standard_ref="应用指引第11号——工程项目",
        ),
    ),
)
