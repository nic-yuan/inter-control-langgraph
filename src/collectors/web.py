#!/usr/bin/env python3
"""
Web 收集器 - 从数据库中读取用户在 Web 表单中填写的数据
"""

from typing import List
from src.collectors.base import BaseCollector
from src.state.models import InterviewRecord, DocumentSummary
from src.database import get_session
from src.database.crud import CRUDOperations


class WebCollector(BaseCollector):
    """
    Web 信息收集器

    从数据库中读取用户填写的访谈记录和文件摘要
    这个收集器不直接与用户交互，而是读取已保存到数据库的数据
    """

    def __init__(self, check_id: str):
        """
        初始化 Web 收集器

        Args:
            check_id: 检查记录的 ID（UUID格式）
        """
        self.check_id = check_id
        super().__init__()

    def collect_interview(self, questions: List[dict]) -> List[InterviewRecord]:
        """
        从数据库中读取访谈记录

        Args:
            questions: 访谈问题列表

        Returns:
            访谈记录列表
        """
        with get_session() as session:
            db_report = CRUDOperations.get_report(session, self.check_id)

            if db_report and db_report.interview_records:
                records = []
                for data in db_report.interview_records:
                    record = InterviewRecord(
                        question=data.get('question', ''),
                        answer=data.get('answer', ''),
                        interviewee=data.get('interviewee', '用户')
                    )
                    records.append(record)

                if len(records) == len(questions):
                    print(f"[INFO] 已从数据库读取 {len(records)} 条访谈记录")
                    return records

            print(f"[INFO] 等待用户在 Web 表单中填写访谈内容")
            return []

    def collect_documents(self, documents: List[dict]) -> List[DocumentSummary]:
        """
        从数据库中读取文件摘要

        Args:
            documents: 文件清单

        Returns:
            文件摘要列表
        """
        with get_session() as session:
            db_report = CRUDOperations.get_report(session, self.check_id)

            if db_report and db_report.document_summaries:
                summaries = []
                for data in db_report.document_summaries:
                    summary = DocumentSummary(
                        document=data.get('document', ''),
                        summary=data.get('summary', '')
                    )
                    summaries.append(summary)

                if len(summaries) == len(documents):
                    print(f"[INFO] 已从数据库读取 {len(summaries)} 条文件摘要")
                    return summaries

            print(f"[INFO] 等待用户在 Web 表单中填写文件摘要")
            return []
