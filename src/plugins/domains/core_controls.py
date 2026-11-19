"""
基座通用控制域（由 director 原有 12 条硬编码规则迁移而来）

迁移原则：行为与迁移前逐条等价（触发词、领域、signals、依据、loss_hint 全部保留），
只是把"代码里的 if"变成"数据里的 Rule"，从而让新增检查域不再需要改基座。

本域为通用控制：不依赖行业画像，任何被检查单位都适用。

W5-B 复合题拆分（2026-11）
------------------------
把题干含并列连词（并/且/、/或/以及/；）的 3 道复合题拆成 6 道原子子题：
- ``segregation_of_duties``（采购与付款、收款与记账）→ 采购付款分离 / 收款记账分离；
- ``vat_registration``（税务注册并申报）→ VAT 注册 / 按期申报；
- ``data_security_control``（出境评估并对用户数据最小权限）→ 数据出境评估 / 最小权限。
旧 Rule 全部保留（老 case 用旧 key 仍可求值，见 ``src.plugins.KEY_ALIASES``）；
题干括号内只是迹象举例的题（如管理层凌驾）不拆分，避免把举例误当多控制点。
"""

from ..spec import Plugin, Rule

# 复用整改文案（与迁移前 director.REMEDIATION_PLAYBOOK 逐字一致，保证回归无差异）
_P_SUPPLIER = (
    "建立供应商准入跨部门评审机制（采购+品控+财务），设定量化准入标准并年审",
    "采购负责人 / 合规", 30, "确保供应商资质真实、评审独立",
)
_P_FUND = (
    "实行不相容职务分离，付款与采购/记账分人；网银 U 盾分持；大额支付集体决策",
    "财务负责人", 15, "防止资金挪用与舞弊",
)
_P_TAX = (
    "注册目的国 VAT；建立销售与税金台账；留存平台代扣凭证备查",
    "财务负责人 / 税务", 45, "满足跨境税务申报与抵扣合规",
)
_P_SALES = (
    "退货退款实行二次复核；设定退款权限与阈值；异常退款预警",
    "客服负责人 / 财务", 20, "降低资金损失与舞弊",
)
_P_PLATFORM = (
    "接入平台履约时效监控；建立超时预警与赔付预案",
    "运营负责人", 25, "避免降权与平台罚款",
)
_P_IP = (
    "上架前知识产权筛查；建立禁售/资质前置清单",
    "合规 / 运营", 30, "防止侵权下架与资金冻结",
)
_P_INFOSEC = (
    "开展数据出境合规评估；最小权限与定期权限审计",
    "信息安全负责人", 40, "满足数据安全与个人信息保护要求",
)
_P_ITAC = (
    "建立季度用户权限复核(UAR)机制；离职48h内禁用账号；关键系统强制MFA；特权账号最小化",
    "IT负责人 / 信息安全", 25, "确保只有授权用户可访问系统与数据（ITGC-访问控制）",
)
_P_ITCHG = (
    "建立变更管理流程：RFC申请→CAB审批→测试→运维迁移→回退方案；开发人员无生产环境写权限",
    "IT负责人 / 运维主管", 30, "确保变更经过审批测试后上线（ITGC-变更管理）",
)
_P_FRAUD = (
    "建立匿名举报热线（电话+邮箱+在线表单）；制定反舞弊政策与行为准则；开展年度反舞弊培训",
    "合规 / 内审 / 审计委员会", 45, "满足《基本规范》第41条反舞弊机制要求",
)
# 外汇合规为缺陷级专属文案（2026-10-12 修复：同领域多缺陷共用模板导致文案重复）
_P_FX = (
    "建立跨境收付款外汇合规核对流程：收款与报关/物流单据逐笔核对一致；"
    "外汇收入按申报口径归集并按期申报；汇率折算与汇兑损益月度核算；大额外汇收付双人复核",
    "财务负责人", 15, "消除申报口径不一致与汇率敞口失控风险，满足外汇及税务合规要求",
)

IT18 = "应用指引第18号——信息系统"


def _r(**kw) -> Rule:
    """构造带题干的通用控制规则（补齐默认值）。"""
    kw.setdefault("coso_element", "控制活动")
    return Rule(**kw)


def _atomic(parent: Rule, key: str, question: str, description: str) -> Rule:
    """从复合题父规则派生原子子题（继承归类/依据/整改/信号；trigger 不继承）。"""
    return Rule(
        key=key,
        area=parent.area,
        question=question,
        description=description,
        coso_element=parent.coso_element,
        signals=dict(parent.signals),
        trigger=(),
        positive=parent.positive,
        loss_hint=parent.loss_hint,
        basis_hint=parent.basis_hint,
        remediation=parent.remediation,
        frequency=parent.frequency,
        responsible=parent.responsible,
        standard_ref=parent.standard_ref,
    )


