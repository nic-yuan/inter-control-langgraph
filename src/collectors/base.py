"""
信息收集器基类 - 定义接口规范
"""
from abc import ABC, abstractmethod
from typing import Dict, List


class BaseCollector(ABC):
    """
    信息收集器抽象基类
    """

    @abstractmethod
    def collect_interview(
        self,
        questions: List[str],
        **kwargs
    ) -> Dict[str, str]:
        """
        收集访谈记录

        Args:
            questions: 访谈问题列表
            **kwargs: 其他参数

        Returns:
            Dict[str, str]: {问题: 回答}
        """
        pass

    @abstractmethod
    def collect_documents(
        self,
        document_list: List[str],
        **kwargs
    ) -> Dict[str, str]:
        """
        收集文件摘要

        Args:
            document_list: 文件清单
            **kwargs: 其他参数

        Returns:
            Dict[str, str]: {文件名: 内容摘要}
        """
        pass

    def collect(
        self,
        questions: List[str],
        document_list: List[str],
        **kwargs
    ) -> Dict[str, Dict[str, str]]:
        """
        收集所有信息（访谈 + 文件）

        Args:
            questions: 访谈问题列表
            document_list: 文件清单
            **kwargs: 其他参数

        Returns:
            Dict: {
                'interview_records': {问题: 回答},
                'collected_documents': {文件名: 内容摘要}
            }
        """
        interview_records = self.collect_interview(questions, **kwargs)
        collected_documents = self.collect_documents(document_list, **kwargs)

        return {
            'interview_records': interview_records,
            'collected_documents': collected_documents
        }
