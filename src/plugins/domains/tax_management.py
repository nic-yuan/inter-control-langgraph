"""
税务管理域 —— 《企业内部控制基本规范》第三十八条 + 税收征管法

税务不单独成"应用指引"，但对中小企业是最高频的合规风险源：发票违规
（含虚开）、进销项不匹配、优惠资格不符、关联交易转让定价。

**口径声明**：本域只检查"税务内部控制是否存在"，不提供税务筹划意见，
也不判断具体适用税率 —— 后者属专业税务师职责，本产品不越界。
"""

from ..spec import Plugin, Rule

_P_INVOICE = (
    "建立发票管理制度：进项发票须在开具后及时认证/勾选并核对票面信息与合同、"
    "收货一致；销项发票按实际业务开具，禁止虚开、代开、大头小尾",
    "财务部", 15,
    "确保发票流与业务流一致，控制虚开风险",
)
_P_FILING = (
    "建立纳税申报复核制度：申报表由制表人之外的岗位复核，"
    "申报前核对账面与申报口径差异并留档，按期申报缴纳",
    "财务部", 10,
    "确保申报数据准确、及时，避免滞纳金与处罚",
)
_P_PREF = (
    "税收优惠资格（高新、小微、研发加计扣除等）须建立认定条件持续符合性检查："
    "按指标（研发费占比、科技人员占比、应纳税所得额）季度复核，不达标时及时报告",
    "财务部 / 研发部", 30,
    "防止优惠资格被追溯取消并补税",
)
_P_TP = (
    "关联交易须遵循独立交易原则：关联方购销、资金拆借、服务费定价须有"
    "可比性分析或定价政策文档，年度关联交易申报同步完成",
    "财务部 / 法务", 30,
    "控制转让定价调整与补税风险",
)
_P_TAX_RISK = (
    "建立税务风险自查机制：每年至少一次对主要税种（增值税、企业所得税、"
    "个税代扣代缴）开展自查，重大事项（重组、大额资产处置）事前咨询专业意见",
    "财务部", 30,
    "提前识别并化解税务争议",
)
_P_ARCHIVE = (
    "涉税资料（合同、发票、报关单、备案资料、优惠认定文件）按税种与年度归档，"
    "保存期限符合征管法要求，税务稽查时可调阅",
    "财务部 / 行政", 20,
    "确保税务稽查时举证充分",
)
_P_CB_TAX = (
    "跨境业务的常设机构与代扣代缴义务须逐国梳理：境外平台销售、"
    "境外服务费支付须判断是否构成常设机构并履行代扣代缴",
    "财务部 / 税务顾问", 30,
    "控制跨境税务合规风险（须专业税务师确认）",
)

PLUGIN = Plugin(
    id="tax_management",
    name="税务管理（基本规范第38条）",
    version="1.0.0",
    description="发票管理、申报复核、税收优惠资格、关联交易定价、税务自查、"
                "资料归档、跨境税务。仅检查税务内控是否存在，不提供筹划意见。",
    scope_keywords=("税务", "纳税", "发票", "出口", "跨境", "所有"),
    rules=(
        Rule(
            key="invoice_management_control", area="税务管理",
            question="进项发票是否核对票货一致，销项是否按实际业务开具？",
            description="发票管理缺乏核对机制，存在取得虚开发票或虚开销项的风险（涉刑事风险）",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True,
                     "major_violation": True},
            loss_hint=400, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_INVOICE, frequency="日常", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
        Rule(
            key="tax_filing_review", area="税务管理",
            question="纳税申报表是否由制表人之外的岗位复核后提交？",
            description="纳税申报无独立复核，申报错误无法及时发现，面临补税、滞纳金与处罚",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_FILING, frequency="每月/每季", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
        Rule(
            key="tax_preference_qualification", area="税务管理",
            question="税收优惠资格是否按指标持续复核（研发费占比等）？",
            description="税收优惠资格无持续符合性检查，条件不达标仍继续享受将被追溯补税并处罚",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_PREF, frequency="季度", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
        Rule(
            key="related_party_transfer_pricing", area="税务管理",
            question="关联交易定价是否遵循独立交易原则并留存同期资料？",
            description="关联交易无定价政策与同期资料，面临转让定价调整、补税与利息",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=300, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_TP, frequency="年度", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
        Rule(
            key="tax_self_inspection", area="税务管理",
            question="是否定期开展主要税种自查，重大事项事前咨询专业意见？",
            description="无税务自查机制，税务风险长期累积，重大交易未事前评估税务影响",
            coso_element="监控",
            signals={"absence_of_control": True},
            loss_hint=150, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_TAX_RISK, frequency="年度", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
        Rule(
            key="tax_archive_management", area="税务管理",
            question="涉税资料是否按税种与年度归档、保存期限合规？",
            description="涉税资料归档不完整，税务稽查时举证不能，可能被核定征收",
            coso_element="信息与沟通",
            signals={"absence_of_control": True},
            loss_hint=100, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_ARCHIVE, frequency="年度", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
        Rule(
            key="cross_border_tax_obligation", area="税务管理",
            question="跨境业务是否梳理常设机构与代扣代缴义务？",
            description="跨境业务未梳理常设机构与代扣代缴义务，存在境外补税与双重征税风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=250, basis_hint="企业内部控制基本规范第38条",
            remediation=_P_CB_TAX, frequency="年度", responsible="财务部",
            standard_ref="企业内部控制基本规范第38条",
        ),
    ),
)
