"""
内部信息传递域 —— 《企业内部控制应用指引第17号——内部信息传递》

信息不通，控制必失。本域关注：内部报告体系是否建立、重大/异常事项是否有
强制上报通道、信息是否分级保密、过程是否留痕可追溯。
"""

from ..spec import Plugin, Rule

_P_SYSTEM = (
    "建立内部报告体系：明确报告内容、频率、传递路径与时限，经营数据与重大事项按路径上报，"
    "管理层定期审阅并留痕",
    "总办会 / 信息化归口部门", 30,
    "确保经营管理信息及时、完整上传下达",
)
_P_ESCALATION = (
    "建立重大风险与异常事项强制上报通道：明确上报标准与时限，越级上报受保护，"
    "瞒报漏报纳入问责",
    "合规 / 内审 / 总办会", 20,
    "确保重大风险不被层级过滤而错失处置窗口",
)
_P_CONFIDENTIAL = (
    "建立信息分级与保密制度：划分公开/内部/秘密等级，设定访问范围与审批流程，"
    "签署保密协议并开展年度宣贯",
    "行政部 / 信息安全", 30,
    "防止敏感信息越权获取与外泄",
)
_P_RETENTION = (
    "建立档案与留痕管理：明确各类业务单据、审批记录、会议纪要的保存期限与责任人，"
    "电子留痕不可随意修改，修改须留审计轨迹",
    "行政部 / IT", 45,
    "确保经营过程可追溯、可审计",
)

PLUGIN = Plugin(
    id="internal_reporting",
    name="内部信息传递（应用指引第17号）",
    version="1.0.0",
    description="内部报告体系、重大事项强制上报、信息分级保密、档案与留痕管理。",
    scope_keywords=(),
    rules=(
        Rule(
            key="internal_report_system", area="内部信息传递",
            question="是否建立内部报告体系（内容、频率、路径、时限）并定期审阅？",
            description="未建立内部报告体系，经营管理信息上传下达不畅，决策缺乏依据",
            coso_element="信息与沟通",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=100, basis_hint="应用指引第17号——内部信息传递",
            remediation=_P_SYSTEM, frequency="月度/季度", responsible="总办会/信息化归口",
            standard_ref="应用指引第17号——内部信息传递",
        ),
        Rule(
            key="significant_info_escalation", area="内部信息传递",
            question="是否建立重大风险与异常事项的强制上报通道（含越级上报保护）？",
            description="重大风险与异常事项无强制上报通道，风险可能被层级过滤而错失处置窗口",
            coso_element="信息与沟通",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第17号——内部信息传递",
            remediation=_P_ESCALATION, frequency="即时", responsible="合规/内审/总办会",
            standard_ref="应用指引第17号——内部信息传递",
        ),
        Rule(
            key="information_confidentiality", area="内部信息传递",
            question="是否建立信息分级与保密制度并控制访问范围？",
            description="未建立信息分级与保密制度，敏感信息存在越权获取与外泄风险",
            coso_element="信息与沟通",
            signals={"absence_of_control": True},
            loss_hint=80, basis_hint="应用指引第17号——内部信息传递",
            remediation=_P_CONFIDENTIAL, frequency="持续/年度宣贯", responsible="行政部/信息安全",
            standard_ref="应用指引第17号——内部信息传递",
        ),
        Rule(
            key="document_retention_trace", area="内部信息传递",
            question="是否明确档案与电子留痕的保存期限、责任人与修改审计轨迹？",
            description="档案与留痕管理缺失，经营过程不可追溯，审计与追责缺乏证据支撑",
            coso_element="信息与沟通",
            signals={"absence_of_control": True},
            loss_hint=60, basis_hint="应用指引第17号——内部信息传递",
            remediation=_P_RETENTION, frequency="持续/年度归档", responsible="行政部/IT",
            standard_ref="应用指引第17号——内部信息传递",
        ),
    ),
)
