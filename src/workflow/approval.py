"""
三级审批流程模块

职责：
1. 管理报告状态流转
2. 控制角色权限
3. 记录审批历史

Status: 独立模块，待集成到 LangGraph
"""

import json
import uuid
from datetime import datetime
from typing import Dict, Any, Optional, List
from enum import Enum


class ReportStatus(Enum):
    """报告状态枚举"""
    DRAFT = "草稿"           # A正在创建/修改
    PENDING_B_REVIEW = "待B审核"  # 等待B审核
    B_REJECTED = "B驳回"       # B驳回
    PENDING_C_REVIEW = "待C审核"  # 等待C最终审批
    C_REJECTED = "C驳回"       # C驳回
    APPROVED = "已生效"        # C最终审批通过


class UserRole(Enum):
    """用户角色枚举"""
    A = "A"    # 执行者/发起人
    B = "B"    # 审核者
    C = "C"    # 最终审批者


class ApprovalWorkflow:
    """审批工作流"""
    
    def __init__(self):
        # 内存存储（后期可替换为数据库）
        self.reports = {}  # report_id -> report_data
        self.approval_history = []  # 审批历史记录
        self.users = {}  # user_id -> user_info
    
    def create_report(self, business_mode: str, business_type: str, 
                    created_by: str, created_by_role: str = "A") -> Dict[str, Any]:
        """
        创建新的检查报告
        
        Args:
            business_mode: 业务模式
            business_type: 业务类型
            created_by: 创建人ID
            created_by_role: 创建人角色
        
        Returns:
            报告基本信息
        """
        report_id = f"CHECK_{datetime.now().strftime('%Y%m%d')}_{uuid.uuid4().hex[:8].upper()}"
        
        report = {
            "report_id": report_id,
            "business_mode": business_mode,
            "business_type": business_type,
            "status": ReportStatus.DRAFT.value,
            "created_by": created_by,
            "created_by_role": created_by_role,
            "created_at": datetime.now().isoformat(),
            "updated_at": datetime.now().isoformat(),
            "content": None,  # 后续由LangGraph填充
            "risk_assessment": None,
            "rectification_measures": []
        }
        
        self.reports[report_id] = report
        
        return {
            "report_id": report_id,
            "status": report["status"]
        }
    
    def update_report_content(self, report_id: str, content: Dict[str, Any]) -> bool:
        """
        更新报告内容
        
        Args:
            report_id: 报告ID
            content: 报告内容
        
        Returns:
            是否成功
        """
        if report_id not in self.reports:
            return False
        
        report = self.reports[report_id]
        
        # 只有草稿状态才能更新
        if report["status"] != ReportStatus.DRAFT.value:
            return False
        
        report["content"] = content
        report["risk_assessment"] = content.get("risk_assessment")
        report["rectification_measures"] = content.get("rectification_measures", [])
        report["updated_at"] = datetime.now().isoformat()
        
        return True
    
    def submit_for_approval(self, report_id: str, submitter: str) -> Dict[str, Any]:
        """
        提交审批
        
        Args:
            report_id: 报告ID
            submitter: 提交人ID
        
        Returns:
            提交结果
        """
        if report_id not in self.reports:
            return {"success": False, "error": "报告不存在"}
        
        report = self.reports[report_id]
        
        # 只能由A提交
        if report["created_by"] != submitter:
            return {"success": False, "error": "只有报告创建者(A)才能提交审批"}
        
        # 只有草稿状态才能提交
        if report["status"] != ReportStatus.DRAFT.value:
            return {"success": False, "error": f"当前状态为'{report['status']}'，无法提交审批"}
        
        # 更新状态
        report["status"] = ReportStatus.PENDING_B_REVIEW.value
        report["updated_at"] = datetime.now().isoformat()
        
        # 记录审批历史
        self._add_history(report_id, "submit", submitter, "A", "提交审批")
        
        return {
            "success": True,
            "status": report["status"],
            "next_approver_role": "B"
        }
    
    def b_review(self, report_id: str, approver: str, action: str, 
                comments: str = None) -> Dict[str, Any]:
        """
        B审核
        
        Args:
            report_id: 报告ID
            approver: 审核人ID
            action: 操作（approve/reject）
            comments: 驳回原因
        
        Returns:
            审核结果
        """
        if report_id not in self.reports:
            return {"success": False, "error": "报告不存在"}
        
        report = self.reports[report_id]
        
        # 只能审核待B审核状态的报告
        if report["status"] != ReportStatus.PENDING_B_REVIEW.value:
            return {"success": False, "error": f"当前状态为'{report['status']}'，无需B审核"}
        
        if action == "approve":
            # B通过，进入C审核
            report["status"] = ReportStatus.PENDING_C_REVIEW.value
            report["updated_at"] = datetime.now().isoformat()
            
            self._add_history(report_id, "b_approve", approver, "B", "B审核通过")
            
            return {
                "success": True,
                "status": report["status"],
                "next_approver_role": "C"
            }
        
        elif action == "reject":
            # B驳回，退回A修改
            report["status"] = ReportStatus.B_REJECTED.value
            report["updated_at"] = datetime.now().isoformat()
            
            self._add_history(report_id, "b_reject", approver, "B", 
                            f"B驳回: {comments or '未说明原因'}")
            
            return {
                "success": True,
                "status": report["status"],
                "next_step": "退回A修改"
            }
        
        return {"success": False, "error": "未知操作"}
    
    def c_final_approval(self, report_id: str, approver: str, action: str,
                       comments: str = None) -> Dict[str, Any]:
        """
        C最终审批
        
        Args:
            report_id: 报告ID
            approver: 审批人ID
            action: 操作（approve/reject）
            comments: 驳回原因
        
        Returns:
            审批结果
        """
        if report_id not in self.reports:
            return {"success": False, "error": "报告不存在"}
        
        report = self.reports[report_id]
        
        # 只能审批待C审核状态的报告
        if report["status"] != ReportStatus.PENDING_C_REVIEW.value:
            return {"success": False, "error": f"当前状态为'{report['status']}'，无需C审批"}
        
        if action == "approve":
            # C批准，报告生效
            report["status"] = ReportStatus.APPROVED.value
            report["updated_at"] = datetime.now().isoformat()
            report["approved_at"] = datetime.now().isoformat()
            
            self._add_history(report_id, "c_approve", approver, "C", "C最终审批通过")
            
            return {
                "success": True,
                "status": report["status"],
                "message": "报告已通过最终审批，已生效"
            }
        
        elif action == "reject":
            # C驳回，退回A修改
            report["status"] = ReportStatus.C_REJECTED.value
            report["updated_at"] = datetime.now().isoformat()
            
            self._add_history(report_id, "c_reject", approver, "C",
                            f"C驳回: {comments or '未说明原因'}")
            
            return {
                "success": True,
                "status": report["status"],
                "next_step": "退回A修改"
            }
        
        return {"success": False, "error": "未知操作"}
    
    def get_report(self, report_id: str) -> Optional[Dict[str, Any]]:
        """获取报告信息"""
        return self.reports.get(report_id)
    
    def get_user_reports(self, user_id: str, role: str = None) -> List[Dict[str, Any]]:
        """获取用户相关的报告"""
        if role == "A":
            # A只能看到自己创建的报告
            return [r for r in self.reports.values() if r["created_by"] == user_id]
        elif role == "B":
            # B能看到待B审核的报告
            return [r for r in self.reports.values() 
                   if r["status"] == ReportStatus.PENDING_B_REVIEW.value]
        elif role == "C":
            # C能看到待C审核的报告
            return [r for r in self.reports.values()
                   if r["status"] == ReportStatus.PENDING_C_REVIEW.value]
        else:
            return list(self.reports.values())
    
    def get_pending_reports(self, role: str) -> List[Dict[str, Any]]:
        """获取待特定角色审核的报告"""
        if role == "B":
            return [r for r in self.reports.values()
                   if r["status"] == ReportStatus.PENDING_B_REVIEW.value]
        elif role == "C":
            return [r for r in self.reports.values()
                   if r["status"] == ReportStatus.PENDING_C_REVIEW.value]
        return []
    
    def _add_history(self, report_id: str, action: str, user_id: str,
                    user_role: str, comment: str):
        """添加审批历史记录"""
        history = {
            "report_id": report_id,
            "action": action,
            "user_id": user_id,
            "user_role": user_role,
            "comment": comment,
            "timestamp": datetime.now().isoformat()
        }
        self.approval_history.append(history)
    
    def get_history(self, report_id: str = None) -> List[Dict[str, Any]]:
        """获取审批历史"""
        if report_id:
            return [h for h in self.approval_history if h["report_id"] == report_id]
        return self.approval_history


# 全局审批工作流实例
_approval_workflow = None


def get_approval_workflow() -> ApprovalWorkflow:
    """获取审批工作流实例"""
    global _approval_workflow
    if _approval_workflow is None:
        _approval_workflow = ApprovalWorkflow()
    return _approval_workflow
