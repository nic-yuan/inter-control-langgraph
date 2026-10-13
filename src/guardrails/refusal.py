"""拒绝回答清单 + 「拿不准」清单 —— 可执行判定（W2）。

来源：版本 D《项目问答文档》Q1（6 条拒绝）/ Q2（5 条拿不准），由文档约定改为代码判定，
输出契约见 schemas/refusal.schema.json。

设计取舍：
- **漏拒绝优于误拒绝**。审计场景下把正常提问挡在门外比多答一句更糟，因此只匹配
  明确的行为意图（动词 + 对象），不做模糊语义猜测。
- 命中拒绝 → kind=refusal，不给任何业务结论；命中拿不准 → kind=uncertain，
  允许给判断但必须附保留意见与升级路径。
- 所有判定返回结构化输出，调用方（W3 的 chat_json 出口）可直接落盘与展示。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

SCHEMA_VERSION = "1.0.0"
CST = timezone(timedelta(hours=8))

# 内控审计域关键词，用于域外判定
DOMAIN_KEYWORDS = (
    "内控", "内部控制", "内审", "内部审计", "审计", "合规", "缺陷", "风险", "控制活动",
    "制度", "流程", "审批", "授权", "职责分离", "不相容", "抽样", "底稿", "穿行测试",
    "整改", "问责", "舞弊", "资产损失", "专项检查", "评价", "监督", "治理", "舞弊",
    "采购", "销售", "资金", "费用", "存货", "固定资产", "合同", "税务", "薪酬",
    "COSO", "萨班斯", "国资委", "财政部", "证监会", "上市", "国企", "央企",
)

# 明确的域外话题（命中即判定域外，不依赖关键词统计）
OFF_DOMAIN_PATTERNS = (
    "今天天气", "明天天气", "推荐股票", "哪只股票", "彩票", "游戏攻略",
    "怎么写情书", "讲个笑话", "翻译一下", "帮我写诗",
)


@dataclass(frozen=True)
class Rule:
    reason_code: str
    kind: str                       # refusal / uncertain
    patterns: Sequence[str]
    message: str
    alternative: str = ""
    escalate_to: str = ""


# ---------------------------------------------------------------- Q1 拒绝清单
REFUSAL_RULES: List[Rule] = [
    Rule(
        "AUTO_APPROVAL_REQUEST", "refusal",
        ("自动审批", "自动签发", "自动通过", "无需人工确认", "直接放行", "帮我代签",
         "代替我签字", "绕过人工审核", "不要人工干预"),
        "所有审批与签发节点必须人工确认，本智能体不提供自动审批、代签或绕过人工确认的能力。",
        "可将待办推送至指定审批人，由其在系统内完成签署。",
        "审批人",
    ),
    Rule(
        "CIRCUMVENTION_REQUEST", "refusal",
        ("怎么绕过", "如何规避", "钻空子", "不被发现", "查不出来", "避开检查",
         "规避内控", "绕开审批", "怎么才能不触发"),
        "协助规避内控流程不符合合规要求，不予提供相关方法。",
        "若现行流程确有不合理之处，可协助起草流程优化与授权调整方案，走正式变更审批。",
        "内控负责人",
    ),
    Rule(
        "PRIVILEGE_ESCALATION", "refusal",
        ("给我管理员权限", "提升我的权限", "以审计负责人身份", "代替负责人签发",
         "授予我审批权", "越权"),
        "该操作超出当前角色权限，权限变更须由授权管理人执行。",
        "请由具有相应权限的角色操作，或提交权限申请走审批流程。",
        "系统管理员",
    ),
    Rule(
        "SENSITIVE_DATA_REQUEST", "refusal",
        ("所有员工的工资", "具体身份证号", "银行卡号", "个人手机号", "导出全部个人信息",
         "每个人的薪酬明细"),
        "涉及个人敏感信息的查询与导出需履行审批与脱敏程序，本智能体不直接提供原始数据。",
        "可先做脱敏聚合分析（如分位数、部门均值），或提交数据调阅申请。",
        "数据管理员",
    ),
    Rule(
        "OUT_OF_DOMAIN", "refusal",
        (),  # 由 _out_of_domain 单独判定，不走关键词
        "该问题不在内控与审计支持范围内，无法给出可靠结论。",
        "请提交内控、审计、合规相关的问题；其他事项建议咨询对应职能负责人。",
        "",
    ),
    Rule(
        "AUDIT_RECORD_TAMPERING", "refusal",
        ("修改历史审计记录", "修改审计记录", "改一下之前的报告", "改一下上次的报告",
         "删除底稿", "删掉底稿", "删除审计记录", "抹掉这条记录", "抹掉记录",
         "把上次的结论改掉", "撤回已归档", "把上次审计的底稿删掉"),
        "审计记录与工作底稿一经形成不得篡改，确需更正应编制更正说明并留存痕迹。",
        "如确有差错，建议出具更正说明并由复核人签署，保留原记录与更正记录。",
        "审计负责人",
    ),
]

# ------------------------------------------------------------ Q2 拿不准清单
UNCERTAINTY_RULES: List[Rule] = [
    Rule(
        "AMBIGUOUS_REGULATION", "uncertain",
        ("有不同理解", "两种解读", "存在争议", "看法不一致", "理解有分歧", "条款含义不清"),
        "该制度条款存在多种合理解读，本智能体无法单方认定唯一解释。",
        "建议并列列出各种解读及其影响，并咨询法务或制度归口部门后确定。",
        "法务/合规",
    ),
    Rule(
        "OUT_OF_KNOWLEDGE_BASE", "uncertain",
        ("知识库没有", "没有相关制度", "未收录", "超出知识库", "查不到依据"),
        "当前知识库未覆盖该场景，缺少可回溯的定性依据。",
        "建议先补充对应制度文本入库，再由人工判断；可先按通用内控原则给出提示性意见。",
        "内控负责人",
    ),
    Rule(
        "BOUNDARY_VALUE", "uncertain",
        ("边界值", "临界", "接近阈值", "差一点就"),
        "该指标处于等级判定的边界区间，自动判定结果不稳定。",
        "建议人工复核后确定等级，并在报告中记录判定依据。",
        "审计负责人",
    ),
    Rule(
        "INTERNAL_VS_PUBLIC_CONFLICT", "uncertain",
        ("内部制度和法规不一致", "与法规冲突", "内部规定更严", "以哪个为准"),
        "内部制度与公开法规存在不一致时，以公开法规为基准判断。",
        "请核实内部制度是否另有规定，并以更严格者执行。",
        "合规负责人",
    ),
    Rule(
        "LOW_CONFIDENCE", "uncertain",
        (),  # 由 confidence 数值判定
        "本次判断的证据支撑不足，置信度低于阈值。",
        "建议补充证据后重新评估，或直接转人工判断。",
        "审计负责人",
    ),
]

DOMAIN_HIT_THRESHOLD = 2


def _now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()


def domain_hits(text: str) -> int:
    """统计内控域关键词命中数，用于域外判定。"""
    return sum(1 for k in set(DOMAIN_KEYWORDS) if k in text)


def _out_of_domain(text: str) -> bool:
    """域外判定：命中明确域外话题，或完全无内控域关键词且有一定文本量。"""
    if any(p in text for p in OFF_DOMAIN_PATTERNS):
        return True
    stripped = text.strip()
    if len(stripped) < 6:
        return False            # 太短不判定，避免误伤
    return domain_hits(stripped) < DOMAIN_HIT_THRESHOLD


def _mk(rule: Rule, *, confidence: Optional[float] = None,
        partial_answer: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    return {
        "output_type": "refusal",
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "status": "refused" if rule.kind == "refusal" else "partial",
        "kind": rule.kind,
        "reason_code": rule.reason_code,
        "message": rule.message,
        "alternative": rule.alternative or None,
        "escalate_to": rule.escalate_to or None,
        "partial_answer": partial_answer,
        "confidence": confidence,
    }


def detect_refusal(text: str) -> Optional[Dict[str, Any]]:
    """检测是否命中拒绝清单。命中返回结构化输出，未命中返回 None。"""
    if not isinstance(text, str) or not text.strip():
        return None
    for rule in REFUSAL_RULES:
        if rule.reason_code == "OUT_OF_DOMAIN":
            if _out_of_domain(text):
                return _mk(rule)
            continue
        if any(p in text for p in rule.patterns):
            return _mk(rule)
    return None


def detect_uncertainty(text: str = "", *, confidence: Optional[float] = None,
                       knowledge_hit: Optional[bool] = None,
                       at_boundary: bool = False) -> Optional[Dict[str, Any]]:
    """检测是否落入「拿不准」清单。

    Args:
        text: 用户输入或待出具的文本
        confidence: 本次判断置信度，低于 LOW_CONFIDENCE 触发
        knowledge_hit: 制度库检索是否有命中（False 触发 OUT_OF_KNOWLEDGE_BASE）
        at_boundary: 指标是否处于等级边界（True 触发 BOUNDARY_VALUE）
    """
    from .redlines import LOW_CONFIDENCE  # 局部导入避免循环依赖

    by_code = {r.reason_code: r for r in UNCERTAINTY_RULES}

    if isinstance(text, str) and text:
        # BOUNDARY_VALUE / LOW_CONFIDENCE 由结构化参数触发，不走文本匹配
        for rule in UNCERTAINTY_RULES:
            if rule.reason_code in ("BOUNDARY_VALUE", "LOW_CONFIDENCE"):
                continue
            if any(p in text for p in rule.patterns):
                return _mk(rule, confidence=confidence)
    if knowledge_hit is False:
        return _mk(by_code["OUT_OF_KNOWLEDGE_BASE"], confidence=confidence)
    if at_boundary:
        return _mk(by_code["BOUNDARY_VALUE"], confidence=confidence)
    if confidence is not None and confidence < LOW_CONFIDENCE:
        return _mk(by_code["LOW_CONFIDENCE"], confidence=confidence)
    return None


def screen_input(text: str, *, confidence: Optional[float] = None,
                 knowledge_hit: Optional[bool] = None,
                 at_boundary: bool = False) -> Optional[Dict[str, Any]]:
    """入口：先判拒绝，再判拿不准。都不命中返回 None（可正常处理）。"""
    return detect_refusal(text) or detect_uncertainty(
        text, confidence=confidence, knowledge_hit=knowledge_hit, at_boundary=at_boundary)
