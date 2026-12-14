"""
合规检查领域知识库

包含：
1. COSO内部控制框架（2013年版，含17项原则）
2. COSO企业风险管理框架（2017年版，含20项原则）
3. IIA 三线模型（2020年版）
4. 中国企业内部控制规范体系（7项法规）
5. 不相容职务分离矩阵 + 风险评估/控制活动指南
6. 缺陷认定标准 + 舞弊风险框架
7. 内控评价详细程序 + CSA 方法论
8. ISO 31000:2018 + ISO 37301:2021
9. 内控手册编写模板
10. 业务专项内控指南 + 风险条款库 + 行业法规库
11. SOX 404 财务报告内部控制（ICFR）评估框架
12. IT 通用控制（ITGC）四大领域 + COBIT 2019
13. 反舞弊专项审计框架（50条红旗信号 + ACFE分类树 + 调查程序）
14. 内控访谈作业指导（访谈定位/准备/按对象关注点/提问技术/记录规范/误区）

知识检索：KnowledgeRetriever 按类别+标签精准提取 / 按工作流步骤映射
"""

from .base import (
    COSO_FRAMEWORK,
    COSO_ERM_2017,
    IIA_THREE_LINES_MODEL,
    CHINESE_IC_FRAMEWORK,
    RISK_ASSESSMENT_GUIDE,
    CONTROL_ACTIVITIES_GUIDE,
    SOD_CONFLICT_MATRIX,
    DEFECT_GRADING_KNOWLEDGE,
    FRAUD_RISK_FRAMEWORK,
    ICA_EVALUATION_PROCEDURES,
    CSA_METHODOLOGY,
    ISO_31000_FRAMEWORK,
    ISO_37301_FRAMEWORK,
    IC_MANUAL_TEMPLATE,
    SOX_404_FRAMEWORK,
    ITGC_FRAMEWORK,
    ANTI_FRAUD_PROGRAM,
    BUSINESS_SPECIFIC_GUIDE,
    RISK_CLAUSE_LIBRARY,
    INDUSTRY_REGULATION_LIBRARY,
    KnowledgeRetriever,
    get_knowledge_for_business_type,
    get_coso_checklist_guide,
    get_risk_assessment_guide,
    get_control_activities_guide,
    get_defect_grading_knowledge,
    get_interview_technique_guide,
    INTERVIEW_TECHNIQUE_GUIDE,
    get_risk_clauses_for_business_type,
    get_regulations_for_business_type,
    # W1 合并：制度库（19 份）及其简报
    CN_SOE_REGULATIONS,
    CN_LISTED_REGULATIONS,
    CN_BASE_REGULATIONS,
    list_regulations,
    get_regulation,
    search_regulations,
    search_regulations_fulltext,
    regulations_for_profile,
)
from .crossborder import (
    is_crossborder,
    get_crossborder_system_intro,
    get_crossborder_knowledge,
    get_crossborder_risk_clauses,
    get_crossborder_regulations,
    CROSSBORDER_TYPES,
)
from .industries import (
    is_logistics,
    LOGISTICS_TYPES,
    get_industry_layer,
)

__all__ = [
    # 框架与模型
    'COSO_FRAMEWORK',
    'COSO_ERM_2017',
    'IIA_THREE_LINES_MODEL',
    'CHINESE_IC_FRAMEWORK',
    # 指南与标准
    'RISK_ASSESSMENT_GUIDE',
    'CONTROL_ACTIVITIES_GUIDE',
    'SOD_CONFLICT_MATRIX',
    'DEFECT_GRADING_KNOWLEDGE',
    'FRAUD_RISK_FRAMEWORK',
    'ICA_EVALUATION_PROCEDURES',
    'CSA_METHODOLOGY',
    'ISO_31000_FRAMEWORK',
    'ISO_37301_FRAMEWORK',
    'IC_MANUAL_TEMPLATE',
    # 专项框架
    'SOX_404_FRAMEWORK',
    'ITGC_FRAMEWORK',
    'ANTI_FRAUD_PROGRAM',
    # 专项库
    'BUSINESS_SPECIFIC_GUIDE',
    'RISK_CLAUSE_LIBRARY',
    'INDUSTRY_REGULATION_LIBRARY',
    # 检索器
    'KnowledgeRetriever',
    # 查询函数
    'get_knowledge_for_business_type',
    'get_coso_checklist_guide',
    'get_risk_assessment_guide',
    'get_control_activities_guide',
    'get_defect_grading_knowledge',
    'get_interview_technique_guide',
    'INTERVIEW_TECHNIQUE_GUIDE',
    'get_risk_clauses_for_business_type',
    'get_regulations_for_business_type',
    # 制度库（W1 合并）
    'CN_SOE_REGULATIONS',
    'CN_LISTED_REGULATIONS',
    'CN_BASE_REGULATIONS',
    'list_regulations',
    'get_regulation',
    'search_regulations',
    'search_regulations_fulltext',
    'regulations_for_profile',
    # 行业层
    'is_crossborder',
    'get_crossborder_system_intro',
    'get_crossborder_knowledge',
    'get_crossborder_risk_clauses',
    'get_crossborder_regulations',
    'CROSSBORDER_TYPES',
    'is_logistics',
    'LOGISTICS_TYPES',
    'get_industry_layer',
]