# —— 旧 Rule（保留：老 case 的旧 key 仍可求值，rule_index/domain_of_key 仍可解析）——
_R_SEGREGATION = _r(
    key="segregation_of_duties", area="资金管理",
    question="采购与付款、收款与记账等不相容职务是否已分离？",
    description="关键不相容职务未分离（采购与付款、收款与记账同一人）",
    signals={"absence_of_control": True, "is_key_control": True},
    trigger=("否", "无", "没有", "未分离", "未"),
    loss_hint=200, basis_hint="应用指引第6号——资金活动",
    remediation=_P_FUND, frequency="每笔交易", responsible="财务部",
    standard_ref="应用指引第6号——资金活动",
)
_R_VAT = _r(
    key="vat_registration", area="税务合规",
    question="是否已按目的国要求完成 VAT 等税务注册并按期申报？",
    description="未注册目的国 VAT，跨境销售存在税务合规缺口与补税罚款风险",
    signals={"absence_of_control": True, "major_violation": True},
    trigger=("未", "无", "没", "没有"),
    loss_hint=300, basis_hint="跨境税务(VAT/关税)",
    remediation=_P_TAX, frequency="月度", responsible="财务部/税务",
    standard_ref="跨境税务（VAT/关税）相关法规",
)
_R_DATA_SECURITY = _r(
    key="data_security_control", area="信息安全",
    question="是否完成数据出境合规评估并对用户数据实施最小权限管控？",
    description="跨境用户数据无出境合规与权限管控",
    coso_element="信息与沟通",
    signals={"absence_of_control": True, "is_key_control": True},
    trigger=("否", "无", "没有"),
    loss_hint=100, basis_hint=IT18,
    remediation=_P_INFOSEC, frequency="持续", responsible="IT/信息安全",
    standard_ref=IT18,
)

# —— W5 新增原子子题（一题一个控制点；题干不含并列连词）——
_ATOMIC_RULES = (
    # segregation_of_duties → 采购付款分离 + 收款记账分离
    _atomic(_R_SEGREGATION, "segregation_of_duties_purchase_payment",
            "付款审批是否由独立于采购经办的人员执行？",
            "采购经办人可自行审批付款，采购与付款职务未分离"),
    _atomic(_R_SEGREGATION, "segregation_of_duties_collection_bookkeeping",
            "收入记账是否由独立于收款经办的人员执行？",
            "收款经办人同时负责记账，收款与记账职务未分离"),
    # vat_registration → 税务注册 + 按期申报
    _atomic(_R_VAT, "vat_registration_registration",
            "是否已按目的国要求完成 VAT 税务注册？",
            "未完成目的国 VAT 税务注册，存在补税与罚款风险"),
    _atomic(_R_VAT, "vat_registration_filing",
            "是否按期完成 VAT 纳税申报？",
            "VAT 未按期申报，存在滞纳金与税务处罚风险"),
    # data_security_control → 出境评估 + 最小权限
    _atomic(_R_DATA_SECURITY, "data_security_control_assessment",
            "是否完成数据出境合规评估？",
            "未完成数据出境合规评估，跨境传输用户数据存在合规风险"),
    _atomic(_R_DATA_SECURITY, "data_security_control_least_privilege",
            "用户数据是否实施最小权限管控？",
            "用户数据未实施最小权限管控，存在越权访问与泄露风险"),
)

