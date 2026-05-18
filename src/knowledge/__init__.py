"""
合规检查领域知识库

包含：
1. COSO内部控制框架（2013年版）
2. 中国企业内部控制规范体系
3. 各业务类型风险条款库（Risk Clause Library）
4. 各行业法规知识库（Industry Regulation Library）
"""

from .base import (
    COSO_FRAMEWORK,
    CHINESE_IC_FRAMEWORK,
    RISK_ASSESSMENT_GUIDE,
    CONTROL_ACTIVITIES_GUIDE,
    BUSINESS_SPECIFIC_GUIDE,
    RISK_CLAUSE_LIBRARY,
    INDUSTRY_REGULATION_LIBRARY,
    get_knowledge_for_business_type,
    get_coso_checklist_guide,
    get_risk_assessment_guide,
    get_control_activities_guide,
    get_risk_clauses_for_business_type,
    get_regulations_for_business_type,
)

__all__ = [
    'COSO_FRAMEWORK',
    'CHINESE_IC_FRAMEWORK',
    'RISK_ASSESSMENT_GUIDE',
    'CONTROL_ACTIVITIES_GUIDE',
    'BUSINESS_SPECIFIC_GUIDE',
    'RISK_CLAUSE_LIBRARY',
    'INDUSTRY_REGULATION_LIBRARY',
    'get_knowledge_for_business_type',
    'get_coso_checklist_guide',
    'get_risk_assessment_guide',
    'get_control_activities_guide',
    'get_risk_clauses_for_business_type',
    'get_regulations_for_business_type',
]
