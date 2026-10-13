"""
内部控制缺陷分级引擎（S4 缺陷认定）

依据《企业内部控制评价指引》（2010）的缺陷分类与等级口径，提供确定性分级能力：
- 缺陷类型：设计缺陷 / 运行缺陷
- 缺陷等级：重大缺陷 / 重要缺陷 / 一般缺陷

说明：本引擎为"企业自评口径"的确定性实现，非监管法定阈值；最终以企业
内部控制评价制度及注册会计师审计结论为准。
"""

from typing import Dict, Any, Optional

# 重大缺陷定量参考阈值（万元），企业可在制度中自定
MAJOR_LOSS_THRESHOLD = 500.0
IMPORTANT_LOSS_THRESHOLD = 100.0

# 常见风险领域 → 适用应用指引（用于缺陷认定"依据"字段）
BASIS_MAP = {
    "采购": "应用指引第 7 号——采购业务",
    "供应商": "应用指引第 7 号——采购业务",
    "销售": "应用指引第 9 号——销售业务",
    "客户": "应用指引第 9 号——销售业务",
    "信用": "应用指引第 9 号——销售业务",
    "资金": "应用指引第 6 号——资金活动",
    "收款": "应用指引第 9 号——销售业务",
    "付款": "应用指引第 6 号——资金活动",
    "存货": "应用指引第 8 号——资产管理",
    "仓储": "应用指引第 8 号——资产管理",
    "资产": "应用指引第 8 号——资产管理",
    "物流": "应用指引第 8 号——资产管理 / 第 9 号——销售业务",
    "运输": "应用指引第 8 号——资产管理",
    "合同": "应用指引第 16 号——合同管理",
    "关务": "跨境税务（VAT/关税）相关法规",
    "VAT": "跨境税务（VAT/关税）相关法规",
    "关税": "跨境税务（VAT/关税）相关法规",
    "认证": "跨境产品认证（CE/FCC/UKCA）相关法规",
    "CE": "跨境产品认证（CE/FCC/UKCA）相关法规",
    "FCC": "跨境产品认证（CE/FCC/UKCA）相关法规",
    "知识产权": "应用指引第 16 号——合同管理 / 平台知识产权规则",
    "平台": "平台合规规则（Temu/TikTok 等）",
    "信息": "应用指引第 17 号——内部信息传递",
    "系统": "应用指引第 18 号——信息系统",
    "人事": "应用指引第 3 号——人力资源",
    "合规": "企业内部控制基本规范",
    # W1 新增：合并制度库后的监管依据
    "国有资产": "国资委令第37号——中央企业违规经营投资责任追究实施办法（试行）",
    "国资": "国资委令第37号——中央企业违规经营投资责任追究实施办法（试行）",
    "违规经营": "国资委令第37号——中央企业违规经营投资责任追究实施办法（试行）",
    "责任追究": "国资委令第37号——中央企业违规经营投资责任追究实施办法（试行）",
    "内部审计": "国资发监督规〔2020〕60号——深化中央企业内部审计监督工作的实施意见",
    "审计监督": "国资发监督规〔2020〕60号——深化中央企业内部审计监督工作的实施意见",
    "内部控制评价": "企业内部控制评价指引（财会〔2010〕11号）",
    "评价报告": "财会〔2023〕30号——强化上市公司及拟上市企业内部控制建设、推进内控评价和审计",
    "信息披露": "财会〔2023〕30号——强化上市公司及拟上市企业内部控制建设、推进内控评价和审计",
    "拟上市": "财会〔2023〕30号——强化上市公司及拟上市企业内部控制建设、推进内控评价和审计",
    "资产损失": "国家税务总局公告2011年第25号——企业资产损失所得税税前扣除管理办法",
}


def basis_for(text: str) -> str:
    """根据风险描述文本匹配最贴近的适用指引作为依据。

    采用"最长关键词优先"：避免泛化词（如"资产"）抢先命中而掩盖更具体的
    监管口径（如"资产损失""国有资产"）。确定性实现，不依赖 LLM。
    """
    text = text or ""
    for key in sorted(BASIS_MAP, key=lambda k: (-len(k), list(BASIS_MAP).index(k))):
        if key in text:
            return BASIS_MAP[key]
    return "企业内部控制基本规范"


def grade_defect(
    description: str,
    *,
    coso_element: str = "",
    signals: Optional[Dict[str, Any]] = None,
    loss_amount: Optional[float] = None,
    basis: Optional[str] = None,
) -> Dict[str, Any]:
    """对单个风险点进行缺陷分级。

    signals 可包含（布尔/数值）：
      - absence_of_control: 控制缺失（无制度/无节点）
      - control_designed_not_run: 设计合理但未有效执行
      - management_override: 高管凌驾/舞弊
      - major_violation: 重大违规/停产/监管处罚
      - affects_financial_reporting: 影响财务报告重大错报
      - is_key_control: 属于关键控制
    loss_amount: 估计损失（万元）
    """
    s = signals or {}
    loss = loss_amount if loss_amount is not None else (s.get("loss_amount") or 0.0)

    # 缺陷类型
    if s.get("control_designed_not_run"):
        defect_type = "运行缺陷"
    elif s.get("absence_of_control") or s.get("control_missing"):
        defect_type = "设计缺陷"
    else:
        # 默认：无明确设计证据视为设计缺陷（缺失控制）
        defect_type = "设计缺陷" if (loss and loss >= IMPORTANT_LOSS_THRESHOLD) else "运行缺陷"

    # 缺陷等级
    if (
        s.get("management_override")
        or s.get("major_violation")
        or s.get("affects_financial_reporting")
        or loss >= MAJOR_LOSS_THRESHOLD
    ):
        severity = "重大缺陷"
    elif loss >= IMPORTANT_LOSS_THRESHOLD or s.get("is_key_control"):
        severity = "重要缺陷"
    else:
        severity = "一般缺陷"

    basis_text = basis or basis_for(description)

    # 生成认定理由
    reasons = []
    if s.get("absence_of_control"):
        reasons.append("控制设计缺失（缺少必要控制节点）")
    if s.get("control_designed_not_run"):
        reasons.append("控制设计合理但未有效执行")
    if s.get("management_override"):
        reasons.append("存在高管凌驾或舞弊风险")
    if s.get("major_violation"):
        reasons.append("可能导致重大违规或监管处罚")
    if s.get("affects_financial_reporting"):
        reasons.append("影响财务报告真实完整")
    if loss and loss > 0:
        reasons.append(f"估计损失约 {loss:.0f} 万元")
    reasoning = "；".join(reasons) if reasons else "综合风险特征判定"

    return {
        "defect_type": defect_type,
        "severity": severity,
        "coso_element": coso_element,
        "basis": basis_text,
        "reasoning": reasoning,
        "description": description,
    }


def summarize_defects(defects: list) -> Dict[str, int]:
    """统计各等级缺陷数量。"""
    summary = {"重大缺陷": 0, "重要缺陷": 0, "一般缺陷": 0}
    for d in defects:
        sev = d.get("severity")
        if sev in summary:
            summary[sev] += 1
    return summary
