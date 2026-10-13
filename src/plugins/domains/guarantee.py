"""
担保业务域 —— 《企业内部控制应用指引第12号——担保业务》

担保是典型的"表外风险"：一旦被担保方违约即转化为真实负债，且往往金额巨大。
因此本域对审批与资信调查两项按重大违规特征对待。
"""

from ..spec import Plugin, Rule

_P_AUTH = (
    "建立担保审批制度：所有担保事项须经董事会（或股东会，按公司章程与《公司法》要求）审议，"
    "禁止未经审批对外提供担保，明确为关联方担保的表决回避规则",
    "董事会 / 法务", 15,
    "确保担保事项经最高治理层审批，防止违规担保",
)
_P_CREDIT = (
    "担保前对被担保方开展资信调查：取得财务报表、征信与经营情况，评估偿债能力并出具书面意见；"
    "设定单笔与累计担保额度上限",
    "财务部 / 法务", 20,
    "确保担保决策建立在被担保方偿付能力评估之上",
)
_P_REGISTER = (
    "建立担保台账：逐笔登记被担保方、金额、期限、反担保、责任余额；"
    "按月与财务账面及或有负债披露核对",
    "财务部 / 法务", 20,
    "确保或有负债完整记录与披露",
)
_P_COUNTER = (
    "原则上要求被担保方提供反担保（抵押/质押/保证），并办理登记手续；"
    "确需免反担保的须经董事会专项审批并说明理由",
    "法务 / 财务部", 30,
    "降低代偿后的追偿落空风险",
)
_P_RECOVERY = (
    "建立代偿追偿程序：代偿发生后立即启动法律追索，计提预计负债，"
    "定期报告追偿进展并评估减值",
    "法务 / 财务部", 20,
    "确保代偿损失可控并积极追偿",
)

PLUGIN = Plugin(
    id="guarantee",
    name="担保业务（应用指引第12号）",
    version="1.0.0",
    description="担保审批、被担保方资信调查、担保台账与披露、反担保、代偿追偿。",
    scope_keywords=("担保", "融资", "借贷", "集团", "控股", "关联方"),
    rules=(
        Rule(
            key="guarantee_authorization", area="担保业务",
            question="对外担保是否全部经董事会/股东会审议（关联担保是否回避表决）？",
            description="担保事项未经董事会或股东会审批，存在违规担保与巨额或有负债风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True, "major_violation": True},
            loss_hint=500, basis_hint="应用指引第12号——担保业务",
            remediation=_P_AUTH, frequency="每笔担保", responsible="董事会/法务",
            standard_ref="应用指引第12号——担保业务",
        ),
        Rule(
            key="guarantee_credit_investigation", area="担保业务",
            question="担保前是否对被担保方开展资信调查并出具书面意见？",
            description="未对被担保方进行资信调查，担保决策缺乏偿付能力依据",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=300, basis_hint="应用指引第12号——担保业务",
            remediation=_P_CREDIT, frequency="每笔担保", responsible="财务部/法务",
            standard_ref="应用指引第12号——担保业务",
        ),
        Rule(
            key="guarantee_register", area="担保业务",
            question="是否建立担保台账并按期核对或有负债披露？",
            description="未建立担保台账，或有负债不完整，财务报表披露不充分",
            coso_element="信息与沟通",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第12号——担保业务",
            remediation=_P_REGISTER, frequency="月度核对", responsible="财务部/法务",
            standard_ref="应用指引第12号——担保业务",
        ),
        Rule(
            key="guarantee_counter_secure", area="担保业务",
            question="是否原则要求被担保方提供反担保并办理登记？",
            description="未要求反担保措施，代偿后追偿缺乏保障",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=150, basis_hint="应用指引第12号——担保业务",
            remediation=_P_COUNTER, frequency="每笔担保", responsible="法务/财务部",
            standard_ref="应用指引第12号——担保业务",
        ),
        Rule(
            key="guarantee_recovery_process", area="担保业务",
            question="发生代偿后是否有追偿与预计负债计提程序？",
            description="代偿后无追偿程序与预计负债计提，损失确认滞后且追偿落空",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="应用指引第12号——担保业务",
            remediation=_P_RECOVERY, frequency="每次代偿", responsible="法务/财务部",
            standard_ref="应用指引第12号——担保业务",
        ),
    ),
)
