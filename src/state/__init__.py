from typing import TypedDict, List, Dict, Optional, Any
from enum import Enum


class RiskLevel(str, Enum):
    LOW = "低"
    MEDIUM = "中"
    HIGH = "高"


class BusinessMode(str, Enum):
    CAINIAO = "物流"
    CAINIAO_STATION = "社区驿站"
    TAOBAO_FLASH = "即时零售平台"


class BusinessType(str, Enum):
    PURCHASE = "采购管理"
    SUPPLIER = "供应商管理"
    SALES = "销售管理"
    MARKETING = "市场营销"
    WAREHOUSE = "仓储管理"
    LOGISTICS = "物流管理"
    CUSTOMER_SERVICE = "客服管理"
    EXPENSE = "费用管理"
    FUND = "资金管理"
    TAX = "税务合规"
    ASSET = "资产管理"
    RECRUITMENT = "招聘入职"
    COMPENSATION = "薪酬福利"
    RESIGNATION = "离职管理"
    ADMIN_PURCHASE = "行政采购"
    INFO_SECURITY = "信息安全"


class ReportStatus(str, Enum):
    DRAFT = "草稿"
    PENDING_B_REVIEW = "待B审核"
    B_REJECTED = "B驳回"
    PENDING_C_REVIEW = "待C审核"
    C_REJECTED = "C驳回"
    APPROVED = "已生效"


class UserRole(str, Enum):
    A = "A"
    B = "B"
    C = "C"


class InterviewRecord(TypedDict):
    question: str
    answer: str
    respondent: str
    interviewee: str
    timestamp: Optional[str]


class DocumentSummary(TypedDict):
    document: str
    summary: str


class RiskAssessment(TypedDict):
    risk_level: str
    probability: float
    exposure: str
    details: List[Any]


class RectificationMeasure(TypedDict):
    measure: str
    responsible: str
    deadline: Optional[str]
    status: str


class CheckResult(TypedDict):
    check_id: str
    business_mode: str
    business_type: str
    status: str
    interview_checklist: List[str]
    document_checklist: List[str]
    interview_records: List[Any]
    collected_documents: Dict[str, str]
    risk_assessment: Optional[Dict[str, Any]]
    rectification_measures: List[Any]
    final_report: Optional[str]
    created_by: str
    created_at: Optional[str]
    updated_at: Optional[str]


class StateTransitionError(Exception):
    pass


class StateValidator:
    ALLOWED_TRANSITIONS = {
        ReportStatus.DRAFT: [ReportStatus.PENDING_B_REVIEW],
        ReportStatus.PENDING_B_REVIEW: [ReportStatus.PENDING_C_REVIEW, ReportStatus.B_REJECTED],
        ReportStatus.B_REJECTED: [ReportStatus.DRAFT, ReportStatus.PENDING_B_REVIEW],
        ReportStatus.PENDING_C_REVIEW: [ReportStatus.APPROVED, ReportStatus.C_REJECTED],
        ReportStatus.C_REJECTED: [ReportStatus.DRAFT, ReportStatus.PENDING_B_REVIEW],
        ReportStatus.APPROVED: []
    }

    @classmethod
    def validate_transition(cls, current_status: ReportStatus, new_status: ReportStatus):
        if new_status not in cls.ALLOWED_TRANSITIONS.get(current_status, []):
            raise StateTransitionError(
                f"不允许从'{current_status.value}'转换到'{new_status.value}'"
            )

    @classmethod
    def can_transition(cls, current_status: ReportStatus, new_status: ReportStatus) -> bool:
        return new_status in cls.ALLOWED_TRANSITIONS.get(current_status, [])


class ApprovalRecord(TypedDict):
    report_id: str
    approver_role: str
    approver_id: str
    action: str
    comments: str
    timestamp: Optional[str]