PLUGIN = Plugin(
    id="core_controls",
    name="通用控制（采购准入/资金/税务/销售/平台/知产/ITGC/反舞弊）",
    version="1.2.0",
    description="与行业无关的通用内控检查项，由基座原有硬编码规则迁移而来；"
                "W5 起复合题拆为原子子题。",
    scope_keywords=(),
    rules=(
        _r(
            key="supplier_qualification", area="供应商管理",
            question="供应商准入是否经过独立于采购部门的评审（品控/财务参与）？",
            description="供应商准入缺乏独立评审，采购方既当运动员又当裁判员",
            coso_element="控制环境",
            signals={"absence_of_control": True, "is_key_control": True},
            trigger=("无", "未", "没有", "直接定", "采购经理", "否", "没"),
            loss_hint=120, basis_hint="应用指引第7号",
            remediation=_P_SUPPLIER, frequency="每次准入", responsible="采购部",
            standard_ref="应用指引第7号——采购业务",
        ),
        _R_SEGREGATION,
        _R_VAT,
        _r(
            key="refund_second_check", area="销售管理",
            question="退货退款是否经过独立于客服的二次复核？",
            description="退货退款无二次复核，存在资金损失与舞弊风险",
            signals={"control_designed_not_run": True},
            trigger=("否", "无", "没有"),
            loss_hint=80, basis_hint="应用指引第9号——销售业务",
            remediation=_P_SALES, frequency="每笔退款", responsible="客服部/财务部",
            standard_ref="应用指引第9号——销售业务",
        ),
        _r(
            key="cross_border_fx_compliance", area="资金管理",
            question="跨境收付款是否进行外汇合规核对与按期申报？",
            description="跨境收款未做外汇合规核对，存在汇率与申报风险",
            signals={"absence_of_control": True, "is_key_control": True},
            trigger=("未", "无", "没", "没有"),
            # 原依据写作"跨境税务(VAT/关税)"，但本项讲的是外汇收付而非税负，
            # 引用错口径会让"已核验"打折。改引资金活动指引（内控依据），
            # 涉及外汇申报的法律要求仍应在报告中标注需专业确认。
            loss_hint=150, basis_hint="应用指引第6号——资金活动",
            remediation=_P_FX, frequency="每笔交易", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        _r(
            key="platform_sla_monitor", area="平台合规",
            question="是否对平台履约时效 SLA 进行日常监控与超时预警？",
            description="未监控平台履约时效 SLA，面临降权/罚款",
            coso_element="监控",
            signals={"absence_of_control": True},
            trigger=("否", "无", "没有"),
            loss_hint=60, basis_hint="平台规则",
            remediation=_P_PLATFORM, frequency="每日", responsible="运营部",
            standard_ref="平台合规规则（Temu/TikTok 等）",
        ),
        _r(
            key="ip_screening", area="知识产权",
            question="上架前是否开展知识产权与禁限售品类筛查？",
            description="上架前无知识产权筛查，存在侵权下架/资金冻结风险",
            signals={"absence_of_control": True, "major_violation": True},
            trigger=("否", "无", "没有"),
            loss_hint=250, basis_hint="应用指引第16号——合同管理 / 平台知识产权规则",
            remediation=_P_IP, frequency="每次上架", responsible="合规/运营",
            standard_ref="应用指引第16号——合同管理",
        ),
        _R_DATA_SECURITY,
        _r(
            key="it_access_review", area="IT访问控制",
            question="是否至少每季度执行一次用户权限复核（UAR）？",
            description="未定期执行用户权限复核(UAR)，离职账号可能未及时禁用，存在未授权访问风险",
            signals={"absence_of_control": True, "is_key_control": True},
            trigger=("无", "未", "没", "没有", "否"),
            loss_hint=150, basis_hint=IT18,
            remediation=_P_ITAC, frequency="季度复核", responsible="IT/信息安全",
            standard_ref=IT18,
        ),
        _r(
            key="it_change_approval", area="IT变更管理",
            question="系统变更是否经独立审批与测试后才迁移至生产环境？",
            description="系统变更未经独立审批和测试即迁移至生产环境，存在数据损坏和业务中断风险",
            signals={"absence_of_control": True, "is_key_control": True},
            trigger=("无", "未", "没", "没有", "否"),
            loss_hint=200, basis_hint=IT18,
            remediation=_P_ITCHG, frequency="每次变更", responsible="IT/运维",
            standard_ref=IT18,
        ),
        _r(
            key="fraud_whistleblower", area="反舞弊",
            question="是否已建立匿名举报渠道（电话/邮箱/在线表单）？",
            description="未建立匿名举报热线，舞弊线索无法有效收集，违反《基本规范》第四十一条",
            coso_element="控制环境",
            signals={"absence_of_control": True},
            trigger=("无", "未", "没", "没有", "否"),
            loss_hint=80, basis_hint="企业内部控制基本规范第41条",
            remediation=_P_FRAUD, frequency="持续+年度评估", responsible="合规/内审/审计委员会",
            standard_ref="企业内部控制基本规范第41条",
        ),
        _r(
            key="management_override_risk", area="反舞弊",
            question="是否存在管理层凌驾于内控之上的迹象（绕过审批、干预记账等）？",
            description="存在管理层凌驾于内部控制之上的迹象，可能导致财务报告舞弊"
                        "（SOX 404/PCAOB AS 2201定性触发）",
            coso_element="控制环境",
            signals={"management_override": True, "major_violation": True},
            trigger=("是", "存在", "有", "发生过"), positive=True,
            loss_hint=500, basis_hint="PCAOB AS 2201 / 企业内部控制基本规范第41条",
            remediation=_P_FRAUD, frequency="持续+年度评估", responsible="合规/内审/审计委员会",
            standard_ref="企业内部控制基本规范第41条",
        ),
        *_ATOMIC_RULES,
    ),
)
