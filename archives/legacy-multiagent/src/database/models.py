"""
数据库 ORM 模型
简化版 - 全部用JSON存储，避免复杂关系
"""
import uuid
from sqlalchemy import Column, String, Text, Float, Integer, DateTime, JSON, Boolean
from sqlalchemy.ext.declarative import declarative_base
from datetime import datetime

Base = declarative_base()


class CheckReport(Base):
    """
    检查报告主表（单表存储，JSON字段存储复杂数据）
    """
    __tablename__ = 'check_reports'

    # 主键（UUID）
    id = Column(String(64), primary_key=True, default=lambda: str(uuid.uuid4()))

    # 基本信息
    business_mode = Column(String(32), nullable=False)  # 物流/社区驿站/即时零售平台
    business_type = Column(String(64), nullable=False)  # 采购管理等
    status = Column(String(32), default='draft')  # draft/checking/waiting/completed
    created_by = Column(String(128), default='system')  # 用户钉钉ID
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    # 检查清单（JSON数组）
    interview_checklist = Column(JSON, default=list)
    document_checklist = Column(JSON, default=list)

    # 收集的数据（JSON数组）
    interview_records = Column(JSON, default=list)
    document_summaries = Column(JSON, default=list)

    # 风险评估结果
    risk_level = Column(String(16))  # 低/中/高
    risk_probability = Column(Float)
    risk_exposure = Column(Text)
    risk_details = Column(JSON, default=list)

    # 整改措施（JSON数组）
    rectification_measures = Column(JSON, default=list)
    rectification_timeline = Column(Text)
    rectification_priority = Column(String(16))
    rectification_status = Column(String(32), default='待整改')

    # 最终报告
    final_report = Column(Text)

    # 检查策略与并行评估配置
    check_strategy = Column(String(32), default='standard')

    # Review 审核相关
    review_result = Column(JSON)
    needs_revision = Column(Boolean, default=False)
    revision_count = Column(Integer, default=0)

    # 整改跟踪计划
    rectification_tracking = Column(JSON)

    # 审批状态（可选，先预留）
    approval_status = Column(String(32))

    def to_dict(self):
        return {
            'id': self.id,
            'business_mode': self.business_mode,
            'business_type': self.business_type,
            'status': self.status,
            'created_by': self.created_by,
            'created_at': self.created_at.isoformat() if self.created_at else None,
            'updated_at': self.updated_at.isoformat() if self.updated_at else None,
            'interview_checklist': self.interview_checklist,
            'document_checklist': self.document_checklist,
            'interview_records': self.interview_records,
            'document_summaries': self.document_summaries,
            'risk_level': self.risk_level,
            'risk_probability': self.risk_probability,
            'risk_exposure': self.risk_exposure,
            'risk_details': self.risk_details,
            'rectification_measures': self.rectification_measures,
            'rectification_timeline': self.rectification_timeline,
            'rectification_priority': self.rectification_priority,
            'rectification_status': self.rectification_status,
            'final_report': self.final_report,
            'check_strategy': self.check_strategy,
            'review_result': self.review_result,
            'needs_revision': self.needs_revision,
            'revision_count': self.revision_count,
            'rectification_tracking': self.rectification_tracking,
            'approval_status': self.approval_status,
        }
