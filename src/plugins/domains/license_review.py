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
    ),
)
