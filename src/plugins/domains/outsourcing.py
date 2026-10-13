"""
业务外包域 —— 《企业内部控制应用指引第13号——业务外包》

外包的本质是把业务交给第三方，但**责任不能外包**。控制要点：
外包范围决策、承包方准入、合同约束、服务质量监控、数据安全。
"""

from ..spec import Plugin, Rule

_P_SCOPE = (
    "建立外包决策制度：明确可外包/不可外包业务边界，外包方案须论证成本、风险与核心能力影响，"
    "并经管理层审批",
    "业务部门 / 总经理办公室", 30,
    "确保外包决策经过论证与审批",
)
_P_VENDOR = (
    "建立承包方准入与评价机制：资质审查、现场考察、比选或招标，建立合格承包方名录并年度复评",
    "采购部 / 业务部门", 30,
    "确保承包方具备履约能力且选择公正",
)
_P_CONTRACT = (
    "外包须签订书面合同：明确服务范围、SLA、验收标准、价格与付款条件、保密与知识产权、"
    "违约责任与退出安排",
    "法务 / 业务部门", 30,
    "确保外包关系受合同约束、权责清晰",
)
_P_MONITOR = (
    "建立外包服务质量监控：按 SLA 定期考核并出具评价报告，验收单据作为付款依据；"
    "连续不达标启动约谈、扣款或替换",
    "业务部门 / 采购部", 30,
    "确保外包服务质量受控、付款与结果挂钩",
)
_P_DATA = (
    "外包涉及数据处理的须约定数据安全与保密责任：数据分级、最小必要提供、禁止二次使用、"
    "服务结束后的数据销毁或返还，并开展合规评估",
    "法务 / 信息安全", 30,
    "防止外包环节数据泄露与合规责任落空",
)

PLUGIN = Plugin(
    id="outsourcing",
    name="业务外包（应用指引第13号）",
    version="1.0.0",
    description="外包范围审批、承包方准入、合同约束、服务质量监控与外包数据安全。",
    scope_keywords=("外包", "代工", "委托", "第三方", "劳务", "客服外包", "云服务商"),
    rules=(
        Rule(
            key="outsourcing_scope_approval", area="业务外包",
            question="外包范围与方案是否经过论证并按权限审批？",
            description="外包范围与决策未审批，核心业务可能被外包且缺乏风险评估",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第13号——业务外包",
            remediation=_P_SCOPE, frequency="每次外包决策", responsible="业务部门/总办会",
            standard_ref="应用指引第13号——业务外包",
        ),
        Rule(
            key="outsourcing_vendor_selection", area="业务外包",
            question="承包方是否经资质审查与比选/招标，并纳入合格名录年度复评？",
            description="承包方选择无准入与比选，履约能力与选择公正性缺乏保障",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第13号——业务外包",
            remediation=_P_VENDOR, frequency="每次选聘", responsible="采购部/业务部门",
            standard_ref="应用指引第13号——业务外包",
        ),
        Rule(
            key="outsourcing_contract_terms", area="业务外包",
            question="外包是否签订书面合同并明确 SLA、验收标准、保密与违约责任？",
            description="外包无合同或条款不完整，服务质量与责任归属缺乏约束",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第13号——业务外包",
            remediation=_P_CONTRACT, frequency="每份合同", responsible="法务/业务部门",
            standard_ref="应用指引第13号——业务外包",
        ),
        Rule(
            key="outsourcing_quality_monitor", area="业务外包",
            question="是否按 SLA 定期考核外包服务质量并以验收结果作为付款依据？",
            description="未监控外包服务质量，付款与交付结果脱钩，存在付费未获相应服务风险",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=100, basis_hint="应用指引第13号——业务外包",
            remediation=_P_MONITOR, frequency="月度/季度考核", responsible="业务部门/采购部",
            standard_ref="应用指引第13号——业务外包",
        ),
        Rule(
            key="outsourcing_data_security", area="业务外包",
            question="外包涉及数据时是否约定数据分级、保密责任与终止后数据销毁/返还？",
            description="外包未约定数据安全与保密责任，存在数据泄露与合规责任落空风险",
            coso_element="信息与沟通",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第13号——业务外包",
            remediation=_P_DATA, frequency="每份合同/年度评估", responsible="法务/信息安全",
            standard_ref="应用指引第13号——业务外包",
        ),
    ),
)
