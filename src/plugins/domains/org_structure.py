"""
组织架构域 —— 《企业内部控制应用指引第1号——组织架构》

组织架构是内部控制的"顶层设计"。治理结构（董事会/监事会/经理层）、
"三重一大"集体决策、权责分配与授权体系任一环节缺失，都会使下游业务
层面的控制活动失去依托，因此本域全部按关键控制对待。
"""

from ..spec import Plugin, Rule

_P_MAJOR = (
    "制定《三重一大决策制度实施办法》：明确重大决策/重要人事/重大项目/大额资金的具体标准、"
    "集体决策程序与会议纪要留痕要求；未经集体决策的事项不得进入执行环节",
    "董事会办公室 / 总经理办公室", 30,
    "确保重大事项经集体决策，防止个人或少数人专断",
)
_P_BOARD = (
    "建立董事会（或审计委员会）年度内控有效性评估机制：每年至少一次听取内控评价报告，"
    "对重大缺陷整改情况进行跟踪并留存决议",
    "董事会 / 审计委员会", 60,
    "确保治理层对内控有效性履行监督责任",
)
_P_AUTHORITY = (
    "编制《授权审批权限指引表》：按事项类型与金额分层设定审批权限、越权处理与例外补批程序，"
    "并在 OA/ERP 中固化",
    "总经理办公室 / 财务部", 30,
    "确保各项经济业务在授权范围内审批",
)
_P_JOB = (
    "书面化部门职责与岗位职责，编制《不相容职务清单》并逐岗确认；岗位调整时同步更新",
    "人力资源部 / 内控归口部门", 30,
    "确保权责分配清晰、不相容职务可识别",
)
_P_IA = (
    "设立独立于财务与业务的内部审计机构，直接向董事会/审计委员会报告；"
    "未设专职内审的，应指定独立人员并明确汇报线",
    "董事会 / 审计委员会", 60,
    "确保内部监督的独立性与权威性",
)

PLUGIN = Plugin(
    id="org_structure",
    name="组织架构与治理（应用指引第1号）",
    version="1.0.0",
    description="治理结构、三重一大集体决策、授权审批体系与内部监督独立性。",
    scope_keywords=("集团", "子公司", "国企", "央企", "国有", "上市", "股份", "控股"),
    rules=(
        Rule(
            key="major_decision_collective", area="组织架构",
            question="重大决策、重要人事任免、重大项目安排和大额资金运作（三重一大）是否经集体决策？",
            description="“三重一大”事项未实行集体决策或联签，重大事项可能由个人或少数人决定",
            coso_element="控制环境",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=300, basis_hint="应用指引第1号——组织架构",
            remediation=_P_MAJOR, frequency="每次重大事项", responsible="董事会/总办会",
            standard_ref="应用指引第1号——组织架构",
        ),
        Rule(
            key="board_ic_oversight", area="组织架构",
            question="董事会或审计委员会是否每年对内控有效性进行评估并跟踪重大缺陷整改？",
            description="治理层未对内控有效性开展年度评估与缺陷整改跟踪，内部监督缺乏权威性",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第1号——组织架构",
            remediation=_P_BOARD, frequency="年度", responsible="董事会/审计委员会",
            standard_ref="应用指引第1号——组织架构",
        ),
        Rule(
            key="authority_matrix", area="组织架构",
            question="是否编制并执行《授权审批权限指引表》（按事项与金额分层授权）？",
            description="未建立授权审批权限体系，业务审批缺乏明确权限边界与越权处理规则",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第1号——组织架构",
            remediation=_P_AUTHORITY, frequency="每笔审批", responsible="总办会/财务部",
            standard_ref="应用指引第1号——组织架构",
        ),
        Rule(
            key="job_responsibility_doc", area="组织架构",
            question="部门职责、岗位职责与不相容职务清单是否书面化并定期更新？",
            description="权责分配未书面化，不相容职务无法识别与分离，职责边界不清",
            coso_element="控制环境",
            signals={"absence_of_control": True},
            loss_hint=100, basis_hint="应用指引第1号——组织架构",
            remediation=_P_JOB, frequency="年度评审", responsible="人力资源部",
            standard_ref="应用指引第1号——组织架构",
        ),
        Rule(
            key="internal_audit_independence", area="内部监督",
            question="是否设立独立于财务与业务的内部审计机构（或独立人员）？",
            description="内部审计缺乏独立性，无法对内部控制有效性实施客观监督",
            coso_element="监控",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第1号——组织架构",
            remediation=_P_IA, frequency="年度审计计划", responsible="董事会/审计委员会",
            standard_ref="应用指引第1号——组织架构",
        ),
    ),
)
