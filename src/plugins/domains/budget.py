"""
全面预算域 —— 《企业内部控制应用指引第15号——全面预算》

预算失控的典型表现：编而不批（无约束力）、批而不析（执行偏差无人看）、
随意调整（预算形同虚设）、考而不核（责任落不了地）。
"""

from ..spec import Plugin, Rule

_P_PREPARE = (
    "建立预算编制与审批下达程序：明确编制口径、归口部门与时间表，预算经预算委员会审议、"
    "董事会批准后下达并与责任书挂钩",
    "财务部 / 预算委员会", 45,
    "确保预算经审批下达，具备约束力",
)
_P_ANALYSIS = (
    "建立预算执行分析机制：每月编制执行情况表，对偏差超过阈值（如±10%）的项目要求责任部门说明，"
    "形成分析报告报管理层",
    "财务部 / 各业务部门", 20,
    "确保预算执行偏差被及时识别与纠偏",
)
_P_ADJUST = (
    "预算调整须经申请、审核与分级审批，年中调整次数与幅度受控；禁止以调整规避考核",
    "财务部 / 预算委员会", 30,
    "确保预算严肃性，调整可追溯",
)
_P_ASSESS = (
    "将预算执行结果纳入绩效考核：明确考核指标、评分规则与奖惩，考核结果与部门及负责人绩效挂钩",
    "人力资源部 / 财务部", 60,
    "确保预算责任落实并可问责",
)

PLUGIN = Plugin(
    id="budget",
    name="全面预算（应用指引第15号）",
    version="1.0.0",
    description="预算编制审批下达、执行分析、调整控制与预算考核。",
    scope_keywords=(),
    rules=(
        Rule(
            key="budget_preparation_approval", area="全面预算",
            question="年度预算是否经预算委员会审议、董事会批准后正式下达？",
            description="预算编制未经审批下达，预算缺乏正式约束力",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第15号——全面预算",
            remediation=_P_PREPARE, frequency="年度", responsible="财务部/预算委员会",
            standard_ref="应用指引第15号——全面预算",
        ),
        Rule(
            key="budget_execution_analysis", area="全面预算",
            question="是否每月开展预算执行分析并要求责任部门说明重大偏差？",
            description="未定期开展预算执行分析，执行偏差不能及时识别与纠偏",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=80, basis_hint="应用指引第15号——全面预算",
            remediation=_P_ANALYSIS, frequency="月度", responsible="财务部/业务部门",
            standard_ref="应用指引第15号——全面预算",
        ),
        Rule(
            key="budget_adjustment_control", area="全面预算",
            question="预算调整是否经申请、审核与分级审批并受次数/幅度约束？",
            description="预算调整无审批约束，预算丧失严肃性，存在以调整规避考核的风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=100, basis_hint="应用指引第15号——全面预算",
            remediation=_P_ADJUST, frequency="每次调整", responsible="财务部/预算委员会",
            standard_ref="应用指引第15号——全面预算",
        ),
        Rule(
            key="budget_assessment", area="全面预算",
            question="预算执行结果是否纳入部门与负责人绩效考核？",
            description="预算执行未纳入考核，预算责任无法落实到岗到人",
            coso_element="控制环境",
            signals={"absence_of_control": True},
            loss_hint=60, basis_hint="应用指引第15号——全面预算",
            remediation=_P_ASSESS, frequency="年度考核", responsible="人力资源部/财务部",
            standard_ref="应用指引第15号——全面预算",
        ),
    ),
)
