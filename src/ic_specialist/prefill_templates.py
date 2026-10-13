"""
行业智能预填模板

选行业后自动预填：问卷12项默认值 + 输入材料13项示例 + 基础信息 + 适用标准 + 常见弱点。
用户只需微调，减少80%手动填写量。

设计原则：
- 问卷默认值 = 该行业「典型中小企业」的真实状态（通常存在控制缺口）
- 输入材料 = 该行业的典型示例文本，用户替换为自身数据
- 基础信息 = 行业典型值，用户修改为自身信息
"""

from typing import Dict, Any


def normalize_answers(raw: Dict[str, Any]) -> Dict[str, Any]:
    """把行业模板里的自由文本回答归一化为表单可选项「是 / 否」。

    模板原文是口语化的（"未注册"、"采购经理直接定，无准入评审"），
    而表单选项是"是/否"。这里用规则本身的触发语义反推该选哪一项：
    命中规则 = 该回答表明存在缺陷 → 反向规则选"否"、正向规则选"是"。
    归一化失败（无法判定）时返回空，交由用户自行选择 —— 不猜。
    """
    try:
        from src.plugins import rule_index
        from src.plugins.spec import rule_matches
    except Exception:
        return {}
    idx = rule_index()
    out: Dict[str, Any] = {}
    for key, val in (raw or {}).items():
        rule = idx.get(key)
        text = str(val or "").strip()
        if not rule or not text:
            continue
        hit = rule_matches(rule, text)
        out[key] = ("是" if rule.positive else "否") if hit else ("否" if rule.positive else "是")
    return out


# ======================================================================
# 预填模板：每个行业一套
# ======================================================================

