from typing import TypedDict, List, Dict, Optional, Any
from enum import Enum


class RiskLevel(str, Enum):
    LOW = "低"
    MEDIUM = "中"
    HIGH = "高"


class BusinessMode(str, Enum):
    CAINIAO = "菜鸟"
    CAINIAO_STATION = "菜鸟驿站"
    TAOBAO_FLASH = "淘宝闪购"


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


__all__ = [
    'RiskLevel', 'BusinessMode', 'BusinessType',
    'ReportStatus', 'UserRole',
    'InterviewRecord', 'DocumentSummary',
    'RiskAssessment', 'RectificationMeasure', 'CheckResult',
    'StateTransitionError', 'StateValidator', 'ApprovalRecord',
    'ComplianceCheckState',
]
