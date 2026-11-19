"""
内控专项检查引擎（确定性，可离线运行）

实现"专项检查"标准流程 S0–S8，全部基于知识库与问卷/文档证据推导，
不依赖大模型，便于验证方法论与输出质量。可 Later 作为节点接入 LangGraph 图。

流程：
  S0 立项与范围 → S1 了解与资料 → S2 风险识别 → S3 控制测试
  → S4 缺陷认定（缺陷分级引擎）→ S5 整改建议 → S6 整改验证
  → S7 专项检查报告 →（若从零）S8 新建内控制度
"""

from datetime import datetime, timedelta
from typing import Dict, List, Any, Tuple

from src.knowledge.defect_grading import (
    grade_defect, summarize_defects, LOSS_FROM_INPUT, LOSS_UNQUANTIFIED,
)
from src.knowledge import get_industry_layer, get_knowledge_for_business_type
from src.policy_radar import match_policy_alerts
from src import plugins as _plugins
from src.evidence import recon as _recon


# ----------------------------------------------------------------------------
# 控制测试规则：将问卷/文档证据翻译为"控制发现"（findings）
#
# W4 起，规则不再写在本文件里，而是由 src/plugins/domains/*.py 以纯数据声明，
# 由 src.plugins 注册表统一求值。**新增检查域 = 新增一个插件文件，不改本文件。**
#
# 分级口径（2026-10-14 修正，插件同样受约束）：
#   规则里写的金额只是「行业参考量级」(loss_hint)，**不参与缺陷分级**。
#   缺陷等级只有在被检查单位提供了量化依据（case["loss_estimates"]）时才走
#   金额阈值；否则一律按 signals 定性认定，并显式披露"未取得量化损失依据"。
#   原因：此前规则常量直接进报告，出现"估计损失约 300 万元"这类无来源数字，
#        而等级又由该数字决定 —— 等于凭空定级。
# ----------------------------------------------------------------------------

# 本引擎能够识别的问卷项（基座通用规则 + 全部启用插件），用于披露"未识别项"。
# 注意：这是导入期快照，运行期新增插件需重启进程后生效。
QUESTIONNAIRE_KEYS = tuple(_plugins.known_question_keys())


# 对账资产类别 → 可引用的检查域（用于把对账差异自动挂到相关缺陷上）
_RECON_DOMAIN_MAP = {
    "cash": ("fund_management", "financial_reporting"),
    "bank": ("fund_management", "financial_reporting"),
    "inventory": ("assets",),
    "ar": ("sales_revenue", "financial_reporting"),
    "ap": ("contract", "financial_reporting"),
    "fixed_asset": ("assets",),
}


