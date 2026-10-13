"""安全层（ARS：Reader 沙箱 / 职责分离 / Schema 双重校验 / Critic 复核 / 护栏声明）。

来源与改造
----------
模式内核来自版本 D `内控智能体-P0`（Reader / Critic / Resolver / Orchestrator 四子 Agent），
业务参数已整体替换为内控域：D 处理 GL 对账差异，此处处理内控缺陷与制度引用。

模块分工
--------
- `sanitize`  门 1：不可信输入消毒（注入检测 + 结构隔离 + 截断）
- `gate`      门 2-5 编排：Schema 强校验 → Critic 复核 → 封印
- `critic`    独立复核与评分（0-10，<4 打回，<3 或争议 >3 升人工）
- `resolver`  唯一可信输出：护栏声明 + 人工审批清单 + 审计追踪 + 局限性兜底

与 W2 `src/guardrails/` 的关系
------------------------------
`guardrails` 是**规则库**（红线判定、契约构造、拒绝清单），可被单独调用；
`safety` 是**执行链路**（把规则串成强制门并接到 LLM 出入口）。
两者不重复：safety 复用 guardrails 的判定结果，不重新实现。

确定性保证
----------
除 LLM 调用本身外，全部为纯规则实现，`use_llm=False` 时可离线复现。
"""

from . import sanitize
from . import citation_check
from .citation_check import (
    screen_text, extract_citations, render_warning, CitationScreen, Citation,
)
from .critic import (
    review_output, review_item, CriticReport, IntegrityGate, ItemReview,
    REJECT_BELOW, ESCALATE_BELOW, APPROVE_AT, MAX_DISPUTED_BEFORE_ESCALATION,
)
from .resolver import (
    seal, is_sealed, build_audit_trail, collect_human_approval_items,
    GUARDRAILS_STATEMENT, DEFAULT_SCOPE_LIMITATIONS, DEFAULT_ACCURACY_LIMITATIONS,
)
from .gate import (
    GatePolicy, GateResult, SafetyGateError,
    sanitize_input, gate_output, guarded_json,
)
from .sanitize import (
    detect_injection, sanitize_text, wrap_untrusted, truncate,
    scan_structure, InjectionHit, MAX_BLOCK_CHARS,
)

__all__ = [
    "sanitize",
    # critic
    "review_output", "review_item", "CriticReport", "IntegrityGate", "ItemReview",
    "REJECT_BELOW", "ESCALATE_BELOW", "APPROVE_AT", "MAX_DISPUTED_BEFORE_ESCALATION",
    # resolver
    "seal", "is_sealed", "build_audit_trail", "collect_human_approval_items",
    "GUARDRAILS_STATEMENT", "DEFAULT_SCOPE_LIMITATIONS", "DEFAULT_ACCURACY_LIMITATIONS",
    # gate
    "GatePolicy", "GateResult", "SafetyGateError",
    "sanitize_input", "gate_output", "guarded_json",
    # sanitize
    "detect_injection", "sanitize_text", "wrap_untrusted", "truncate",
    "scan_structure", "InjectionHit", "MAX_BLOCK_CHARS",
    # citation_check
    "citation_check", "screen_text", "extract_citations", "render_warning",
    "CitationScreen", "Citation",
]
