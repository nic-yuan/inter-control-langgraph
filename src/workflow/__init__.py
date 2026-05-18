"""
工作流模块 - 审批流程

仅保留 A-B-C 三级审批流程（独立模块，待后续接入 LangGraph）
"""

from .approval import ApprovalWorkflow, get_approval_workflow

__all__ = [
    'ApprovalWorkflow',
    'get_approval_workflow',
]