def reconciliation_results(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """执行 case 中声明的对账任务（确定性，结果缓存在 case 上避免重复解析）。"""
    if not isinstance(case, dict):
        return []
    cached = case.get("_recon_results")
    if cached is None:
        cached = _recon.run_all(case.get("reconciliations"))
        case["_recon_results"] = cached
    return cached or []


def link_recon_evidence(defects: List[Dict[str, Any]],
                        results: List[Dict[str, Any]]) -> int:
    """把对账差异作为证据挂到相关域的缺陷上。返回实际挂载条数。

    边界：只给**已认定**的缺陷补证据，绝不因为对账有差异就新增缺陷——
    差异是"两套账不一致"的事实，不是"内控缺陷"的结论，两者不能划等号。
    自动关联属于便利性推断，必须在结果中披露"须人工确认"。
    """
    if not defects or not results:
        return 0
    linked = 0
    for r in results:
        if not isinstance(r, dict) or not r.get("breaks"):
            continue
        domains = _RECON_DOMAIN_MAP.get(str(r.get("asset_class") or "").lower())
        if not domains:
            continue
        ids = _recon.recon_evidence_ids([r])
        for d in defects:
            # 缺陷所属域：由插件注册表反查（key → domain），基座不认业务域名
            dom = _plugins.domain_of_key(d.get("key"))
            if dom in domains:
                merged = list(dict.fromkeys(list(d.get("evidence_ids") or []) + ids))
                d["evidence_ids"] = merged
                d["evidence_auto_linked"] = True
                linked += 1
    return linked


def build_evidence_registry(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """本次检查实际采集到的证据清单。

    安全层 Critic 的 `confirmed_evidence_ids` 用于校验"缺陷是否挂在真实证据上"。
    引擎必须自己交出证据清单，否则 Critic 无从判断，只能一律判无据定性。

    证据来源在并入对账解析后变为四类：问卷回答 Q:、上传文档 DOC:、
    访谈记录 INT:、**对账差异 RECON:**（来自被检查方账务数据，可复算）。
    """
    registry: List[Dict[str, Any]] = []
    q = case.get("questionnaire") or {}
    for k, v in (q.items() if isinstance(q, dict) else []):
        if k in QUESTIONNAIRE_KEYS:
            registry.append({
                "evidence_id": f"Q:{k}",
                "source_type": "问卷回答",
                "content": f"{k} = {v}",
                "confirmed": True,
            })
    for name in (case.get("uploaded_files") or []):
        registry.append({
            "evidence_id": f"DOC:{name}",
            "source_type": "上传文档",
            "content": str(name),
            "confirmed": True,
        })
    for i, r in enumerate(case.get("interview_records") or [], 1):
        registry.append({
            "evidence_id": f"INT:{i}",
            "source_type": "访谈记录",
            "content": str((r or {}).get("question", ""))[:80],
            "confirmed": True,
        })
    for r in reconciliation_results(case):
        if not isinstance(r, dict):
            continue
        tid = r.get("task_id", "RECON")
        for i, b in enumerate(r.get("breaks") or [], 1):
            registry.append({
                "evidence_id": f"RECON:{tid}:{i}",
                "source_type": "对账差异",
                "content": (f"{b.get('account')} GL={b.get('gl_balance')} "
                            f"SUB={b.get('sub_balance')} 差异={b.get('variance')} "
                            f"({b.get('suspected_cause')})"),
                "confirmed": True,
            })
    return registry


def unclassified_answers(case: Dict[str, Any]) -> List[str]:
    """已识别但无法判定控制存在性的回答键。

    既不能据此认定缺陷，也不能据此认定"控制良好"。静默跳过等于假装判过了，
    因此必须披露，交人工确认。
    """
    from src.plugins.spec import classify_answer
    q = case.get("questionnaire") or {}
    if not isinstance(q, dict):
        return []
    known = set(_scoped_keys(case))
    out = []
    for k, v in q.items():
        if k not in known:
            continue
        if str(v or "").strip() and classify_answer(v) == "unknown":
            out.append(k)
    return out


def unrecognized_question_keys(case: Dict[str, Any]) -> List[str]:
    """返回问卷中本引擎未识别的键（这些回答不会进入任何检查规则）。

    静默丢弃会造成"我明明填了却没出现在报告里"的假安全感，故必须显式披露。
    """
    q = case.get("questionnaire") or {}
    if not isinstance(q, dict):
        return []
    known = set(_scoped_keys(case))
    return sorted(k for k in q if k not in known)


def _scoped_keys(case: Dict[str, Any]) -> Tuple[str, ...]:
    """本次检查范围内的问卷键（声明了 check_domains 时按域收窄）。"""
    return _plugins.known_question_keys(case.get("check_domains")) or QUESTIONNAIRE_KEYS


def assess_controls(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """控制测试：把问卷/文档证据翻译为"控制发现"。

    W4 起规则由插件提供（src/plugins/domains/*.py），本函数只做求值编排。
    新增检查域不需要修改本文件 —— 这是 W4 的验收标准。

    W7：`case["check_domains"]` 可声明本次只查哪些业务域（插件 id），
    未声明则查全部生效域。
    """
    return _plugins.evaluate_all(case, case.get("check_domains"))


# ----------------------------------------------------------------------------
# S3 风险控制矩阵 (RCM) — 内控审计核心工作底稿
# ----------------------------------------------------------------------------

# COSO 原则映射（用于 RCM 的"COSO原则"列）
_COSO_PRINCIPLE_MAP = {
    "控制环境": "原则1-5（控制环境）",
    "风险评估": "原则6-9（风险评估）",
    "控制活动": "原则10-12（控制活动）",
    "信息与沟通": "原则13-15（信息与沟通）",
    "监控": "原则16-17（监控活动）",
}

# 控制类型判断
def _infer_control_type(area: str, description: str) -> str:
    """推断控制类型：预防性(P) vs 检查性(D)。"""
    preventive_keywords = ["准入", "审批", "授权", "筛查", "分离", "限制", "加密", "权限"]
    detective_keywords = ["复核", "核对", "盘点", "审计", "监控", "预警", "对账", "检查"]
    text = area + description
    if any(k in text for k in preventive_keywords):
        return "预防性(P)"
    if any(k in text for k in detective_keywords):
        return "检查性(D)"
    return "预防性(P)"


def _infer_frequency(area: str) -> str:
    """推断控制频率。"""
    freq_map = {
        "供应商管理": "每次准入",
        "资金管理": "每笔交易",
        "税务合规": "月度",
        "销售管理": "每笔退款",
        "平台合规": "每日",
        "知识产权": "每次上架",
        "信息安全": "持续",
        "IT访问控制": "季度复核",
        "IT变更管理": "每次变更",
        "反舞弊": "持续+年度评估",
    }
    return freq_map.get(area, "日常")


def build_rcm(findings: List[Dict[str, Any]], case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """构建风险控制矩阵 (Risk Control Matrix)。

    RCM 是内控审计的核心工作底稿，将风险→控制→测试→结论结构化。
    """
    rcm = []
    for i, f in enumerate(findings, 1):
        area = f.get("area", "通用")
        desc = f.get("description", "")
        coso = f.get("coso_element", "")
        signals = f.get("signals", {})
        key = f.get("key", "")

        # 判断控制状态
        if signals.get("absence_of_control"):
            control_desc = "未建立控制"
            test_conclusion = "设计无效 — 控制缺失"
        elif signals.get("control_designed_not_run"):
            control_desc = "已设计但未执行"
            test_conclusion = "运行无效 — 控制未执行"
        elif signals.get("major_violation"):
            control_desc = "控制存在但存在重大违规"
            test_conclusion = "运行无效 — 存在违规"
        else:
            control_desc = "控制存在但需验证有效性"
            test_conclusion = "需进一步测试"

        rcm.append({
            "risk_id": f"R-{i:03d}",
            "risk_area": area,
            "risk_description": desc,
            "coso_element": coso,
            "coso_principle": _COSO_PRINCIPLE_MAP.get(coso, coso),
            "control_objective": f"确保{area}相关风险得到有效控制",
            "control_description": control_desc,
            "control_type": _infer_control_type(area, desc),
            # 频率/责任优先取插件声明值，缺失时回退基座推断（兼容历史插件）
            "control_frequency": _plugins.frequency_for(key, area) if key else _infer_frequency(area),
            "responsible": _plugins.responsible_for(key, area) if key else _infer_responsible(area),
            "test_method": _infer_test_method(signals),
            "sample_size": _infer_sample_size(signals),
            "test_conclusion": test_conclusion,
            "defect_ref": f"R-{i:03d}",
            "basis": f.get("basis_hint", ""),
            "standard_ref": f.get("standard_ref", ""),
        })
    return rcm


def _infer_responsible(area: str) -> str:
    resp_map = {
        "供应商管理": "采购部",
        "资金管理": "财务部",
        "税务合规": "财务部/税务",
        "销售管理": "客服部/财务部",
        "平台合规": "运营部",
        "知识产权": "合规/运营",
        "信息安全": "IT/信息安全",
        "IT访问控制": "IT/信息安全",
        "IT变更管理": "IT/运维",
        "反舞弊": "合规/内审/审计委员会",
    }
    return resp_map.get(area, "业务部门")


def _infer_test_method(signals: dict) -> str:
    if signals.get("absence_of_control"):
        return "文档审阅 + 访谈（确认控制是否存在）"
    if signals.get("control_designed_not_run"):
        return "抽样测试 + 穿行测试"
    if signals.get("major_violation"):
        return "发现抽样 + 实地观察"
    return "属性抽样 + 穿行测试"


def _infer_sample_size(signals: dict) -> str:
    if signals.get("absence_of_control") or signals.get("major_violation"):
        return "N/A（控制缺失，无需抽样）"
    if signals.get("is_key_control"):
        return "≥25（关键控制，置信95%）"
    return "≥10（一般控制，置信90%）"


# ----------------------------------------------------------------------------
# 穿行测试底稿 + 抽样测试记录 (S3 工作底稿)
# ----------------------------------------------------------------------------

def build_walkthrough(findings: List[Dict[str, Any]], case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """构建穿行测试底稿框架（结构化模板，待人工补充样本数据）。"""
    walkthrough = []
    for f in findings:
        area = f.get("area", "通用")
        signals = f.get("signals", {})
        # 控制缺失的不需要穿行测试
        if signals.get("absence_of_control"):
            design_conclusion = "控制缺失，无法进行穿行测试，直接认定为设计缺陷"
            control_points = [{"step": "—", "point": "控制不存在", "type": "—", "executor": "—", "frequency": "—"}]
        else:
            design_conclusion = "需通过穿行测试验证设计有效性"
            control_points = [
                {"step": "1", "point": "发起/申请", "type": "预防性", "executor": area + "专员", "frequency": "日常"},
                {"step": "2", "point": "审批/审核", "type": "预防性", "executor": area + "经理", "frequency": "每笔"},
                {"step": "3", "point": "执行/记录", "type": "检查性", "executor": area + "专员", "frequency": "日常"},
                {"step": "4", "point": "复核/对账", "type": "检查性", "executor": "财务/合规", "frequency": "月度"},
            ]
        walkthrough.append({
            "risk_id": f"WT-{findings.index(f)+1:03d}",
            "risk_area": area,
            "risk_description": f.get("description", ""),
            "coso_element": f.get("coso_element", ""),
            "process_description": f"（需人工补充：描述{area}业务循环的完整流程，包括发起、审批、执行、记录、复核等环节）",
            "control_points": control_points,
            "test_step_1": f"选取一笔代表性{area}交易，获取完整审批与执行记录",
            "test_step_2": f"追踪该交易从发起到完成的完整路径，记录每个控制点的执行情况",
            "test_step_3": "核实每个控制点是否按设计执行，记录执行证据",
            "test_step_4": "如有偏差，记录偏差原因并评估影响",
            "design_conclusion": design_conclusion,
        })
    return walkthrough


def build_sampling(findings: List[Dict[str, Any]], case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """构建抽样测试记录框架。"""
    sampling = []
    for f in findings:
        area = f.get("area", "通用")
        signals = f.get("signals", {})
        is_key = signals.get("is_key_control", False)
        is_absent = signals.get("absence_of_control", False)

        if is_absent:
            sample_size = "N/A（控制缺失）"
            sampling_method = "不适用（控制缺失，无法抽样）"
            operating_conclusion = "控制缺失，无法进行运行有效性测试"
        elif is_key:
            sample_size = "≥25（关键控制）"
            sampling_method = "属性抽样"
            operating_conclusion = "（待填：根据抽样结果判定）"
        else:
            sample_size = "≥10（一般控制）"
            sampling_method = "属性抽样"
            operating_conclusion = "（待填：根据抽样结果判定）"

        sampling.append({
            "risk_id": f"SP-{findings.index(f)+1:03d}",
            "risk_area": area,
            "risk_description": f.get("description", ""),
            "control_description": "未建立控制" if is_absent else "已设计控制，需验证运行有效性",
            "sampling_method": sampling_method,
            "population": f"（待填：定义抽样总体，如\"2026年上半年所有{area}交易\"）",
            "sample_size": sample_size,
            "sampling_basis": "置信水平95%，可容忍偏差率5%" if is_key else "置信水平90%，可容忍偏差率10%",
            "tdr": "5%" if is_key else "10%",
            "deviation_count": "（待填）",
            "deviation_rate": "（待填）",
            "operating_conclusion": operating_conclusion,
        })
    return sampling


# ----------------------------------------------------------------------------
# S0 立项与范围
# ----------------------------------------------------------------------------

def build_scope(case: Dict[str, Any]) -> Dict[str, Any]:
    business_type = case.get("business_type", "通用")
    company = case.get("company", "标的公司")
    industry_name, _, _, _ = get_industry_layer(business_type)
    # W7：行业知识库未覆盖该业务类型时必须显式披露。
    # 静默回落到"通用"会让使用者误以为行业专项风险已被考虑。
    industry_covered = bool(industry_name)

    # ── 上市公司 SOX 404 适用性检测 ──
    is_us_listed = any(kw in (company + business_type) for kw in
                       ["赴美上市", "在美上市", "SEC", "纳斯达克", "纽交所", "NYSE", "NASDAQ", "ADR", "SOX"])
    is_cn_listed = any(kw in (company + business_type) for kw in
                       ["A股", "上市", "沪深", "科创板", "创业板", "北交所"]) and not is_us_listed
    # W1 新增：中央企业/国有企业适用性检测 → 国资委内控与监管制度
    is_soe = any(kw in (company + business_type) for kw in
                 ["央企", "中央企业", "国资委", "国企", "国有", "国有资产"])

    standards = case.get("applicable_standards") or [
        "COSO 内部控制框架（2013）",
        "企业内部控制基本规范（2008）",
        "企业内部控制应用指引（2010）",
        "企业内部控制评价指引（2010）",
    ]
    if is_us_listed:
        standards += [
            "SOX 404 — 萨班斯法案第404条（ICFR管理层评估+外部审计鉴证）",
            "PCAOB AS 2201 — ICFR审计准则",
        ]
    if is_cn_listed:
        standards += [
            "企业内部控制审计指引（2010）— 上市公司内控审计",
            "财会〔2023〕30号 — 强化上市公司及拟上市企业内部控制建设、推进内控评价和审计",
        ]
    if is_soe:
        standards += [
            "国资委令第37号 — 中央企业违规经营投资责任追究实施办法（试行）",
            "国资发监督规〔2019〕101号 — 加强中央企业内部控制体系建设与监督工作的实施意见",
            "国资发监督规〔2020〕60号 — 深化中央企业内部审计监督工作的实施意见",
        ]

    scope_areas = case.get("scope_areas")
    if not scope_areas:
        scope_areas = [
            "控制环境（组织架构、职责分离、人员胜任）",
            "风险评估（识别与应对）",
            "控制活动（授权、复核、实物控制）",
            "信息与沟通（数据质量、对外沟通）",
            "内部监督（持续监控、缺陷整改）",
        ]
        if industry_name == "跨境":
            scope_areas += ["平台合规（时效/知产/禁限售）", "跨境税务（VAT/关税）", "产品认证（CE/FCC）"]
        if industry_name == "物流":
            scope_areas += ["承运商管理", "在途货损", "关务合规", "逆向物流"]
        if industry_name == "制造业":
            scope_areas += ["生产管理（排产/BOM/变更审批）", "质量控制（IQC/IPQC/OQC）", "设备管理", "安全生产", "成本核算"]
        if industry_name == "零售":
            scope_areas += ["收银管控", "库存周转与损耗", "促销合规", "会员数据保护", "退换货管理"]
        if industry_name == "金融":
            scope_areas += ["信贷管理（贷前/贷中/贷后）", "反洗钱合规（KYC/可疑交易报告）", "资本充足率", "投资者保护", "信息科技风险"]

        # ── ITGC 范围（依赖IT系统的企业均适用） ──
        scope_areas += [
            "IT 通用控制（访问控制/变更管理/运维管理）",
            "反舞弊（舞弊风险评估/举报热线/红旗筛查）",
        ]

        if is_us_listed:
            scope_areas += ["SOX 404 ICFR 评估（重要账户+关键控制+管理层评估）"]

    # 资料完备性检查：未提供的输入资料自动标记为"缺失"
    provided = case.get("input_materials", {}) or {}
    all_materials = [
        ("org_chart", "组织架构图+部门职责", "第一层"),
        ("job_description", "岗位说明书+权限指引表", "第一层"),
        ("policy_manual", "制度汇编/内控手册", "第一层"),
        ("business_process", "业务流程图+系统说明", "第一层"),
        ("major_decision_rules", "三重一大议事规则", "第一层"),
        ("contract_registry", "合同台账+供应商名录", "第二层"),
        ("asset_inventory", "资产盘点报告", "第二层"),
        ("budget_execution", "预算执行情况", "第二层"),
        ("bank_reconciliation", "银行对账单/调节表", "第二层"),
        ("prior_ic_report", "最近内控评价报告", "第三层"),
        ("audit_reports", "内外审计报告+整改", "第三层"),
        ("board_minutes", "董事会/总办会纪要", "第三层"),
        ("prior_defect_log", "上期缺陷整改台账", "第三层"),
    ]
    missing_materials = [
        {"key": k, "name": n, "layer": l}
        for k, n, l in all_materials
        if k not in provided
    ]
    provided_materials = [
        {"key": k, "name": n, "layer": l}
        for k, n, l in all_materials
        if k in provided
    ]

    warnings = []
    if not industry_covered:
        warnings.append(
            f"行业知识库未覆盖业务类型『{business_type}』，本次仅按通用内控框架检查，"
            f"行业专项风险（如行业特有监管要求、行业惯例控制点）需人工补充")

    return {
        "company": case.get("company", "标的公司"),
        "business_type": business_type,
        "industry": industry_name or case.get("industry", "通用"),
        "industry_covered": industry_covered,
        "warnings": warnings,
        "is_us_listed": is_us_listed,
        "is_cn_listed": is_cn_listed,
        "is_soe": is_soe,  # 中央企业/国有企业（W1 新增）
        "applicable_standards": standards,
        "scope_areas": scope_areas,
        "check_objective": "对标的公司内部控制设计与运行有效性进行专项检查，识别缺陷并给出整改与验证方案。",
        "provided_materials": provided_materials,
        "missing_materials": missing_materials,
        "materials_completeness": f"{len(provided_materials)}/{len(all_materials)}",
    }


# ----------------------------------------------------------------------------
# S4 缺陷认定（调用缺陷分级引擎）
# ----------------------------------------------------------------------------

def grade_findings(findings: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """把控制发现认定为缺陷。

    排序后统一编号 D-01…：缺陷清单 → 整改建议 → 验证台账此前靠
    「缺陷描述全文」互相引用，描述一改就断链，也无法在台账里做交叉索引。
    """
    defects = []
    for f in findings:
        d = grade_defect(
            f["description"],
            coso_element=f["coso_element"],
            signals=f["signals"],
            loss_amount=f.get("loss_amount"),
            loss_source=f.get("loss_source") or LOSS_UNQUANTIFIED,
            basis=f["basis_hint"],
        )
        d["area"] = f["area"]
        d["key"] = f.get("key")
        d["evidence_ids"] = f.get("evidence_ids") or []
        # loss_estimate 保留为兼容别名：仅在有量化依据时为数值，否则 None
        # （旧实现在此处写入规则常量，导致报告出现无来源金额）
        d["loss_estimate"] = d.get("loss_amount")
        d["loss_hint"] = f.get("loss_hint")
        defects.append(d)
    # 重大优先排序后编号：编号稳定可追溯（报告、整改、验证共用同一套 D-xx）
    order = {"重大缺陷": 0, "重要缺陷": 1, "一般缺陷": 2}
    defects.sort(key=lambda x: order.get(x["severity"], 9))
    for i, d in enumerate(defects, 1):
        d["id"] = f"D-{i:02d}"
    return defects


def decide_effectiveness(summary: Dict[str, int],
                         sufficiency: Dict[str, Any],
                         scope_note: str = "") -> Tuple[str, str]:
    """结论判定（唯一入口，图与确定性引擎共用）。

    结论门槛：输入不足以支撑结论时不得给出"有效"——
    0 发现 + 0 输入 = 没查，不等于没问题。

    此前 graph 节点另写了一套判定逻辑，导致同一份输入在两条链路上结论不一致
    （引擎说"无法评定"、图说"有效"）。判定必须只有一个实现。
    """
    if sufficiency.get("can_conclude", True):
        rating = ("无效" if summary.get("重大缺陷", 0) > 0
                  else ("一般" if summary.get("重要缺陷", 0) > 0 else "有效"))
        rating_basis = (
            f"存在 {summary.get('重大缺陷', 0)} 项重大缺陷，内部控制体系未能合理保证控制目标的实现。"
            if summary.get("重大缺陷", 0) > 0
            else (f"存在 {summary.get('重要缺陷', 0)} 项重要缺陷，内部控制体系存在显著薄弱环节，需限期整改。"
                  if summary.get("重要缺陷", 0) > 0
                  else "未发现重大或重要缺陷，内部控制体系运行基本有效。"))
    else:
        rating = "无法评定"
        rating_basis = (
            "输入不足以支撑结论："
            + "；".join(sufficiency.get("limitations") or [])
            + "。本报告仅反映已取得输入范围内的检查情况，"
              "不得据此认定内部控制体系有效；未发现的缺陷不等于不存在。")
    if scope_note:
        rating_basis = scope_note + rating_basis
    return rating, rating_basis


# ----------------------------------------------------------------------------
# W7：输入充分性评估 —— 防止"没查到"被当成"没问题"
# ----------------------------------------------------------------------------

# 覆盖率低于此比例时，结论不得表述为"体系有效"
COVERAGE_MIN_FOR_CONCLUSION = 0.3


def assess_input_sufficiency(case: Dict[str, Any], scope: Dict[str, Any]) -> Dict[str, Any]:
    """评估本次检查的输入是否足以支撑结论。

    这是防"假阴性"的闸门：问卷只答了 69 项里的 2 项、什么资料都没上传，
    却得出"内部控制体系运行基本有效"——这不是结论，是没查。
    此时必须显式给出"无法评定"，而不是用 0 发现反推有效。
    """
    q = case.get("questionnaire") or {}
    if not isinstance(q, dict):
        q = {}
    known = _scoped_keys(case)
    # 「不适用」= 本公司无此业务：既不算已作答，也不计入分母。
    # 若计入分母，填问卷的人只要全选"不适用"就能把覆盖率刷到 100%，
    # 等于给回避发通行证 —— 这个选项必须带代价。
    na_keys = sorted(k for k in q if k in known and _plugins.is_not_applicable(q[k]))
    na_set = set(na_keys)
    answered = [k for k in q
                if k in known and k not in na_set and str(q[k] or "").strip()]
    denom = len(known) - len(na_keys)
    rate = (len(answered) / denom) if denom else 0.0

    docs = [f for f in (case.get("uploaded_files") or []) if f]
    interviews = [r for r in (case.get("interview_records") or []) if r]
    materials = scope.get("materials_completeness") or "0/13"
    try:
        provided_n = int(str(materials).split("/")[0])
        total_n = int(str(materials).split("/")[1])
        material_rate = provided_n / total_n if total_n else 0.0
    except (ValueError, IndexError):
        provided_n, total_n, material_rate = 0, 13, 0.0

    has_any_input = bool(answered or docs or interviews or provided_n)
    limitations: List[str] = []
    if not has_any_input:
        limitations.append("未取得任何有效输入（问卷未作答、无上传资料、无访谈记录）")
    if not answered:
        limitations.append("问卷无有效作答，无法开展控制测试")
    elif rate < COVERAGE_MIN_FOR_CONCLUSION:
        limitations.append(
            f"问卷覆盖率仅 {rate:.0%}（{len(answered)}/{len(known)}），"
            f"远低于可下结论的 {COVERAGE_MIN_FOR_CONCLUSION:.0%} 门槛")
    if not docs and not interviews:
        limitations.append("无文档或访谈佐证，证据仅来自被检查方自述")
    if material_rate < 0.5:
        limitations.append(f"输入资料完备性 {materials}，不足一半")
    if na_keys:
        # 逐条披露：不适用是使用者单方面声明，不披露就变成静默缩范围
        limitations.append(
            f"问卷中 {len(na_keys)} 项被填为「不适用」（本公司无此业务），"
            f"已从覆盖率分母中扣除，须逐条人工确认是否确属不适用："
            + "、".join(na_keys))

    if not has_any_input:
        verdict = "严重不足"
    elif (not answered) or rate < COVERAGE_MIN_FOR_CONCLUSION:
        verdict = "不足"
    elif material_rate < 0.5 or (not docs and not interviews):
        verdict = "基本充分"
    else:
        verdict = "充分"

    return {
        "answered_count": len(answered),
        "known_key_count": len(known),
        "effective_key_count": denom,
        "not_applicable_keys": na_keys,
        "coverage_rate": round(rate, 3),
        "materials_completeness": materials,
        "materials_provided": provided_n,
        "document_evidence": len(docs),
        "interview_evidence": len(interviews),
        "verdict": verdict,
        "can_conclude": has_any_input and bool(answered)
        and rate >= COVERAGE_MIN_FOR_CONCLUSION,
        "limitations": limitations,
    }


# ----------------------------------------------------------------------------
# S5 整改建议（整改手册）
# ----------------------------------------------------------------------------

REMEDIATION_PLAYBOOK = {
    "供应商管理": ("建立供应商准入跨部门评审机制（采购+品控+财务），设定量化准入标准并年审",
                   "采购负责人 / 合规", 30, "确保供应商资质真实、评审独立"),
    "资金管理": ("实行不相容职务分离，付款与采购/记账分人；网银 U 盾分持；大额支付集体决策",
                   "财务负责人", 15, "防止资金挪用与舞弊"),
    "税务合规": ("注册目的国 VAT；建立销售与税金台账；留存平台代扣凭证备查",
                   "财务负责人 / 税务", 45, "满足跨境税务申报与抵扣合规"),
    "销售管理": ("退货退款实行二次复核；设定退款权限与阈值；异常退款预警",
                   "客服负责人 / 财务", 20, "降低资金损失与舞弊"),
    "平台合规": ("接入平台履约时效监控；建立超时预警与赔付预案",
                   "运营负责人", 25, "避免降权与平台罚款"),
    "知识产权": ("上架前知识产权筛查；建立禁售/资质前置清单",
                   "合规 / 运营", 30, "防止侵权下架与资金冻结"),
    "信息安全": ("开展数据出境合规评估；最小权限与定期权限审计",
                   "信息安全负责人", 40, "满足数据安全与个人信息保护要求"),
    "IT访问控制": ("建立季度用户权限复核(UAR)机制；离职48h内禁用账号；关键系统强制MFA；特权账号最小化",
                   "IT负责人 / 信息安全", 25, "确保只有授权用户可访问系统与数据（ITGC-访问控制）"),
    "IT变更管理": ("建立变更管理流程：RFC申请→CAB审批→测试→运维迁移→回退方案；开发人员无生产环境写权限",
                   "IT负责人 / 运维主管", 30, "确保变更经过审批测试后上线（ITGC-变更管理）"),
    "反舞弊": ("建立匿名举报热线（电话+邮箱+在线表单）；制定反舞弊政策与行为准则；开展年度反舞弊培训",
                   "合规 / 内审 / 审计委员会", 45, "满足《基本规范》第41条反舞弊机制要求"),
}

# 缺陷级专属整改模板（2026-10-12 修复：同领域多个缺陷此前共用同一领域模板，
# 导致 M04 不相容职务与 M05 外汇合规的整改建议文案完全重复）
DEFECT_SPECIFIC_REMEDIATION: Dict[str, tuple] = {
    "跨境收款未做外汇合规核对，存在汇率与申报风险": (
        "建立跨境收付款外汇合规核对流程：收款与报关/物流单据逐笔核对一致；"
        "外汇收入按申报口径归集并按期申报；汇率折算与汇兑损益月度核算；大额外汇收付双人复核",
        "财务负责人", 15, "消除申报口径不一致与汇率敞口失控风险，满足外汇及税务合规要求"),
}


# 整改时限上限（天）。等级越高越紧迫：重大不得晚于重要，重要不得晚于一般。
# 此前是「重大 = 领域工期 - 10 天」，而领域工期本身差异大，
# 结果出现重大缺陷 35 天、重要缺陷 15 天的倒置——重大缺陷反被排到最后整改。
SEVERITY_DEADLINE_CAP = {"重大缺陷": 30, "重要缺陷": 45, "一般缺陷": 60}
_SEVERITY_ORDER = ("重大缺陷", "重要缺陷", "一般缺陷")


def _remediation_days(defect: Dict[str, Any], area_days: int) -> int:
    """单项整改天数 = min(领域必要工期, 等级上限)。"""
    cap = SEVERITY_DEADLINE_CAP.get(defect.get("severity", ""), 60)
    try:
        area_days = int(area_days)
    except (TypeError, ValueError):
        area_days = 30
    return max(7, min(area_days, cap))


def build_remediation(defects: List[Dict[str, Any]], case: Dict[str, Any]) -> List[Dict[str, Any]]:
    as_of = _as_of(case)
    draft: List[Dict[str, Any]] = []
    for d in defects:
        area = d.get("area", "通用")
        # 整改文案优先级：插件规则自带 > 缺陷级专属 > 领域通用
        template = (_plugins.remediation_for(d.get("key", ""), area)
                    or DEFECT_SPECIFIC_REMEDIATION.get(d.get("description", ""))
                    or REMEDIATION_PLAYBOOK.get(area))
        if template:
            measure, responsible, days, objective = template
        else:
            measure = f"针对“{d['description']}”补充控制设计或强化执行"
            responsible = "对应业务负责人"
            days = 30
            objective = "消除该项缺陷"
        draft.append({
            "defect": d, "measure": measure, "responsible": responsible,
            "objective": objective,
            "days": _remediation_days(d, days),
            "area_days": days,
        })

    # 单调性收口：低等级缺陷的时限不得早于高等级缺陷，
    # 否则整改台账会出现「先改小问题、后改大问题」的排序。
    floor = 0
    for sev in _SEVERITY_ORDER:
        bucket = [x for x in draft if x["defect"].get("severity") == sev]
        if not bucket:
            continue
        for x in bucket:
            x["days"] = max(x["days"], floor)
        floor = max(x["days"] for x in bucket)

    measures = []
    for i, x in enumerate(draft, 1):
        d = x["defect"]
        measures.append({
            "id": f"M{i:02d}",
            "defect_id": d.get("id") or "",
            "defect_ref": d["description"],
            "severity": d["severity"],
            "measure": x["measure"],
            "responsible": x["responsible"],
            "deadline": (as_of + timedelta(days=x["days"])).strftime("%Y-%m-%d"),
            "remediation_days": x["days"],
            "deadline_rule": (f"等级上限 {SEVERITY_DEADLINE_CAP.get(d['severity'], 60)} 天"
                              f" / 领域工期 {x['area_days']} 天，取较小值"),
            "control_objective": x["objective"],
            "basis": d.get("basis", "企业内部控制基本规范"),
        })
    return measures


# ----------------------------------------------------------------------------
# S6 整改验证
# ----------------------------------------------------------------------------

def build_verification(measures: List[Dict[str, Any]], case: Dict[str, Any]) -> Dict[str, Any]:
    evidence = case.get("remediation_evidence", {}) or {}
    rows = []
    closed = 0
    for m in measures:
        has = bool(evidence.get(m["id"]))
        status = "已闭环" if has else "待整改/验证"
        if has:
            closed += 1
        rows.append({
            "id": m["id"],
            "measure": m["measure"],
            "deadline": m["deadline"],
            "status": status,
            "evidence": "已提交整改证据" if has else "尚未提交",
        })
    return {
        "total": len(measures),
        "closed": closed,
        "open": len(measures) - closed,
        "rows": rows,
        "conclusion": "部分整改已闭环，其余按计划推进；重大缺陷须优先闭环并复核。" if closed else "整改尚未提交证据，待执行后复测。",
    }


# ----------------------------------------------------------------------------
# S8 从零新建内控制度
# ----------------------------------------------------------------------------

def build_ic_system(case: Dict[str, Any]) -> Dict[str, str]:
    business_type = case.get("business_type", "通用")
    industry_name, ind_k, _, _ = get_industry_layer(business_type)
    chapters = []

    chapters.append(("第一章 总则", "为规范公司经营管理、防范风险，依据《企业内部控制基本规范》及配套指引建立本制度。"
                      "本制度适用于公司各部门及跨境业务全流程。"))
    chapters.append(("第二章 控制环境", "设立清晰的组织架构与权责分配；关键不相容职务分离（采购与付款、收款与记账）；"
                      "建立诚信与道德准则、人员胜任能力标准与问责机制。"))
    chapters.append(("第三章 风险评估", "建立风险识别与评估机制，覆盖供应、货损、时效、税务、平台、知识产权、数据等风险；"
                      "对高风险领域设定应对策略与预警指标。"))
    chapters.append(("第四章 控制活动", "落实授权审批、职责分离、实物控制、复核对账等控制活动；"
                      "对采购、销售、资金、税务、平台履约、知识产权等环节设定关键控制点。"))
    chapters.append(("第五章 信息与沟通", "保证内部信息真实完整、流转顺畅；建立对外沟通（平台、监管、客户）机制；"
                      "加强数据安全与跨境数据出境合规。"))
    chapters.append(("第六章 内部监督", "建立持续监控与独立评价机制；缺陷一经发现纳入整改闭环；"
                      "重大缺陷及时向管理层与审计委员会报告。"))

    # ── IT 通用控制章节 ──
    chapters.append(("第七章 IT 通用控制", _build_itgc_chapter()))

    # ── 反舞弊章节 ──
    chapters.append(("第八章 反舞弊机制", _build_anti_fraud_chapter()))

    if industry_name == "跨境" or "跨境" in business_type:
        chapters.append(("第九章 跨境业务专项", _build_crossborder_chapter(
            business_type, case.get("platforms", []), case.get("markets", []))))
    if industry_name == "物流":
        chapters.append(("第九章 物流业务专项", "承运商准入与考核；在途货损追溯；关务复核（HS 编码、申报价值）；"
                         "逆向物流（退货验收与二次销售判定）。" + _trim(ind_k)))
    chapters.append(("第十章 附则", "本制度由[归口部门]负责解释与修订；自发布之日起施行，每年至少评审一次。"))

    return {title: body for title, body in chapters}


def _build_crossborder_chapter(business_type: str, platforms: list, markets: list) -> str:
    """构建跨境业务专项章节（可操作的 SOP，非通用模板）。

    覆盖四大痛点：平台履约 SLA 监控、产品合规（认证+标签+GPSR）、
    物流商对账差异核验、平台罚款申诉流程。
    """
    parts = [
        "本章针对跨境商家（特别是平台半托管模式）的高频合规痛点，将日常操作嵌入内控流程，",
        "确保「上架即合规、发货可追溯、对账有校验、罚单能申诉」。\n",
    ]

    # ── 第一节：平台履约 SLA 监控 ──
    parts.extend([
        "## 第一节 平台履约时效 SLA 监控\n",
        "> 适用场景：Temu 半托管 / TikTok Shop 等平台对发货、揽收、妥投有时效考核，",
        "不达标将触发降权、罚款甚至关店。\n",
        "### 1.1 关键指标\n",
        "- 发货时效：订单生成 → 物流揽收（Temu 半托管 2026 年目标 ≤ 24h）\n",
        "- 揽收时效：物流揽收 → 首条轨迹更新（目标 ≤ 12h）\n",
        "- 妥投时效：发货 → 签收（以平台承诺时效为准，超时 = 违规）\n",
        "- 本地仓履约占比：本地发货订单占总订单比例（Temu 2026 年目标 ≥ 80%）\n",
        "### 1.2 监控机制\n",
        "- 每日从平台后台/ERP 拉取「超时预警」订单清单，按紧急程度分级：\n",
        "  红色（24h 内将超时）、黄色（48h 内将超时）、绿色（有余量）\n",
        "- 对红色订单：立即核查仓库拣货/出库状态，必要时切换快递渠道（如从经济线切到标准线）\n",
        "- 建立「物流商时效日报」：记录各物流商当日/本周/本月准时率，连续 3 天低于 90% 的启动约谈\n",
        "### 1.3 超时赔付预案\n",
        "- 设定单笔赔付上限（参考平台规则，通常为订单金额 × 5%，最低 ¥5，最高 ¥50）\n",
        "- 单日超时订单 ≥ 10 笔启动批量赔付评估，核算当日最大资损\n",
        "- 超时原因分类归档（仓库延迟 / 物流商延误 / 地址错误 / 缺货），每月复盘 TOP3 原因并整改\n",
        "\n",
    ])

    # ── 第二节：产品合规（认证 + 标签 + GPSR） ──
    parts.extend([
        "## 第二节 产品合规：认证、标签与 GPSR\n",
        "> 产品不合规是跨境商家的「一票否决」项——认证缺失 = 海关扣货 / 平台下架 / 监管罚款。\n",
        "### 2.1 上架前认证检查清单\n",
        "每款新品上架前，必须逐项确认：\n",
        "- [ ] 目的国强制认证是否齐全？（欧盟 CE、美国 FCC、英国 UKCA、日本 PSE 等）\n",
        "- [ ] 认证测试报告与技术文件（TCF）是否在有效期内并留档可查？\n",
        "- [ ] 符合性声明（DoC）是否已签署并存档？\n",
        "- [ ] 是否属于平台禁售/限售品类？（儿童、食品、医疗、电池、液体、武器仿品等）\n",
        "- [ ] 如属高风险品类（儿童/电子/美妆），是否需要公告机构（NB）介入？\n",
        "### 2.2 GPSR 合规（欧盟强制，2024.12.13 起全面执行）\n",
        "在欧盟销售的非食品消费品必须满足以下四项要求，每款 SKU 逐项核查：\n",
        "（1）**欧盟授权代表**：指定欧盟境内法人/机构作为授权代表（EC REP），联系方式印在产品或包装上；\n",
        "（2）**技术文件**：包含产品描述、设计图纸、风险评估、测试报告，随时可向监管机构提供；\n",
        "（3）**可追溯标签**：产品/包装上标注型号、批号、序列号等可追溯信息；\n",
        "（4）**在线安全信息**：在商品详情页展示制造商名称、地址、授权代表信息及安全警告。\n",
        "### 2.3 标签合规\n",
        "- 语种：使用目的国官方语言（如销往法国须法语标签）\n",
        "- 内容：品名、成份/材质、原产地、警示语（如小部件窒息警告）、使用说明\n",
        "- 电子电器：须加贴 WEEE 标识（欧盟）、FCC 标识（美国）\n",
        "- 纺织品：须标注纤维成份及护理说明\n",
        "### 2.4 知识产权筛查\n",
        "- 上架前用品牌词/卡通形象/知名 IP 在平台搜索，确认没有同名或近似产品\n",
        "- 避免使用未授权的品牌词、卡通形象、明星肖像\n",
        "- 自有品牌及时注册商标/外观专利，保留在先使用证据\n",
        "\n",
    ])

    # ── 第三节：物流商对账差异核验 ──
    parts.extend([
        "## 第三节 物流商对账差异核验\n",
        "> 跨境物流费用通常占营收 10%-25%，对账差异是「无声的利润流失」。\n",
        "### 3.1 对账周期与流程\n",
        "- 周期：月度对账，关键物流商（月运费 > ¥50,000）建议半月对一次\n",
        "- 流程：导出物流商账单 → 逐笔匹配系统订单 → 标记差异 → 差异确认 → 差异处理\n",
        "### 3.2 差异分类与处理\n",
        "| 差异类型 | 说明 | 容差 | 超容差处理 |\n",
        "|---------|------|------|----------|\n",
        "| 重量差异 | 物流商称重 vs 发货实重 | > 50g | 要求复秤并提供称重凭证 |\n",
        "| 计费方式差异 | 体积重 vs 实重计费不一致 | > 1kg | 核实计费规则，要求退差价 |\n",
        "| 未发货扣费 | 已取消/未发货订单仍被计费 | 任何 | 提供取消记录，要求全额冲销 |\n",
        "| 轨迹异常 | 无轨迹/虚假轨迹但已计费 | 任何 | 暂停付款，要求物流商提供签收证明 |\n",
        "| 附加费争议 | 燃油附加费/偏远附加费等 | 参考合同 | 按合同条款核实，超合同部分拒付 |\n",
        "### 3.3 物流商考核\n",
        "- 建立「物流商月度评分卡」：时效达成率（30%）、妥投率（25%）、",
        "对账差异率（20%）、投诉率（15%）、价格竞争力（10%）\n",
        "- 对账差异率连续 3 月 > 5% 的物流商，启动降量或替代方案\n",
        "\n",
    ])

    # ── 第四节：平台罚款申诉流程 ──
    parts.extend([
        "## 第四节 平台罚款申诉 SOP\n",
        "> Temu/TikTok Shop 等平台对违规行为有自动罚款机制，但**多数罚款有申诉窗口**。",
        "及时申诉可挽回 50%-90% 的罚款损失。\n",
        "### 4.1 常见罚单类型与申诉策略\n",
        "| 罚单类型 | 平台判罚依据 | 申诉要点 | 申诉时效 |\n",
        "|---------|------------|---------|--------|\n",
        "| 超时发货 | 订单超承诺时效未揽收 | 提供物流商揽收凭证，证明商家侧按时出库 | 7 天内 |\n",
        "| 虚假轨迹 | 物流轨迹异常/停滞 | 提供物流商书面说明，证明系统对接异常 | 7 天内 |\n",
        "| 商品与描述不符 | 用户投诉/平台抽检 | 提供产品实拍、检测报告，证明无明显差异 | 15 天内 |\n",
        "| IP 侵权 | 品牌方投诉 | 提供授权书或在先使用证据，无法证明则立即下架 | 5 天内 |\n",
        "| 禁售品上架 | 平台巡检发现 | 提供产品合规证明（如非禁售品类），否则认罚下架 | 5 天内 |\n",
        "### 4.2 申诉流程\n",
        "1. **收罚单**：平台后台 → 违规中心 → 查看罚单详情与申诉入口\n",
        "2. **分类与时效**：按上述分类确认申诉策略，标注申诉截止日（倒计时提醒）\n",
        "3. **准备材料**：取证截图（订单/物流/沟通记录）、授权书/认证文件、物流商书面说明\n",
        "4. **提交申诉**：在平台申诉入口提交材料，保留提交成功的截图与申诉编号\n",
        "5. **跟进**：48h 内未回复 → 催办；申诉被驳 → 分析被驳原因，二次补充材料\n",
        "6. **归档**：申诉成功/失败均记录在「罚单台账」中，月末输出罚单统计与趋势分析\n",
        "### 4.3 罚单台账\n",
        "建立电子台账，记录：罚单编号 / 罚单类型 / 涉及 SKU / 罚金金额 / 申诉结果 /",
        "挽回金额 / 根因分析 / 是否已整改。每月出「罚单月报」向管理层汇报罚金趋势与整改进展。\n",
        "\n",
    ])

    # ── 第五节：每日三检查（轻量自检框架） ──
    # 从 crossborder.py 知识库抽取核心自检点
    from src.knowledge.crossborder import CROSSBORDER_FRAMEWORK
    parts.append("## 第五节 每日三检查（自我合规框架）\n")
    parts.append(CROSSBORDER_FRAMEWORK)
    parts.append("\n")

    return "\n".join(parts)


def _trim(text: str, n: int = 240) -> str:
    text = (text or "").strip()
    return text[:n] + ("…" if len(text) > n else "")


def _build_itgc_chapter() -> str:
    """构建 IT 通用控制章节（基于 ITGC 框架四大领域）。"""
    return (
        "本章依据《企业内部控制应用指引第18号——信息系统》及 COBIT 2019 框架，"
        "建立 IT 通用控制四大领域管理规范。\n\n"
        "第一节 逻辑访问控制\n"
        "  - 用户身份管理：新用户创建须经审批，离职/转岗 48h 内禁用/调整权限\n"
        "  - 最小权限原则：权限分配基于岗位职责，禁止过度授权\n"
        "  - 特权账户管理：管理员账号每系统不超过 3 个，操作日志不可篡改\n"
        "  - 认证管理：密码 ≥8 位含大小写+数字+特殊字符，90 天强制更换，关键系统强制 MFA\n"
        "  - 权限复核：每季度执行用户权限复核(UAR)，记录复核结果并留存\n\n"
        "第二节 变更管理\n"
        "  - 变更分类：标准变更(预批准)/常规变更(CAB审批)/紧急变更(事后48h补审批)\n"
        "  - 职责分离：开发人员 ≠ 测试人员 ≠ 迁移人员，开发无生产环境写权限\n"
        "  - 测试要求：变更须经单元测试→集成测试→UAT，测试数据不得使用生产数据\n"
        "  - 回退方案：每次变更须有回退计划，变更窗口在低业务时段\n\n"
        "第三节 运维管理\n"
        "  - 作业调度：批处理作业有清单和时间表，失败有告警和重试\n"
        "  - 备份恢复：每日增量+每周全量+异地备份，每季度恢复演练\n"
        "  - 事件管理：生产事件分级(P1-P4)，P1/P2 须有事后复盘报告\n"
        "  - 业务连续性：BCP 计划每年更新，DR 演练每年至少一次\n\n"
        "第四节 小企业简化\n"
        "  小企业可使用云服务商内置 IAM/备份/监控，但须满足最低要求：\n"
        "  密码策略 + 离职即时禁权 + 季度权限复核 + 每日自动备份"
    )


def _build_anti_fraud_chapter() -> str:
    """构建反舞弊机制章节（基于《基本规范》第41条 + ACFE 框架）。"""
    return (
        "本章依据《企业内部控制基本规范》第四十一条及 ACFE 反舞弊框架，"
        "建立反舞弊四道防线体系。\n\n"
        "第一节 舞弊风险评估\n"
        "  - 每年开展一次舞弊风险评估，覆盖资产侵占、财务报告舞弊、腐败贿赂三大类型\n"
        "  - 评估维度：舞弊类型 × 业务循环 × 风险因素（压力/机会/合理化）\n"
        "  - 高风险领域（采购、资金、销售）加大控制密度和检测频率\n\n"
        "第二节 预防层控制\n"
        "  - 制定《行为准则》和《反腐败政策》，全员签署\n"
        "  - 关键岗位背景调查，入职时签署廉洁承诺书\n"
        "  - 不相容职务分离（见第三章），管理层不得凌驾于控制之上\n"
        "  - 年度反舞弊培训（≥2 课时），覆盖全体员工\n\n"
        "第三节 检测层控制\n"
        "  - 建立匿名举报热线（电话+邮箱+在线表单），24h 内受理登记\n"
        "  - 举报人信息严格保密，禁止任何形式打击报复\n"
        "  - 关键业务数据分析：异常交易筛选、供应商穿透、关联方匹配\n"
        "  - 管理层突击盘点和例外报告审查\n\n"
        "第四节 响应与恢复\n"
        "  - 调查程序：低风险→合规自查，中风险→内审调查，高风险→外部调查介入\n"
        "  - 调查报告上报审计委员会（涉及管理层时直接上报董事会）\n"
        "  - 处置：纪律处分/法律追索/民事索赔/刑事报案\n"
        "  - 缺陷整改：修复控制缺陷 + 强化控制 + 更新培训\n\n"
        "第五节 红旗信号监控\n"
        "  建立红旗信号清单（50 条），按管理层行为/财务数据/运营数据/信息系统/控制环境/交易特征"
        "六大维度定期筛查，发现红旗信号即启动调查评估程序"
    )


# ----------------------------------------------------------------------------
# 工具
# ----------------------------------------------------------------------------

def _as_of(case: Dict[str, Any]) -> datetime:
    s = case.get("as_of")
    if s:
        try:
            return datetime.strptime(s, "%Y-%m-%d")
        except Exception:
            pass
    # W0-R5 修复：原先兜底写死 datetime(2026, 7, 13)，随时间推移会让所有报告
    # 落在错误的检查时点上。改为取当前日期。
    return datetime.now()


# ----------------------------------------------------------------------------
# 总入口
# ----------------------------------------------------------------------------

def resolve_scope(case: Dict[str, Any]) -> Dict[str, Any]:
    """未声明检查域时，按"填了哪些域的题就对哪些域负责"收敛范围。

    不声明域 = 全量检查，分母是全部生效检查点（当前 90+ 项）。真实使用者
    一次填十几道题，覆盖率必然远低于结论门槛，结果恒为"无法评定"——
    工具能跑但永远给不出结论，等于不可用。

    故按本次实际作答反推范围（与预填模板的域推断同一套逻辑），并标记
    `domain_source="inferred"`，在报告中声明该范围系由作答反推、须人工确认。
    明确声明了域的，一律以声明为准（`declared`），不做推断。
    """
    if case.get("check_domains"):
        case = dict(case)
        case["domain_source"] = "declared"
        return case
    q = case.get("questionnaire") or {}
    if not isinstance(q, dict) or not q:
        return case
    inferred = _plugins.infer_domains(q.keys())
    if not inferred:
        return case
    case = dict(case)
    case["check_domains"] = inferred
    case["domain_source"] = "inferred"
    return case


def run_specialist_check(case: Dict[str, Any]) -> Dict[str, Any]:
    case = resolve_scope(case)
    scope = build_scope(case)
    findings = assess_controls(case)
    rcm = build_rcm(findings, case)
    walkthrough = build_walkthrough(findings, case)
    sampling = build_sampling(findings, case)
    defects = grade_findings(findings)
    # 对账证据：解析被检查方的账务数据，作为可复算证据挂到相关域缺陷上。
    # 注意顺序——只给已认定的缺陷补证据，绝不因对账有差异而新增缺陷。
    recon_results = reconciliation_results(case)
    recon_linked = link_recon_evidence(defects, recon_results)
    summary = summarize_defects(defects)
    measures = build_remediation(defects, case)
    verification = build_verification(measures, case)
    policy_alerts = match_policy_alerts({
        "industry": scope["industry"],
        "platforms": case.get("platforms", []),
        "markets": case.get("markets", []),
        "business_type": case.get("business_type", ""),
    })
    unrecognized = unrecognized_question_keys(case)
    scoped_keys = _scoped_keys(case)
    _q = case.get("questionnaire") or {}
    answered = {k for k in _q if k in scoped_keys}
    na_declared = sorted(k for k in answered if _plugins.is_not_applicable(_q.get(k)))
    sufficiency = assess_input_sufficiency(case, scope)
    # 检查范围：声明了域就是"专项检查"，结论只对声明范围负责
    scoped = _plugins.resolve_domains(case.get("check_domains"))
    scope_note = ""
    if scoped:
        if case.get("domain_source") == "inferred":
            scope_note = ("本次检查范围**未按使用者声明确定**，而是由本次实际作答"
                          "反推得出：")
        else:
            scope_note = "本次为专项检查，范围为："
        scope_note += ("、".join(p.name for p in scoped)
                       + f"（共 {len(scoped_keys)} 项检查点）。结论仅对该范围有效，"
                         "未纳入范围的领域未作检查，不构成对其有效性的结论。")
        if case.get("domain_source") == "inferred":
            scope_note += "**该范围须由检查负责人确认后方可据此出具正式报告。**"

    rating, rating_basis = decide_effectiveness(summary, sufficiency, scope_note)
    result = {
        "scope": scope,
        "findings_count": len(findings),
        # 覆盖率披露：本引擎只识别已注册规则对应的问卷项，其余回答不会进入任何检查规则。
        # 静默丢弃会造成"填了却没进报告"的假安全感，故显式披露。
        "questionnaire_coverage": {
            "recognized_keys": sorted(answered),
            "unrecognized_keys": unrecognized,
            "known_key_count": len(scoped_keys),
            "unrecognized_count": len(unrecognized),
            # 已识别但语义无法判定的回答：既不触发缺陷也不算"控制良好"，
            # 静默跳过会让使用者以为已判定。必须逐项列出交人工确认。
            "unclassified_keys": sorted(unclassified_answers(case)),
            # 声明「不适用」的项：已从覆盖率分母扣除，须人工确认
            "not_applicable_keys": na_declared,
        },
        "check_domains": ([p.id for p in scoped] if scoped
                          else list(_plugins.domain_ids())),
        # declared=使用者明确声明；inferred=由作答反推（须人工确认）
        "domain_source": case.get("domain_source") or ("declared" if scoped else "full"),
        "scope_note": scope_note,
        # 检查覆盖面披露：本次实际生效的检查域与所依据的权威文件
        "check_coverage": {
            "plugin_stats": _plugins.coverage_stats(),
            "standards_covered": _plugins.standards_covered(),
        },
        "rcm": rcm,
        "walkthrough": walkthrough,
        "sampling": sampling,
        "defect_table": defects,
        "defect_summary": summary,
        "effectiveness_rating": rating,
        "effectiveness_basis": rating_basis,
        # 输入充分性：结论可信度的前置条件，报告须一并披露
        "input_sufficiency": sufficiency,
        "remediation_measures": measures,
        "verification": verification,
        "policy_alerts": policy_alerts,
        "reconciliation": {
            "results": recon_results,
            "linked_defect_count": recon_linked,
            # 自动关联是便利性推断，必须写明，不能让人以为引擎"认定"了因果
            "note": ("对账差异由确定性解析得出，仅作为证据使用；与缺陷的关联为"
                     "按资产类别自动匹配，须人工确认。对账有差异 ≠ 内控缺陷。"),
        },
        "evidence_registry": build_evidence_registry(case),
    }
    if not case.get("has_existing_system", True):
        result["ic_system_doc"] = build_ic_system(case)
    # W4-A 前置：安全层（门3/门4/门5）要求先有合法 specialist_result 信封，
    # 否则 gate_output 会因"缺 output_type"判 SCHEMA 失败、policy 也报"输出类型缺失"。
    # 引擎结果原本没有信封字段，所以必须"先补信封 → 再进安全层 → 最后重算审计"。
    from src.guardrails.schema_audit import attach_audit
    result = attach_audit(result)
    # W4-A：确定性引擎出口同样过门 4（Critic）+ 门 5（封印）。
    # 引擎没有 use_llm，但不影响 Critic 的规则复核与封印。
    try:
        from src.guardrails.policy import (redline_checks_payload, screen,
                                           with_guardrails)
        from src.safety.gate import GatePolicy, gate_output
        gate = gate_output(result, schema_name="specialist_result",
                           policy=GatePolicy(fail_mode="annotate"),
                           items_key="defect_table", use_llm=False)
        result = gate.payload or result
        with_guardrails(result)
        rep = screen(result)
        gr = result.setdefault("guardrails", {})
        gr["redline_checks"] = redline_checks_payload(result)
        gr["gate"] = {"passed": gate.passed,
                      "blocked_by": list(gate.blocked_by),
                      "schema_ok": gate.schema_ok,
                      "sealed": gate.sealed}
        gr["policy"] = {"passed": rep.get("passed"),
                        "blocking": list(rep.get("blocking") or [])}
    except Exception as e:  # 安全层故障不得拖垮结论，但必须留痕
        logger.warning("安全层（门4/门5）接线失败，降级为未封印输出：%s", e)
    # W3-A：确定性引擎出口同样要交出合法 specialist_result 信封 + Schema 审计。
    # 引擎此前完全没有信封字段（输出类型/版本/状态/摘要/文档都缺），
    # 下游无法用契约校验它，只能靠字段名硬编码读取。
    result = attach_audit(result)
    # W4-A：guardrails 三模块的契约披露（有 case 才能判最小信息集是否齐全）。
    try:
        from src.guardrails.apply import attach_safety_meta
        result = attach_safety_meta(result, case)
    except Exception as e:
        logger.warning("guardrails 披露接入失败：%s", e)
    return result
