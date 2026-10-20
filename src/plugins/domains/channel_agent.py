"""
代理商 / 渠道管理域 —— 《企业内部控制应用指引第9号——销售业务》《第16号——合同管理》

并入来源：原「Skill 02 - 代理商风险识别」（v1.1.0，淘宝闪购/菜鸟业务线）。
**转化说明**：原 Skill 是"业务怎么扫风险"的作业 SOP（调接口查工商/司法/处罚/
黑名单），本插件是"内控有没有到位"的检查规则（有没有建立准入尽调制度、
有没有持续监控与退出机制）。两者不是一回事：Skill 教人怎么查，本域检查
"会不会查、查了有没有留痕、查出来有没有处置"。

渠道管理的实质风险：代理商是企业的延伸，出事算在企业头上（行政处罚、
消费者投诉、品牌声誉），但企业对它往往只有销售指标、没有控制手段。
"""

from ..spec import Plugin, Rule

_P_ENTRY = (
    "建立代理商准入尽调制度：合作前核验工商登记、司法诉讼与被执行、行政处罚、"
    "经营异常与黑名单状态，形成尽调报告并留存；尽调不通过的不得签约",
    "渠道管理 / 法务", 20,
    "确保合作方无重大合规风险，准入有据可查",
)
_P_GRADE = (
    "建立代理商分级授权与区域/价格管理制度：明确代理层级、授权区域、价格政策与"
    "授权期限，超区域、超价格销售须审批",
    "销售 / 渠道管理", 20,
    "防止窜货、价格失控与授权滥用",
)
_P_MONITOR = (
    "建立代理商持续监控机制：按季度复扫工商与司法风险，发生经营异常、行政处罚、"
    "被执行或舆情事件时触发预警并暂停合作",
    "渠道管理 / 内控", 30,
    "确保合作期风险变化能及时发现与处置",
)
_P_BLACKLIST = (
    "建立黑名单与退出机制：对严重违法失信、重大处罚或损害品牌利益的代理商"
    "纳入黑名单并终止合作，明确库存、账款与客户的交接安排",
    "渠道管理 / 法务", 20,
    "确保风险主体能被及时清退，退出过程受控",
)
_P_SETTLE = (
    "建立返利与保证金管理制度：返利政策经审批，计算口径书面化并逐期复核；"
    "保证金收取、扣罚与退还均有审批与记录",
    "财务部 / 销售", 30,
    "防止返利与保证金成为利益输送通道",
)
_P_RELATED = (
    "建立关联方与利益冲突申报：员工及近亲属持股或任职的代理商须申报并回避，"
    "关联交易按关联交易制度审批与披露",
    "内控 / 审计", 20,
    "防止通过代理商进行利益输送",
)
_P_AUTH_DOC = (
    "建立代理授权书管理制度：授权书统一编号、载明范围与期限、到期自动失效；"
    "不得出具空白授权书，作废授权书须回收",
    "渠道管理 / 行政", 15,
    "防止授权书滥用导致表见代理",
)
_P_RENEW = (
    "建立续约评估机制：合同到期前对代理商做综合评估（业绩、合规、投诉、风险扫描结果），"
    "评估结论作为是否续约的依据并留档",
    "渠道管理 / 销售", 30,
    "确保续约不是自动延续而是有依据的决策",
)

PLUGIN = Plugin(
    id="channel_agent",
    name="代理商与渠道管理（应用指引第9号/第16号）",
    version="1.0.0",
    description="代理商准入尽调、分级授权、持续监控、黑名单与退出、返利保证金、"
                "关联方回避、授权书管理与续约评估。",
    scope_keywords=("代理", "渠道", "经销商", "分销", "加盟", "服务商"),
    rules=(
        Rule(
            key="agent_entry_due_diligence", area="渠道管理",
            question="引入代理商前是否做准入尽调（工商/司法/行政处罚/黑名单）并留档？",
            description="代理商准入未做合规尽调，合作方经营异常、失信或受处罚的风险不可见",
            coso_element="风险评估",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第9号——销售业务",
            remediation=_P_ENTRY, frequency="每个新代理商", responsible="渠道管理/法务",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="agent_grading_authorization", area="渠道管理",
            question="是否明确代理商层级、授权区域、价格政策与授权期限？",
            description="代理商分级授权与区域价格政策缺失，窜货与价格失控风险不可控",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="应用指引第9号——销售业务",
            remediation=_P_GRADE, frequency="年度复核", responsible="销售/渠道管理",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="agent_ongoing_monitoring", area="渠道管理",
            question="是否对在合作代理商做定期风险复扫并对异常触发预警？",
            description="合作期无持续风险监控，代理商被处罚、被执行或经营恶化不能及时发现",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=100, basis_hint="应用指引第9号——销售业务",
            remediation=_P_MONITOR, frequency="季度", responsible="渠道管理/内控",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="agent_blacklist_exit", area="渠道管理",
            question="是否建立代理商黑名单与退出机制（终止条件、交接安排）？",
            description="无黑名单与退出机制，问题代理商无法及时清退，风险持续外溢",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=130, basis_hint="应用指引第16号——合同管理",
            remediation=_P_BLACKLIST, frequency="触发时", responsible="渠道管理/法务",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="agent_rebate_deposit_control", area="渠道管理",
            question="返利政策与保证金是否经审批、计算是否复核、扣退是否有记录？",
            description="返利与保证金缺乏审批与复核，存在利益输送与款项流失风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第9号——销售业务",
            remediation=_P_SETTLE, frequency="每期结算", responsible="财务部/销售",
            standard_ref="应用指引第9号——销售业务",
        ),
        Rule(
            key="agent_related_party_declaration", area="渠道管理",
            question="是否要求申报员工及近亲属在代理商的持股/任职并回避？",
            description="关联方与利益冲突未申报，存在通过代理商输送利益的通道",
            coso_element="控制环境",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第16号——合同管理",
            remediation=_P_RELATED, frequency="年度申报", responsible="内控/审计",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="agent_authorization_letter", area="渠道管理",
            question="代理授权书是否统一编号、载明范围期限并对作废件回收？",
            description="授权书管理混乱，空白或过期授权书可能形成表见代理",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=90, basis_hint="应用指引第16号——合同管理",
            remediation=_P_AUTH_DOC, frequency="每次出具", responsible="渠道管理/行政",
            standard_ref="应用指引第16号——合同管理",
        ),
        Rule(
            key="agent_renewal_assessment", area="渠道管理",
            question="代理商续约前是否做综合评估（业绩/合规/投诉/风险）并留档？",
            description="续约无评估依据，合同自动延续使风险代理商长期留存",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=80, basis_hint="应用指引第16号——合同管理",
            remediation=_P_RENEW, frequency="每次续约", responsible="渠道管理/销售",
            standard_ref="应用指引第16号——合同管理",
        ),
    ),
)