PREFILL_TEMPLATES: Dict[str, Dict[str, Any]] = {

    # ── 跨境电商 ──
    "跨境-Temu半托管合规": {
        "industry_name": "跨境",
        "main_business": "通过 Temu 半托管模式向欧美市场销售家居/日用消费品",
        "employee_count": "20-50人",
        "annual_revenue": "约2000-5000万元",
        "org_structure": "采购部、运营部、财务部、仓储发货组，总经理直管",
        "platforms": ["Temu"],
        "markets": ["美国", "欧洲"],
        "questionnaire": {
            "supplier_qualification": "采购经理直接定，无准入评审",
            "segregation_of_duties": "否",
            "vat_registration": "未注册",
            "refund_second_check": "否",
            "cross_border_fx_compliance": "没有",
            "platform_sla_monitor": "否",
            "ip_screening": "否",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设采购部(3人负责选品和供应商对接)、运营部(5人负责平台运营和Listing)、财务部(2人)、仓储发货组(8人)。采购经理同时负责供应商选择和采购审批。",
            "job_description": "采购专员负责选品、询价、下单；采购经理审批所有采购订单；运营专员负责上架、改价、处理客诉；财务兼出纳负责收款、付款、记账。",
            "policy_manual": "公司目前有简单的《采购报销规定》和《仓库管理须知》，无正式内控手册或制度汇编。",
            "business_process": "采购流程：运营提需求→采购找货→采购经理拍板→下单→到货验收入库→上架销售。发货流程：平台订单→仓库拣货→称重打印面单→交给物流商→平台自动结算。退换货：客诉→运营审核→退款/补发。",
            "major_decision_rules": "重大采购(>10万)由总经理决定，无书面议事规则。日常运营决策由各部门负责人自行决定。",
            "contract_registry": "现有供应商约20家，多为1688/义乌商贸城商户，无正式合同，靠微信沟通下单。活跃供应商10家左右。",
            "asset_inventory": "仓库面积约500平米，存货品种约200个SKU。最近一次盘点为3个月前，账实差异约8%，主要为退货入库不及时。",
            "budget_execution": "2026年上半年营收约2000万(预算2500万)，采购成本约1200万，物流费用约350万，平台佣金约200万，净利润率约8%。",
            "bank_reconciliation": "公司有2个银行账户(对公+支付宝)。出纳每月编制余额调节表，但未做跨境收款的逐笔核对。",
            "prior_ic_report": "公司未做过正式内控评价，无历史报告。",
            "audit_reports": "未聘请外部审计，无审计报告。税务方面每年做汇算清缴。",
            "board_minutes": "公司为有限责任公司，未设董事会。重大事项由股东会/总经理决定，无正式纪要。",
            "prior_defect_log": "无上期内控缺陷台账。曾出现过供应商跑路导致损失约5万元、VAT漏报被平台代扣的情况。",
        },
        "common_weaknesses": [
            "供应商准入无独立评审，依赖采购经理个人判断",
            "目的国VAT未注册或注册不全，存在税务补缴风险",
            "上架前无知识产权筛查，侵权下架风险高",
            "平台罚款无系统化申诉流程，被动接受罚单",
            "跨境收款未做外汇合规逐笔核对",
        ],
    },

    "跨境-TikTok Shop合规": {
        "industry_name": "跨境",
        "main_business": "通过 TikTok Shop 向东南亚/英国市场销售美妆/服饰/3C配件",
        "employee_count": "15-30人",
        "annual_revenue": "约1000-3000万元",
        "org_structure": "直播运营组、选品采购组、财务部、仓储发货组",
        "platforms": ["TikTok Shop"],
        "markets": ["英国", "东南亚"],
        "questionnaire": {
            "supplier_qualification": "采购经理直接定，无准入评审",
            "segregation_of_duties": "否",
            "vat_registration": "未注册",
            "refund_second_check": "否",
            "cross_border_fx_compliance": "没有",
            "platform_sla_monitor": "否",
            "ip_screening": "否",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设直播运营组(8人含主播3名)、选品采购组(3人)、财务部(2人)、仓储发货组(5人)。",
            "job_description": "选品专员负责在1688选品并询价，采购经理审批下单；主播负责直播带货，运营负责上架和投流；财务兼出纳。",
            "policy_manual": "无正式内控制度。有简单的《直播行为规范》和《仓库发货流程》。",
            "business_process": "选品→采购→入库→上架TikTok Shop→直播带货→订单生成→仓库拣货发货→平台结算。退货由运营审核后退款。",
            "major_decision_rules": "无书面议事规则。大额采购(>5万)总经理决定，直播投流预算运营自行把控。",
            "contract_registry": "供应商约15家，主要为1688商户和义乌商贸城。无正式采购合同，靠微信和电话下单。",
            "asset_inventory": "仓库面积约200平米，SKU约120个。每季度盘点一次，差异率约10%。",
            "budget_execution": "2026年上半年营收约800万，采购成本约480万，物流约120万，投流费用约150万，净利润率约5%。",
            "bank_reconciliation": "对公账户+PayPal+支付宝三个渠道。出纳每月汇总，但未做逐笔核对。",
            "prior_ic_report": "无内控评价报告。",
            "audit_reports": "无外部审计。仅税务汇算清缴。",
            "board_minutes": "有限责任公司未设董事会，无正式纪要。",
            "prior_defect_log": "无缺陷台账。曾出现直播退货率异常(25%)和供应商质量不稳定问题。",
        },
        "common_weaknesses": [
            "直播退货率高但无系统性分析和改进机制",
            "投流费用无预算管控和效果评估流程",
            "多渠道收款(对公/PayPal/支付宝)未统一对账",
            "供应商质量管控薄弱，退货率高",
        ],
    },

    "跨境选品合规": {
        "industry_name": "跨境",
        "main_business": "为跨境卖家提供选品分析和供应商推荐服务",
        "employee_count": "10-20人",
        "annual_revenue": "约500-1500万元",
        "org_structure": "数据分析组、选品组、商务对接组、财务行政",
        "platforms": ["Amazon"],
        "markets": ["美国", "欧洲"],
        "questionnaire": {
            "supplier_qualification": "有独立评审",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "",
            "cross_border_fx_compliance": "",
            "platform_sla_monitor": "",
            "ip_screening": "是",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设数据分析组(3人)、选品组(5人)、商务对接组(3人)、财务行政(2人)。",
            "job_description": "数据分析师负责抓取和分析平台数据；选品师负责评估产品潜力和推荐供应商；商务对接负责客户维护。",
            "policy_manual": "有简单的《数据保密协议》和《选品工作流程》，无完整内控手册。",
            "business_process": "客户提需求→数据分析→选品评估→供应商推荐→客户确认→跟进服务。数据来源为平台API和第三方工具。",
            "major_decision_rules": "重大客户合同(>20万)由总经理审批，其他由商务负责人决定。",
            "contract_registry": "服务客户约30家，年度合同10份。供应商推荐库约100家。",
            "asset_inventory": "主要为办公设备和数据资产。IT资产约20台设备。",
            "budget_execution": "2026年上半年营收约400万，人力成本约250万，工具费用约50万。",
            "bank_reconciliation": "对公账户每月对账，由出纳编制调节表。",
            "prior_ic_report": "无。",
            "audit_reports": "无外部审计。",
            "board_minutes": "无正式纪要。",
            "prior_defect_log": "无。曾出现数据泄露事件(员工离职带走客户数据)。",
        },
        "common_weaknesses": [
            "客户数据保护薄弱，离职员工数据泄露风险",
            "选品推荐无利益冲突回避机制",
            "数据分析工具费用无预算管控",
        ],
    },

    # ── 物流 ──
    "物流管理": {
        "industry_name": "物流",
        "main_business": "提供跨境物流/国内仓储配送服务，主营欧美专线和小包业务",
        "employee_count": "50-100人",
        "annual_revenue": "约5000万-1亿元",
        "org_structure": "运营部(调度/仓管)、关务部、财务部、客服部、IT部",
        "platforms": [],
        "markets": ["美国", "欧洲"],
        "questionnaire": {
            "supplier_qualification": "采购经理直接定，无准入评审",
            "segregation_of_duties": "否",
            "vat_registration": "",
            "refund_second_check": "否",
            "cross_border_fx_compliance": "没有",
            "platform_sla_monitor": "否",
            "ip_screening": "",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设运营部(含调度组8人、仓管组15人)、关务部(3人)、财务部(4人)、客服部(5人)、IT部(3人)。",
            "job_description": "调度员负责分配运单和协调承运商；仓管员负责收发货和库存管理；关务员负责报关和清关；财务负责对账和结算。",
            "policy_manual": "有《仓储管理规范》和《关务操作手册》，但无系统性内控手册。IT管理无书面制度。",
            "business_process": "客户下单→系统生成运单→调度分配承运商→仓库拣货打包→报关出口→国际运输→目的国清关→末端派送。对账：承运商账单→系统运单匹配→差异确认→付款。",
            "major_decision_rules": "承运商选择由运营经理决定，无跨部门评审。大额采购(>10万)总经理审批。",
            "contract_registry": "合作承运商约15家，海外仓3个。年度合同8份，框架协议5份。",
            "asset_inventory": "仓库面积2000平米，叉车3台，月处理包裹约5万件。盘点每季度一次，差异率约3%。",
            "budget_execution": "2026年上半年营收约3000万，运输成本约1800万，仓储成本约400万，人力约500万。",
            "bank_reconciliation": "对公账户+跨境收款账户(美元+欧元)。出纳每月编制调节表，但跨境收款逐笔核对不完整。",
            "prior_ic_report": "无正式内控评价。",
            "audit_reports": "无外部审计。税务汇算清缴正常。",
            "board_minutes": "有限责任公司，无董事会，总经理决策无正式纪要。",
            "prior_defect_log": "曾出现承运商跑路损失约20万、关务申报错误导致海关查验延误3天。",
        },
        "common_weaknesses": [
            "承运商准入无独立评审，依赖运营经理个人关系",
            "在途货损追溯机制缺失，赔付责任不清",
            "关务申报复核不严格，HS编码错误风险",
            "承运商对账差异率高，利润隐性流失",
            "逆向物流(退货)管理不规范，二次销售判定无标准",
        ],
    },

    # ── 制造业 ──
    "制造业-通用": {
        "industry_name": "制造业",
        "main_business": "生产制造五金/塑料/电子配件等工业产品，以OEM/ODM为主",
        "employee_count": "100-300人",
        "annual_revenue": "约5000万-2亿元",
        "org_structure": "生产部、质量部、采购部、财务部、销售部、仓库",
        "platforms": [],
        "markets": [],
        "questionnaire": {
            "supplier_qualification": "有独立评审",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "",
            "cross_border_fx_compliance": "",
            "platform_sla_monitor": "",
            "ip_screening": "",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设生产部(80人含车间主任4名)、质量部(10人含IQC/IPQC/OQC)、采购部(5人)、财务部(4人)、销售部(8人)、仓库(6人)。",
            "job_description": "车间主任负责排产和人员调度；质量工程师负责来料/过程/出货检验；采购员负责原料采购；成本会计负责核算生产成本。",
            "policy_manual": "有《生产管理办法》《质量管理制度》《采购管理办法》，但IT和信息安全无书面制度。",
            "business_process": "接单→排产→BOM分解→采购原料→来料检验(IQC)→生产→过程检验(IPQC)→入库→出货检验(OQC)→发货。成本核算：按工单归集料工费。",
            "major_decision_rules": "大额采购(>50万)总经理审批，生产计划变更由生产经理决定。无书面三重一大议事规则。",
            "contract_registry": "原料供应商约30家，年度合同15份。客户约20家，多为长期合作。",
            "asset_inventory": "厂房面积约5000平米，设备约50台(含注塑机/CNC/组装线)。每半年盘点，差异率约2%。",
            "budget_execution": "2026年上半年营收约4000万，原料成本约2000万，人工约800万，制造费用约600万，毛利率约25%。",
            "bank_reconciliation": "对公账户2个，出纳每月编制调节表，财务主管复核。",
            "prior_ic_report": "2025年度内控自评发现3项一般缺陷(成本核算/仓库管理/IT权限)，已整改2项。",
            "audit_reports": "2025年外部审计无保留意见，管理建议书提出4项改进建议(成本核算精细化/IT权限/固定资产/存货管理)。",
            "board_minutes": "每季度召开管理层会议，有会议纪要但未涵盖内控专项议题。",
            "prior_defect_log": "上期4项缺陷，已闭环3项，1项(IT权限复核)计划2026年Q3完成。",
        },
        "common_weaknesses": [
            "BOM变更无正式审批流程，生产现场随意修改",
            "成本核算颗粒度粗，无法按工单精准核算",
            "设备维护无预防性保养计划，故障停机频发",
            "安全生产责任书未落实到岗位",
            "IT系统权限管理粗放，无定期复核机制",
        ],
    },

    "制造业-精密制造": {
        "industry_name": "制造业",
        "main_business": "精密机械零部件加工，服务航空航天/医疗器械/半导体设备客户",
        "employee_count": "200-500人",
        "annual_revenue": "约1-5亿元",
        "org_structure": "生产部、技术工程部、质量部、采购部、财务部、销售部、IT部",
        "platforms": [],
        "markets": [],
        "questionnaire": {
            "supplier_qualification": "有独立评审",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "",
            "cross_border_fx_compliance": "",
            "platform_sla_monitor": "",
            "ip_screening": "是",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设生产部(150人含精密加工车间)、技术工程部(20人)、质量部(25人含计量室)、采购部(6人)、财务部(6人)、销售部(10人)、IT部(4人)。",
            "job_description": "技术工程师负责工艺路线和工装设计；质量工程师负责SPC和首件检验；计量员负责量具校准；成本会计负责工单成本核算。",
            "policy_manual": "有完整的《质量手册》(ISO 9001/AS9100)、《生产管理办法》、《采购管理制度》，IT管理有简单规范。",
            "business_process": "客户图纸评审→工艺规划→BOM建立→采购→IQC→生产(含首件/过程/末件检验)→热处理/表面处理(外协)→入库→OQC→发货。追溯：按批次/序列号管理。",
            "major_decision_rules": "重大投资(>100万)和重要客户合同经管理层会议讨论。技术变更(ECN)有审批流程但执行不严格。",
            "contract_registry": "原料供应商约50家(含特种材料)，外协供应商约15家。客户约30家，多为航空航天/医疗行业。",
            "asset_inventory": "厂房面积约10000平米，CNC/加工中心约60台，三坐标测量仪3台。每季度盘点，差异率约1%。",
            "budget_execution": "2026年上半年营收约8000万，原料成本约3500万，人工约2000万，设备折旧约800万，毛利率约30%。",
            "bank_reconciliation": "对公账户3个，财务部每月编制调节表并交叉复核。",
            "prior_ic_report": "2025年度内控评价发现2项重要缺陷(ECN变更管理/外协质量管控)，3项一般缺陷。",
            "audit_reports": "2025年外部审计无保留意见。ISO 9001/AS9100监督审核通过，开出3个轻微不符合项。",
            "board_minutes": "每季度管理层会议有纪要，涵盖经营和内控议题。",
            "prior_defect_log": "上期5项缺陷，已闭环4项，1项重要缺陷(ECN变更管理)在整改中。",
        },
        "common_weaknesses": [
            "ECN工程变更审批流程执行不严格，现场擅自修改工艺",
            "外协供应商质量管控薄弱，热处理/表面处理缺陷追溯困难",
            "量具校准台账不完整，过期使用风险",
            "特种材料采购无替代供应商，断供风险高",
            "产品追溯(批次/序列号)系统化管理不足",
        ],
    },

    # ── 零售 ──
    "零售管理": {
        "industry_name": "零售",
        "main_business": "连锁零售门店经营，主营快消品/日用百货",
        "employee_count": "50-200人",
        "annual_revenue": "约2000万-8000万元",
        "org_structure": "门店运营部、采购部、财务部、市场部、IT部",
        "platforms": [],
        "markets": [],
        "questionnaire": {
            "supplier_qualification": "有独立评审",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "否",
            "cross_border_fx_compliance": "",
            "platform_sla_monitor": "",
            "ip_screening": "",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设门店运营部(含10家门店店长和店员共80人)、采购部(5人)、财务部(4人)、市场部(3人)、IT部(2人)。",
            "job_description": "店长负责门店日常运营和人员管理；收银员负责收银和日结对账；采购员负责选品和供应商管理；财务负责核算和对账。",
            "policy_manual": "有《门店运营手册》和《收银管理制度》，但会员数据保护和IT管理无书面制度。",
            "business_process": "采购→入库→门店调拨→上架销售→收银→日结对账→缴款。退换货：门店审核→退货入库→退款。促销：市场部策划→总经理审批→门店执行。",
            "major_decision_rules": "新店开设和大额促销(>20万)由总经理决定。日常运营由运营总监决定。",
            "contract_registry": "供应商约40家，年度合同20份。10家门店均为租赁，租赁合同10份。",
            "asset_inventory": "10家门店面积约2000平米总计，POS系统10套，仓库存货约1500个SKU。每月盘点，差异率约5%(主要损耗和丢失)。",
            "budget_execution": "2026年上半年营收约3000万，采购成本约1800万，门店租金约400万，人力约500万，净利润率约6%。",
            "bank_reconciliation": "对公账户+各门店微信/支付宝收款账户。出纳每月汇总，但门店收款逐笔核对不完整。",
            "prior_ic_report": "无正式内控评价。",
            "audit_reports": "无外部审计。仅税务汇算清缴。",
            "board_minutes": "有限责任公司，无董事会。月度管理层会议有纪要。",
            "prior_defect_log": "曾出现收银舞弊(店员私自退款)损失约3万、促销期间库存差异异常。",
        },
        "common_weaknesses": [
            "收银管控薄弱，退款无二次复核，存在舞弊风险",
            "门店库存损耗率高，无系统性分析和改进",
            "多渠道收款(对公/微信/支付宝)未统一对账",
            "促销活动合规性审查不足(价格欺诈/虚假宣传风险)",
            "会员数据保护薄弱，违反《个人信息保护法》风险",
        ],
    },

    "连锁门店管理": {
        "industry_name": "零售",
        "main_business": "连锁餐饮/茶饮门店运营，含加盟和直营两种模式",
        "employee_count": "100-500人",
        "annual_revenue": "约3000万-1.5亿元",
        "org_structure": "营运部、加盟管理部、供应链部、财务部、品牌市场部",
        "platforms": [],
        "markets": [],
        "questionnaire": {
            "supplier_qualification": "有独立评审",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "否",
            "cross_border_fx_compliance": "",
            "platform_sla_monitor": "",
            "ip_screening": "是",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "无",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设营运部(含30家门店区域经理3名)、加盟管理部(5人)、供应链部(8人含中央厨房对接)、财务部(5人)、品牌市场部(4人)。",
            "job_description": "区域经理负责辖区门店巡查和业绩管理；加盟经理负责加盟商审核和合同管理；供应链负责原料采购和配送；财务负责门店对账和加盟费收取。",
            "policy_manual": "有《门店运营SOP》和《加盟管理办法》，食品安全有HACCP文件，但IT和数据安全无制度。",
            "business_process": "原料采购→中央厨房加工→冷链配送→门店制作销售→收银→日结对账。加盟：资质审核→签约→培训→开业→日常巡查→续约/解约。",
            "major_decision_rules": "新店开设和加盟审批由总经理决定。原料供应商更换由供应链经理决定。无书面三重一大议事规则。",
            "contract_registry": "原料供应商约25家，加盟商约20家。年度采购合同15份，加盟合同20份。",
            "asset_inventory": "30家门店设备(含制冰机/冷柜/POS等)，中央厨房设备。每季度盘点，差异率约3%。",
            "budget_execution": "2026年上半年营收约5000万，原料成本约2500万，门店租金约800万，人力约1200万，净利润率约10%。",
            "bank_reconciliation": "对公账户+各门店收款账户。财务每月汇总，加盟费按月对账。",
            "prior_ic_report": "无正式内控评价。食品安全方面有第三方检查报告。",
            "audit_reports": "无外部审计。食品安全每年第三方检测2次。",
            "board_minutes": "月度管理层会议有纪要，涵盖业绩和运营议题。",
            "prior_defect_log": "曾出现加盟商私自采购原料(违反合同)、门店食品安全检查不达标2次。",
        },
        "common_weaknesses": [
            "加盟商私自采购原料，品质管控断链",
            "食品安全检查执行不严格，第三方检测频次不足",
            "门店收款对账不完整，多渠道资金未统一管控",
            "中央厨房成本分摊不准确",
            "加盟合同管理和续约/解约流程不规范",
        ],
    },

    # ── 金融 ──
    "金融-信贷管理": {
        "industry_name": "金融",
        "main_business": "小额贷款/消费金融服务，主营个人信用贷和小微企业贷",
        "employee_count": "50-200人",
        "annual_revenue": "约5000万-2亿元",
        "org_structure": "信贷业务部、风控部、贷后管理部、财务部、合规部、IT部",
        "platforms": [],
        "markets": [],
        "questionnaire": {
            "supplier_qualification": "",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "",
            "cross_border_fx_compliance": "",
            "platform_sla_monitor": "",
            "ip_screening": "",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "否",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设信贷业务部(20人含客户经理)、风控部(8人含信审和模型)、贷后管理部(10人)、财务部(5人)、合规部(3人)、IT部(6人)。",
            "job_description": "客户经理负责获客和初筛；信审员负责信用评估和审批；贷后管理员负责催收和风险预警；合规员负责监管报送和反洗钱核查。",
            "policy_manual": "有《信贷业务管理办法》《风险管理制度》《反洗钱管理办法》，但IT管理和数据安全制度不完善。",
            "business_process": "客户申请→客户经理初筛→风控信审→审批(分级授权)→放款→贷后监控→还款/催收。反洗钱：客户KYC→可疑交易监测→报送。",
            "major_decision_rules": "大额贷款(>100万)由风控委员会审批。IT系统变更由IT经理决定，无独立审批。",
            "contract_registry": "资金方约5家(银行/信托)，合作渠道约10家。客户约2000人，在贷余额约3亿。",
            "asset_inventory": "主要为IT设备和办公资产。信贷资产按五级分类管理。",
            "budget_execution": "2026年上半年利息收入约4000万，资金成本约1500万，人力约800万，IT约500万，拨备约600万。",
            "bank_reconciliation": "对公账户+备付金账户。财务每日对账(信贷资金进出频繁)，月度调节表由财务主管复核。",
            "prior_ic_report": "2025年度内控评价发现2项重要缺陷(IT权限/贷后监控)，3项一般缺陷。监管检查提出3项整改要求。",
            "audit_reports": "2025年外部审计无保留意见。银保监检查提出3项整改要求(已整改2项)。",
            "board_minutes": "月度风控委员会会议有纪要，季度董事会会议有正式纪要。",
            "prior_defect_log": "上期5项缺陷，已闭环4项，1项重要缺陷(IT权限管理)在整改中。监管整改2/3完成。",
        },
        "common_weaknesses": [
            "IT系统权限管理粗放，无定期UAR复核机制",
            "贷后监控预警阈值设置不合理，逾期发现滞后",
            "反洗钱可疑交易监测规则覆盖不全",
            "信贷审批分级授权执行不严格",
            "客户数据保护薄弱，违反《个人信息保护法》风险",
        ],
    },

    "金融-反洗钱合规": {
        "industry_name": "金融",
        "main_business": "支付机构/跨境支付服务，主营跨境收款和资金清结算",
        "employee_count": "100-300人",
        "annual_revenue": "约1-5亿元",
        "org_structure": "业务部、合规部(含反洗钱中心)、风控部、财务部、IT部、运营部",
        "platforms": [],
        "markets": [],
        "questionnaire": {
            "supplier_qualification": "",
            "segregation_of_duties": "是",
            "vat_registration": "",
            "refund_second_check": "",
            "cross_border_fx_compliance": "有",
            "platform_sla_monitor": "",
            "ip_screening": "",
            "data_security_control": "否",
            "it_access_review": "无",
            "it_change_approval": "无",
            "fraud_whistleblower": "否",
            "management_override_risk": "否",
        },
        "input_materials": {
            "org_chart": "公司设总经理1名，下设业务部(30人)、合规部(15人含反洗钱中心8人)、风控部(10人)、财务部(6人)、IT部(15人)、运营部(20人)。",
            "job_description": "反洗钱分析师负责可疑交易监测和报送；合规官负责监管对接和制度维护；风控工程师负责交易风控规则和模型；IT负责系统开发和运维。",
            "policy_manual": "有完整的《反洗钱管理办法》《客户身份识别办法》《大额和可疑交易报告办法》，IT管理有简单规范但不够完善。",
            "business_process": "客户注册→KYC认证→交易→实时风控筛查→清结算→反洗钱监测→可疑交易报送。制裁筛查：客户/交易对手→OFAC/UN/EU制裁名单匹配。",
            "major_decision_rules": "大额交易(>50万)和可疑交易由合规部审批。IT系统变更由IT经理决定，无CAB审批。",
            "contract_registry": "银行合作方约5家，渠道合作约10家。注册用户约10万，月交易笔数约50万笔。",
            "asset_inventory": "主要为IT设备和办公资产。服务器托管在云平台。",
            "budget_execution": "2026年上半年手续费收入约6000万，资金成本约2000万，人力约1500万，IT约1000万，合规约300万。",
            "bank_reconciliation": "对公账户+备付金账户+跨境清算账户。财务每日对账(资金进出频繁)，逐笔核对。",
            "prior_ic_report": "2025年度内控评价发现2项重要缺陷(IT变更管理/制裁名单更新及时性)，3项一般缺陷。央行反洗钱检查提出2项整改。",
            "audit_reports": "2025年外部审计无保留意见。央行反洗钱专项检查2项整改要求。",
            "board_minutes": "月度合规委员会会议有纪要，季度董事会有正式纪要。",
            "prior_defect_log": "上期5项缺陷，已闭环3项，2项重要缺陷(IT变更/制裁名单)在整改中。",
        },
        "common_weaknesses": [
            "制裁名单更新不及时，存在漏筛风险",
            "可疑交易监测规则覆盖不全，新型洗钱手法检测能力不足",
            "IT变更管理无独立审批，系统变更风险高",
            "客户KYC信息完整性不足，受益所有人识别不充分",
            "反洗钱培训覆盖面不够，业务一线AML意识薄弱",
        ],
    },

    # ── 通用 ──
    "通用": {
        "industry_name": None,
        "main_business": "",
        "employee_count": "",
        "annual_revenue": "",
        "org_structure": "",
        "platforms": [],
        "markets": [],
        "questionnaire": {key: "" for key in [
            "supplier_qualification", "segregation_of_duties", "vat_registration",
            "refund_second_check", "cross_border_fx_compliance", "platform_sla_monitor",
            "ip_screening", "data_security_control", "it_access_review",
            "it_change_approval", "fraud_whistleblower", "management_override_risk",
        ]},
        "input_materials": {},
        "common_weaknesses": [],
    },
}


