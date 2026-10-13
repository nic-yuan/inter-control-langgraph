"""护栏规则集（W2）——把版本 C 的三条红线、版本 D 的拒绝/拿不准清单从文档约定改为可执行代码。

模块构成：
  - schemas.py   : schemas/ 目录加载、$ref 内联展开、draft-07 校验
  - redlines.py  : R1 禁止编造 / R2 禁止低信息高置信 / R3 禁止包装不确定
  - contracts.py : insufficient / partial 契约构造器 + 不变量校验 + 最小信息集
  - refusal.py   : 版本 D 项目问答 Q1 拒绝清单（6条）+ Q2 拿不准清单（5条）
  - policy.py    : 统一入口 screen() —— Schema 校验 + 红线检查合并报告
"""
from .schemas import (
    SCHEMA_DIR,
    list_schemas,
    load_schema,
    validate_output,
    validate_and_raise,
)
from .redlines import (
    R1, R2, R3, REDLINES,
    CERTAINTY_MARKERS, UNCERTAINTY_MARKERS,
    LOW_INFO_CONFIDENCE_CEILING, MIN_COVERAGE_RATIO, LOW_CONFIDENCE,
    Finding, RedlineReport,
    check_r1, check_r2, check_r3, check_redlines,
)
from .contracts import (
    SCHEMA_VERSION,
    SKIPPED_REASONS, MINIMAL_INFO_SETS, ASK_TEMPLATES,
    missing_fields, insufficient, partial, validate_contract,
)
from .refusal import (
    REFUSAL_RULES, UNCERTAINTY_RULES, DOMAIN_KEYWORDS,
    Rule, domain_hits,
    detect_refusal, detect_uncertainty, screen_input,
)
from .policy import (
    GUARDRAILS_STATEMENT,
    screen, redline_checks_payload, with_guardrails,
)

__all__ = [
    # schemas
    "SCHEMA_DIR", "list_schemas", "load_schema", "validate_output", "validate_and_raise",
    # redlines
    "R1", "R2", "R3", "REDLINES",
    "CERTAINTY_MARKERS", "UNCERTAINTY_MARKERS",
    "LOW_INFO_CONFIDENCE_CEILING", "MIN_COVERAGE_RATIO", "LOW_CONFIDENCE",
    "Finding", "RedlineReport",
    "check_r1", "check_r2", "check_r3", "check_redlines",
    # contracts
    "SCHEMA_VERSION", "SKIPPED_REASONS", "MINIMAL_INFO_SETS", "ASK_TEMPLATES",
    "missing_fields", "insufficient", "partial", "validate_contract",
    # refusal
    "REFUSAL_RULES", "UNCERTAINTY_RULES", "DOMAIN_KEYWORDS",
    "Rule", "domain_hits",
    "detect_refusal", "detect_uncertainty", "screen_input",
    # policy
    "GUARDRAILS_STATEMENT", "screen", "redline_checks_payload", "with_guardrails",
]
