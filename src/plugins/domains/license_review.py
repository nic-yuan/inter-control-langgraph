"""
证照与资质核验域 —— **需外部数据源，默认不启用**

说明：证照有效期、经营范围、处罚记录等必须以官方数据源（国家企业信用信息公示系统、
行业监管平台）为准，由模型"推测"是不可接受的。因此本插件标记
`requires_external=True`，默认不参与检查；只有宿主显式接入数据源并调用
`enable_external(["license_review"])` 后才会生效。

这是插件协议的一项硬约束演示：**没有数据源就不得装作查过**。
"""

from ..spec import Plugin, Rule

_P_LICENSE = (
    "接入官方数据源（国家企业信用信息公示系统等）建立证照台账自动核验："
    "证照到期前 90 天预警，过期证照自动标红并冻结相关业务",
    "合规 / 行政部", 30,
    "确保经营资质持续有效，避免无证经营",
)
_P_SCOPE = (
    "建立经营范围合规校验：实际经营业务与执照登记范围、许可证载范围逐项比对，"
    "超范围经营须先取证后开展",
    "合规 / 法务", 30,
    "防止超范围经营触发行政处罚",
)
_P_PENALTY = (
    "定期检索行政处罚与经营异常名录：命中后评估对资质、招投标与融资的影响并上报",
    "合规 / 法务", 20,
    "确保失信与处罚信息被及时发现与处置",
)

# —— 证照操作层检查点（并入自「Skill 01 - 证照资质审核」v1.3.0）——
# 转化说明：原 Skill 是"怎么核验证照真伪与过期"的作业 SOP，
# 这里检查的是"台账、核验、变更三件事有没有制度"。
# 背景：本域 requires_external=True（无官方数据源默认不启用），
# 但"有没有建台账、有没有核验记录、变更是否及时办理"这些**内控设计问题**
# 不需要外部数据源也能查 —— 补上这三条，本域在离线场景也并非全无用。
_P_LEDGER = (
    "建立证照分类台账：按经营所需逐项登记证照名称、编号、发证机关、有效期、"
    "保管责任人与原件存放地，指定合规岗负责维护",
    "合规 / 行政部", 20,
    "确保经营所需证照家底清楚、责任到人",
)
_P_AUTHENTICITY = (
    "建立证照真伪核验流程：取得证照时与发证机关公示信息或国家企业信用信息公示系统"
    "逐项比对，核验人、核验日期与比对结果留痕；发现不符即启动核查",
    "合规 / 法务", 20,
    "防止伪造、变造或过期证照进入合作与经营环节",
)
_P_CHANGE = (
    "建立证照变更与延续办理机制：名称、地址、经营范围、法定代表人变更及证照延续、"
    "注销均须在规定期限内办理，并在办结后同步更新台账",
    "合规 / 行政部", 30,
    "防止证照信息与实际不一致、延续逾期导致资质中断",
)

PLUGIN = Plugin(
    id="license_review",
    name="证照与资质核验（需外部数据源）",
    version="1.0.0",
    description="营业执照/许可证有效期、经营范围合规、处罚与异常名录。需官方数据源，默认不启用。",
    requires_external=True,
    enabled=True,
    scope_keywords=("证照", "资质", "许可", "医疗", "食品", "教育", "金融", "危化"),
    rules=(
        Rule(
            key="license_validity_check", area="资质证照",
            question="是否接入官方数据源对营业执照与许可证有效期进行自动核验与预警？",
            description="证照有效期未做系统化核验与到期预警，存在证照过期仍继续经营的风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="企业内部控制基本规范",
            remediation=_P_LICENSE, frequency="月度核验", responsible="合规/行政部",
            standard_ref="企业内部控制基本规范",
        ),
        Rule(
            key="business_scope_compliance", area="资质证照",
            question="实际经营业务是否与执照登记范围、许可证载范围逐项比对校验？",
            description="未校验经营范围与许可证载范围一致性，存在超范围经营风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="企业内部控制基本规范",
            remediation=_P_SCOPE, frequency="季度比对", responsible="合规/法务",
            standard_ref="企业内部控制基本规范",
        ),
        Rule(
            key="penalty_record_screening", area="资质证照",
            question="是否定期检索行政处罚与经营异常名录并评估影响？",
            description="未定期检索处罚与经营异常信息，失信风险不能及时发现与处置",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=100, basis_hint="企业内部控制基本规范",
            remediation=_P_PENALTY, frequency="季度检索", responsible="合规/法务",
            standard_ref="企业内部控制基本规范",
        ),
        Rule(
            key="license_ledger_completeness", area="资质证照",
            question="是否建立证照分类台账（名称、编号、有效期、责任人、原件存放）？",
            description="证照无统一台账，家底不清、责任不明，过期与缺失不能被及时发现",
            coso_element="信息与沟通",
            signals={"absence_of_control": True},
            loss_hint=100, basis_hint="企业内部控制基本规范",
            remediation=_P_LEDGER, frequency="持续维护", responsible="合规/行政部",
            standard_ref="企业内部控制基本规范",
        ),
        Rule(
            key="license_authenticity_verification", area="资质证照",
            question="取得证照时是否与官方公示信息比对并留存核验记录？",
            description="证照未做真伪核验或核验无留痕，伪造、变造证照可能进入经营与采购环节",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="企业内部控制基本规范",
            remediation=_P_AUTHENTICITY, frequency="每次取得", responsible="合规/法务",
            standard_ref="企业内部控制基本规范",
        ),
        Rule(
            key="license_change_renewal_filing", area="资质证照",
            question="证照变更、延续与注销是否在规定期限内办理并同步更新台账？",
            description="证照变更与延续办理不及时，证照信息与实际不符或资质中断",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=120, basis_hint="企业内部控制基本规范",
            remediation=_P_CHANGE, frequency="触发时", responsible="合规/行政部",
            standard_ref="企业内部控制基本规范",
        ),
    ),
)
