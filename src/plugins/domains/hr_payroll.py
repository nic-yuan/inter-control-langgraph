"""
人力资源与薪酬域 —— 《企业内部控制应用指引第3号——人力资源》

关注三类风险：关键岗位缺乏轮岗/强制休假（舞弊机会窗口）、
薪酬计算与发放缺乏独立复核（资金与人工成本失真）、
离职交接无清单（权限与资产回收失控）。
"""

from ..spec import Plugin, Rule

_P_ROTATION = (
    "制定关键岗位轮岗与强制休假制度：明确关键岗位清单、轮岗周期（一般不超过5年）、"
    "强制休假天数与期间由他人代职的要求",
    "人力资源部 / 内审", 60,
    "压缩舞弊机会窗口，及时发现岗位长期未轮换掩盖的问题",
)
_P_PAYROLL = (
    "薪酬计算与发放实行编制、审核、审批三岗分离；每月由非编制人员复核工资表并与人力台账核对；"
    "发放清单与银行代发记录逐笔核对",
    "人力资源部 / 财务部", 20,
    "确保薪酬计算准确、发放对象真实",
)
_P_PERF = (
    "建立覆盖全员的绩效考核与问责制度：指标可量化、结果可追溯，并与晋升/薪酬/问责挂钩",
    "人力资源部", 60,
    "确保责任落实有依据、考核结果可追溯",
)
_P_EXIT = (
    "制定离职交接清单：含工作移交、资产归还、账号权限回收、竞业与保密确认；"
    "离职当日禁用账号并由接收方与IT/行政共同签字确认",
    "人力资源部 / IT / 行政", 15,
    "防止离职人员权限与资产滞留",
)
_P_BG = (
    "关键岗位（财务、采购、销售、高管）入职前开展背景调查与胜任能力评估，并留存记录",
    "人力资源部", 30,
    "降低用人与廉洁风险",
)

PLUGIN = Plugin(
    id="hr_payroll",
    name="人力资源与薪酬（应用指引第3号）",
    version="1.0.0",
    description="关键岗位轮岗与强制休假、薪酬复核、绩效考核、离职交接与背景调查。",
    scope_keywords=(),
    rules=(
        Rule(
            key="key_post_rotation", area="人力资源",
            question="关键岗位（财务/采购/销售等）是否实行定期轮岗与强制休假？",
            description="关键岗位未实行轮岗与强制休假，长期未轮换形成舞弊机会窗口",
            coso_element="控制环境",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第3号——人力资源",
            remediation=_P_ROTATION, frequency="年度计划", responsible="人力资源部/内审",
            standard_ref="应用指引第3号——人力资源",
        ),
        Rule(
            key="payroll_independent_review", area="薪酬管理",
            question="薪酬计算与发放是否由编制、审核、审批分离并经独立复核？",
            description="薪酬计算与发放未经独立复核，存在虚增人员与薪酬错付风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=100, basis_hint="应用指引第3号——人力资源",
            remediation=_P_PAYROLL, frequency="每月", responsible="人力资源部/财务部",
            standard_ref="应用指引第3号——人力资源",
        ),
        Rule(
            key="performance_appraisal", area="人力资源",
            question="是否建立可量化的绩效考核与问责制度并与晋升/薪酬挂钩？",
            description="未建立绩效考核与问责机制，责任无法落实到岗到人",
            coso_element="控制环境",
            signals={"absence_of_control": True},
            loss_hint=60, basis_hint="应用指引第3号——人力资源",
            remediation=_P_PERF, frequency="季度/年度", responsible="人力资源部",
            standard_ref="应用指引第3号——人力资源",
        ),
        Rule(
            key="exit_handover_control", area="人力资源",
            question="离职是否有书面交接清单，并确认资产归还与账号权限回收？",
            description="离职交接无书面清单，账号权限与资产可能未及时回收",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=80, basis_hint="应用指引第3号——人力资源",
            remediation=_P_EXIT, frequency="每次离职", responsible="人力资源部/IT",
            standard_ref="应用指引第3号——人力资源",
        ),
        Rule(
            key="key_post_background_check", area="人力资源",
            question="关键岗位入职前是否开展背景调查与胜任能力评估？",
            description="关键岗位未做背景调查与胜任能力评估，用人与廉洁风险缺少前置筛查",
            coso_element="控制环境",
            signals={"absence_of_control": True},
            loss_hint=60, basis_hint="应用指引第3号——人力资源",
            remediation=_P_BG, frequency="每次入职", responsible="人力资源部",
            standard_ref="应用指引第3号——人力资源",
        ),
    ),
)