class ComplianceCheckState(TypedDict):
    business_type: str
    check_id: str
    business_mode: str
    interview_checklist: List[str]
    document_checklist: List[str]
    interview_records: List[Dict[str, Any]]
    collected_documents: Dict[str, str]
    risk_assessment: Optional[Dict[str, Any]]
    rectification_measures: List[Any]
    rectification_status: str
    rectification_timeline: str
    rectification_priority: str
    final_report: Optional[str]
    rectification_tracking: Optional[List[Dict[str, Any]]]
    review_result: Optional[Dict[str, Any]]
    needs_revision: bool
    revision_count: int
    check_strategy: str
    key_areas: List[str]
    # ---- S0–S8 专项检查扩展字段 ----
    company: str
    has_existing_system: bool
    questionnaire: Dict[str, Any]
    platforms: List[str]
    markets: List[str]
    remediation_evidence: Dict[str, Any]
    as_of: Optional[str]
    applicable_standards: Optional[List[str]]
    scope_areas: Optional[List[str]]
    hitl: bool
    # W5-A：HITL 逐项决策记录（stage / items / comment / decided_at），
    # 供 _assemble 归档到 guardrails.hitl_decisions（specialist_result 顶层不允许任意字段）
    hitl_decisions: Optional[List[Dict[str, Any]]]
    use_llm: bool                            # LLM 总开关：False = 全链路零 LLM 调用（确定性可复现）
    evidence_skipped: Optional[List[str]]    # 证据链跳过记录（说明哪些材料未做 LLM 分析、为什么）
    scope: Optional[Dict[str, Any]]          # S0/S1 立项与范围
    findings: List[Dict[str, Any]]           # S2/S3 控制发现（证据→发现）
    findings_count: int
    rcm: Optional[List[Dict[str, Any]]]      # S3 风险控制矩阵 (RCM)
    walkthrough: Optional[List[Dict[str, Any]]]  # S3 穿行测试底稿
    sampling: Optional[List[Dict[str, Any]]]     # S3 抽样测试记录
    defect_table: Optional[List[Dict[str, Any]]]   # S4 缺陷认定
    defect_summary: Optional[Dict[str, Any]]
    effectiveness_rating: Optional[str]      # S7 内控有效性总体结论
    policy_alerts: Optional[List[Dict[str, Any]]]  # 政策雷达
    verification: Optional[Dict[str, Any]]   # S6 整改验证
    remediation_measures: List[Dict[str, Any]]  # S5 整改建议（与旧字段 rectification_measures 并存）
    ic_system_doc: Optional[Dict[str, str]]  # S8 从零建制度
    specialist_report: Optional[str]         # S7 专项检查报告
    management_response: Optional[str]       # S7 管理层回复/承诺函
    remediation_tracker: Optional[str]       # S7 整改跟踪台账
    # ---- 文件上传 + LLM 分析扩展字段 ----
    uploaded_files: Dict[str, str]           # {文件名: 文本内容}
    doc_analysis: Optional[Dict[str, Any]]   # LLM 文档分析结果
    interview_outline: Optional[Dict[str, Any]]  # LLM 生成的访谈提纲
    uploaded_interviews: List[Dict[str, Any]]    # 上传的访谈记录
    interview_analysis: Optional[Dict[str, Any]] # LLM 访谈分析结果
    llm_evidence: Optional[Dict[str, Any]]   # 综合控制证据（文档+访谈→findings 统一格式）
    # ---- 第一层基础信息字段 ----
    employee_count: str                      # 员工人数
    annual_revenue: str                      # 年营收
    main_business: str                       # 主营业务描述
    org_structure: str                       # 组织架构描述
    # ---- 行业标准输入资料（15 项，未提供的自动标记为"缺失"） ----
    input_materials: Dict[str, str]          # {材料key: 文字描述/内容}
    # ---- W7：检查范围与结论可信度 ----
    # 未声明的键会被图丢弃，导致同一输入在图链路与确定性引擎链路结论不一致
    check_domains: Optional[List[str]]       # 本次专项检查的业务域（插件 id），空=全部
    input_sufficiency: Optional[Dict[str, Any]]  # 输入充分性（结论可信度的前置条件）
    scope_note: Optional[str]                # 专项检查范围声明
    domain_source: Optional[str]            # declared=使用者声明 / inferred=由作答反推 / full=全量
    # 量化看板：健全度分/风险指数摘要 + 渲染后的 Markdown
    dashboard: Optional[Dict[str, Any]]
    dashboard_md: Optional[str]
    check_coverage: Optional[Dict[str, Any]]     # 检查覆盖面披露（生效插件 + 依据）
    questionnaire_coverage: Optional[Dict[str, Any]]  # 问卷覆盖率披露（识别项/未识别项）


__all__ = [
    'RiskLevel', 'BusinessMode', 'BusinessType',
    'ReportStatus', 'UserRole',
    'InterviewRecord', 'DocumentSummary',
    'RiskAssessment', 'RectificationMeasure', 'CheckResult',
    'StateTransitionError', 'StateValidator', 'ApprovalRecord',
    'ComplianceCheckState',
]
