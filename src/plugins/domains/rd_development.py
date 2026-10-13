"""
研究与开发域 —— 《企业内部控制应用指引第10号——研究与开发》

核心风险集中在"钱"与"成果"两端：研发费用归集口径不清（影响加计扣除与
资本化判断），以及成果验收与知识产权归属未约定（成果流失）。
"""

from ..spec import Plugin, Rule

_P_APPROVAL = (
    "建立研发立项审批制度：项目须提交可行性研究报告与预算，经技术、财务、管理层联合评审后下达；"
    "立项文件与预算一并归档",
    "研发部 / 财务部", 30,
    "确保研发立项经论证与审批，资源投入有依据",
)
_P_COST = (
    "建立研发费用辅助账：按项目独立归集人员人工、直接投入、折旧摊销、委外费用；"
    "明确研究阶段与开发阶段划分及资本化条件，并与加计扣除申报口径衔接",
    "财务部 / 研发部", 30,
    "确保研发费用归集准确、资本化判断有依据",
)
_P_STAGE = (
    "设立阶段评审（里程碑）与中止退出机制：每个节点评审技术可行性与预算执行，"
    "未通过评审的项目及时止损",
    "研发部 / 项目管理", 45,
    "确保研发过程受控，失败项目及时止损",
)
_P_RESULT = (
    "研发成果须验收并形成书面报告；明确知识产权归属、保密义务与成果转化收益分配；"
    "及时申请专利/软著登记",
    "研发部 / 法务", 45,
    "确保研发成果归属清晰、权利得到保护",
)
_P_OUTSOURCE = (
    "委外研发须签订合同并明确交付标准、验收方式与知识产权归属；"
    "付款按里程碑与验收单据支付，禁止预付全款",
    "研发部 / 财务部", 30,
    "防止委外研发费用损失与成果权属争议",
)

PLUGIN = Plugin(
    id="rd_development",
    name="研究与开发（应用指引第10号）",
    version="1.0.0",
    description="研发立项审批、费用归集、阶段评审、成果验收与知识产权、委外研发控制。",
    scope_keywords=("研发", "科技", "软件", "技术", "高新技术", "专精特新", "生物医药"),
    rules=(
        Rule(
            key="rd_project_approval", area="研究与开发",
            question="研发项目是否经可行性论证与预算评审后审批立项？",
            description="研发立项未经审批与可行性论证，资源投入缺乏依据与约束",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第10号——研究与开发",
            remediation=_P_APPROVAL, frequency="每次立项", responsible="研发部/财务部",
            standard_ref="应用指引第10号——研究与开发",
        ),
        Rule(
            key="rd_cost_collection", area="研究与开发",
            question="研发费用是否按项目独立归集，并明确研究/开发阶段划分与资本化条件？",
            description="研发费用归集口径不清晰、未独立核算，影响资本化判断与费用真实性",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第10号——研究与开发",
            remediation=_P_COST, frequency="月度归集", responsible="财务部/研发部",
            standard_ref="应用指引第10号——研究与开发",
        ),
        Rule(
            key="rd_stage_review", area="研究与开发",
            question="研发过程是否设置阶段评审（里程碑）与中止退出机制？",
            description="研发过程无阶段性评审与中止机制，失败项目不能及时止损",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="应用指引第10号——研究与开发",
            remediation=_P_STAGE, frequency="按里程碑", responsible="研发部/项目管理",
            standard_ref="应用指引第10号——研究与开发",
        ),
        Rule(
            key="rd_result_acceptance", area="研究与开发",
            question="研发成果是否经验收并书面约定知识产权归属与保密义务？",
            description="研发成果未验收且知识产权归属未约定，存在成果流失与权属争议风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第10号——研究与开发",
            remediation=_P_RESULT, frequency="每次结项", responsible="研发部/法务",
            standard_ref="应用指引第10号——研究与开发",
        ),
        Rule(
            key="rd_outsourcing_control", area="研究与开发",
            question="委外研发是否签订合同明确交付标准、验收与知识产权归属？",
            description="委外研发未约定交付标准与成果归属，付款与验收缺乏控制",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="应用指引第10号——研究与开发",
            remediation=_P_OUTSOURCE, frequency="每份委外合同", responsible="研发部/财务部",
            standard_ref="应用指引第10号——研究与开发",
        ),
    ),
)