def get_prefill_template(business_type: str) -> Dict[str, Any]:
    """获取行业预填模板。

    Args:
        business_type: 业务类型（与下拉选项一致）

    Returns:
        预填模板 dict，包含 questionnaire/input_materials/main_business 等，
        以及由问卷键反推的 `check_domains`（本次专项检查的域）。
        未匹配的行业返回通用空模板。
    """
    tpl = _match_template(business_type)
    # 声明检查域：模板只预填了这些域的题目，本次就按这些域的专项检查来下结论。
    # 否则用全部 69 项做分母，预填 12 题永远算"覆盖率过低、无法评定"。
    try:
        from src.plugins import infer_domains
        tpl = dict(tpl)
        tpl["check_domains"] = infer_domains((tpl.get("questionnaire") or {}).keys())
    except Exception:
        pass
    return tpl


def _match_template(business_type: str) -> Dict[str, Any]:
    """按业务类型匹配模板（不含域推断，便于单独测试）。"""
    # 精确匹配
    if business_type in PREFILL_TEMPLATES:
        return PREFILL_TEMPLATES[business_type]

    # 模糊匹配：按关键词归类
    bt_lower = business_type.lower() if business_type else ""
    if any(kw in business_type for kw in ["跨境", "Temu", "Amazon", "TikTok"]):
        return PREFILL_TEMPLATES["跨境-Temu半托管合规"]
    if "物流" in business_type:
        return PREFILL_TEMPLATES["物流管理"]
    if any(kw in business_type for kw in ["精密", "航天", "医疗器"]):
        return PREFILL_TEMPLATES["制造业-精密制造"]
    if "制造" in business_type:
        return PREFILL_TEMPLATES["制造业-通用"]
    if any(kw in business_type for kw in ["餐饮", "茶饮", "加盟"]):
        return PREFILL_TEMPLATES["连锁门店管理"]
    if "零售" in business_type or "门店" in business_type:
        return PREFILL_TEMPLATES["零售管理"]
    if "反洗钱" in business_type or "支付" in business_type:
        return PREFILL_TEMPLATES["金融-反洗钱合规"]
    if "金融" in business_type or "信贷" in business_type or "贷" in business_type:
        return PREFILL_TEMPLATES["金融-信贷管理"]

    return PREFILL_TEMPLATES["通用"]


def list_available_industries() -> list:
    """列出所有有预填模板的行业类型。"""
    return list(PREFILL_TEMPLATES.keys())
