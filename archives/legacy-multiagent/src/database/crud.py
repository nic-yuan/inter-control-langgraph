"""
CRUD 操作封装
简化版 - 配合单表JSON存储
"""
from typing import List, Optional, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy import desc
from .models import CheckReport


class CRUDOperations:
    """
    数据库 CRUD 操作类
    """

    @staticmethod
    def create_check_report(
        session: Session,
        check_id: str,
        business_mode: str,
        business_type: str,
        created_by: str = 'system',
        **kwargs
    ) -> CheckReport:
        """
        创建检查报告
        """
        report = CheckReport(
            id=check_id,
            business_mode=business_mode,
            business_type=business_type,
            created_by=created_by,
            **kwargs
        )
        session.add(report)
        session.flush()
        return report

    @staticmethod
    def get_report(session: Session, report_id: str) -> Optional[CheckReport]:
        """
        根据 report id 获取检查报告
        """
        return session.query(CheckReport).filter(CheckReport.id == report_id).first()

    @staticmethod
    def list_check_reports(
        session: Session,
        business_mode: Optional[str] = None,
        business_type: Optional[str] = None,
        status: Optional[str] = None,
        user_id: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[CheckReport]:
        """
        获取检查报告列表
        """
        query = session.query(CheckReport)

        if business_mode:
            query = query.filter(CheckReport.business_mode == business_mode)
        if business_type:
            query = query.filter(CheckReport.business_type == business_type)
        if status:
            query = query.filter(CheckReport.status == status)
        if user_id:
            query = query.filter(CheckReport.created_by == user_id)

        query = query.order_by(desc(CheckReport.created_at))
        return query.offset(offset).limit(limit).all()

    @staticmethod
    def update_check_report(
        session: Session,
        report_id: str,
        **kwargs
    ) -> Optional[CheckReport]:
        """
        更新检查报告
        """
        report = CRUDOperations.get_report(session, report_id)
        if report:
            for key, value in kwargs.items():
                if hasattr(report, key):
                    setattr(report, key, value)
        return report

    @staticmethod
    def save_workflow_result(
        session: Session,
        report_id: str,
        workflow_result: Dict[str, Any]
    ) -> CheckReport:
        """
        保存 LangGraph 工作流结果到数据库
        """
        report = CRUDOperations.get_report(session, report_id)

        if not report:
            business_type = workflow_result.get('business_type', '')
            business_mode = workflow_result.get('business_mode', 'default')
            report = CRUDOperations.create_check_report(
                session,
                check_id=report_id,
                business_mode=business_mode,
                business_type=business_type
            )

        # 保存清单
        report.interview_checklist = workflow_result.get('interview_checklist', [])
        report.document_checklist = workflow_result.get('document_checklist', [])

        # 保存访谈记录
        interview_records = workflow_result.get('interview_records', {})
        if isinstance(interview_records, dict):
            records_list = []
            for question, answer in interview_records.items():
                records_list.append({
                    'question': question,
                    'answer': answer,
                    'respondent': '用户'
                })
            report.interview_records = records_list
        elif isinstance(interview_records, list):
            report.interview_records = interview_records

        # 保存文件摘要
        collected_documents = workflow_result.get('collected_documents', {})
        if isinstance(collected_documents, dict):
            docs_list = []
            for doc_name, doc_summary in collected_documents.items():
                docs_list.append({
                    'document': doc_name,
                    'summary': doc_summary
                })
            report.document_summaries = docs_list
        elif isinstance(collected_documents, list):
            report.document_summaries = collected_documents

        # 保存风险评估
        risk_assessment = workflow_result.get('risk_assessment')
        if risk_assessment:
            report.risk_level = risk_assessment.get('risk_level')
            report.risk_probability = risk_assessment.get('probability')
            report.risk_exposure = risk_assessment.get('exposure')
            report.risk_details = risk_assessment.get('details', [])

        # 保存整改措施
        report.rectification_measures = workflow_result.get('rectification_measures', [])
        report.rectification_timeline = workflow_result.get('rectification_timeline', '')
        report.rectification_priority = workflow_result.get('rectification_priority', '')
        report.rectification_status = workflow_result.get('rectification_status', '待整改')

        # 保存最终报告
        report.final_report = workflow_result.get('final_report', '')

        # 保存检查策略
        report.check_strategy = workflow_result.get('check_strategy', 'standard')

        # 保存整改跟踪
        rectification_tracking = workflow_result.get('rectification_tracking')
        if rectification_tracking is not None:
            report.rectification_tracking = rectification_tracking

        # 保存 Review 审核结果
        review_result = workflow_result.get('review_result')
        if review_result is not None:
            report.review_result = review_result
        report.needs_revision = workflow_result.get('needs_revision', False)
        report.revision_count = workflow_result.get('revision_count', 0)

        # 更新状态
        report.status = 'completed'

        return report

    @staticmethod
    def delete_check_report(session: Session, report_id: str) -> bool:
        """
        删除检查报告
        """
        report = CRUDOperations.get_report(session, report_id)
        if report:
            session.delete(report)
            return True
        return False
