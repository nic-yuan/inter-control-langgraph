"""
合同管理域 —— 《企业内部控制应用指引第16号——合同管理》

合同是经济业务的法定载体。核心风险：签署越权（无效合同）、
未经法务/财务评审（条款失控）、无台账（履约与到期不可见）、
印章无登记（表见代理风险）。
"""

from ..spec import Plugin, Rule

_P_SIGN = (
    "建立合同分级授权签署制度：按合同金额与类型设定签署权限，禁止越权签署与倒签；"
    "授权书年度更新并在合同系统固化",
    "法务 / 总经理办公室", 20,
    "确保合同签署在授权范围内，合同合法有效",
)
_P_REVIEW = (
    "建立合同会签机制：标准合同由法务审核，非标准合同由法务+财务+业务会签；"
    "重大合同须出具书面法律意见",
    "法务 / 财务部", 20,
    "确保合同条款经专业评审，风险敞口可控",
)
_P_REGISTER = (
    "建立合同台账与归档制度：统一编号，登记对方主体、金额、期限、履约状态与责任人；"
    "原件按档案要求保管，扫描件可检索",
    "法务 / 行政部", 30,
    "确保合同可检索、履约状态可见",
)
_P_PERF = (
    "建立合同履行监控：关键节点（付款、交付、验收、质保、到期）纳入提醒；"
    "发生争议或对方违约时启动预警与追责",
    "法务 / 业务部门", 30,
    "确保合同按约履行，违约风险及时处置",
)
_P_SEAL = (
    "建立印章管理制度：印章由专人保管，使用须申请审批并登记（用章事由、文件、份数、经办人）；"
    "禁止携带印章外出，禁止在空白文件上盖章",
    "行政部 / 法务", 15,
    "防止印章滥用导致表见代理风险",
)

PLUGIN = Plugin(
    id="contract",
    name="合同管理（应用指引第16号）",
    version="1.0.0",
    description="合同分级授权签署、法务财务会签、台账归档、履约监控与印章管理。",
    scope_keywords=(),
    rules=(
        Rule(
            key="contract_sign_authority", area="合同管理",
            question="合同是否按金额与类型分级授权签署，是否存在越权或倒签？",
            description="合同签署未实行分级授权，存在越权签署与倒签，合同效力与责任归属不可控",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第16号——合同管理",
            remediation=_P_SIGN, frequency="每份合同", responsible="法务/总办会",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="contract_legal_review", area="合同管理",
            question="合同签署前是否经法务（及财务）会签评审？",
            description="合同未经法务与财务评审，条款风险（付款、违约、知识产权归属）缺乏专业把关",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第16号——合同管理",
            remediation=_P_REVIEW, frequency="每份合同", responsible="法务/财务部",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="contract_register", area="合同管理",
            question="是否建立合同台账（统一编号、登记履约状态）并按档案要求归档？",
            description="未建立合同台账与归档制度，合同不可检索，履约与到期风险不可见",
            coso_element="信息与沟通",
            signals={"absence_of_control": True},
            loss_hint=80, basis_hint="应用指引第16号——合同管理",
            remediation=_P_REGISTER, frequency="持续维护", responsible="法务/行政部",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="contract_performance_monitor", area="合同管理",
            question="是否对合同关键节点（交付/付款/验收/到期）进行履约监控与提醒？",
            description="未监控合同履行与到期节点，违约与自动续约风险不能及时处置",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=100, basis_hint="应用指引第16号——合同管理",
            remediation=_P_PERF, frequency="月度跟踪", responsible="法务/业务部门",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="seal_management", area="合同管理",
            question="印章使用是否经审批并逐次登记，是否存在空白文件盖章？",
            description="印章无使用审批与登记，存在滥用与表见代理风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第16号——合同管理",
            remediation=_P_SEAL, frequency="每次用章", responsible="行政部/法务",
            standard_ref="应用指引第16号——合同管理",
        ),
    ),
)
