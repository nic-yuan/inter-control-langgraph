"""
财务报告域 —— 《企业内部控制应用指引第14号——财务报告》

财务报告是内控有效性的"出口"。本域关注结账程序、会计政策一致性、
合并与披露、手工分录复核、往来对账——即财务报告编制链条上的关键控制。
"""

from ..spec import Plugin, Rule

_P_CLOSE = (
    "建立期末结账程序与检查清单：明确结账时间表、各科目责任人、复核层级与关账前检查项；"
    "结账完成后冻结上一期间账务",
    "财务部", 20,
    "确保期末结账按程序执行、账务及时关闭",
)
_P_POLICY = (
    "会计政策与会计估计变更须经财务负责人（重大变更经董事会）审批，评估影响并披露；"
    "同类业务保持口径一贯，变更须留痕说明",
    "财务部 / 董事会", 30,
    "确保会计处理口径一致、变更可追溯",
)
_P_CONSOL = (
    "建立合并报表编制复核：明确合并范围判定规则、内部交易与往来抵销清单，"
    "由非编制人员复核并留存复核底稿",
    "财务部", 20,
    "确保合并报表范围完整、抵销充分",
)
_P_RPT = (
    "建立关联方识别与披露机制：维护关联方清单，关联交易按制度审批并单独登记，"
    "期末与披露清单交叉核对",
    "财务部 / 董事会办公室", 30,
    "确保关联方与关联交易完整披露",
)
_P_JE = (
    "手工分录与非常规分录须附充分凭证并经独立复核；系统限制手工分录录入权限，"
    "每月导出手工分录清单由财务负责人审阅",
    "财务部", 20,
    "防止通过手工分录调节财务结果",
)
_P_RECON = (
    "建立定期对账机制：银行存款余额调节表按月编制并复核；往来款项、内部往来按季对账并出具差异说明",
    "财务部", 20,
    "确保账账、账实相符，差异及时处理",
)

PLUGIN = Plugin(
    id="financial_reporting",
    name="财务报告（应用指引第14号）",
    version="1.0.0",
    description="期末结账程序、会计政策一致性、合并报表复核、关联方披露、手工分录与对账。",
    scope_keywords=(),
    rules=(
        Rule(
            key="period_close_procedure", area="财务报告",
            question="是否建立期末结账程序与检查清单并明确复核层级？",
            description="未建立期末结账程序，结账缺乏统一时间表与复核要求，存在账务错漏风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第14号——财务报告",
            remediation=_P_CLOSE, frequency="每月/每期", responsible="财务部",
            standard_ref="应用指引第14号——财务报告",
        ),
        Rule(
            key="accounting_policy_consistency", area="财务报告",
            question="会计政策与会计估计变更是否经审批、评估影响并披露？",
            description="会计政策与估计变更未经审批或执行不一致，财务信息可比性与真实性受损",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第14号——财务报告",
            remediation=_P_POLICY, frequency="每次变更", responsible="财务部/董事会",
            standard_ref="应用指引第14号——财务报告",
        ),
        Rule(
            key="consolidation_review", area="财务报告",
            question="合并范围判定与内部交易抵销是否经非编制人员复核？",
            description="合并报表范围与抵销分录无独立复核，合并结果失真",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第14号——财务报告",
            remediation=_P_CONSOL, frequency="每期合并", responsible="财务部",
            standard_ref="应用指引第14号——财务报告",
        ),
        Rule(
            key="related_party_disclosure", area="财务报告",
            question="是否维护关联方清单并对关联交易单独审批与披露？",
            description="关联方及关联交易未系统识别与披露，存在利益输送未被发现的风险",
            coso_element="信息与沟通",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第14号——财务报告",
            remediation=_P_RPT, frequency="每期披露", responsible="财务部/董办",
            standard_ref="应用指引第14号——财务报告",
        ),
        Rule(
            key="manual_journal_review", area="财务报告",
            question="手工/非常规会计分录是否附凭证并经独立复核？",
            description="手工分录无独立复核，存在通过账务调整调节财务结果的风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第14号——财务报告",
            remediation=_P_JE, frequency="月度审阅", responsible="财务部",
            standard_ref="应用指引第14号——财务报告",
        ),
        Rule(
            key="account_reconciliation", area="财务报告",
            question="是否定期编制银行余额调节表并开展往来对账？",
            description="未定期编制调节表与往来对账，账账、账实差异不能及时发现",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第14号——财务报告",
            remediation=_P_RECON, frequency="月度/季度", responsible="财务部",
            standard_ref="应用指引第14号——财务报告",
        ),
    ),
)
