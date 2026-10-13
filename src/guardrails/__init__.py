"""护栏规则集（W2）——把版本 C 的三条红线从 prompt 自律改为可执行代码。

当前已完成：
  - schemas.py   : schemas/ 目录加载、$ref 内联展开、draft-07 校验
  - redlines.py  : R1 禁止编造 / R2 禁止低信息高置信 / R3 禁止包装不确定

待补（下次续做）：
  - contracts.py : insufficient / partial 契约构造器 + 不变量校验
  - refusal.py   : 版本 D 项目问答 Q1 拒绝清单（6条）+ Q2 拿不准清单（5条）→ 匹配函数
  - policy.py    : 统一入口 screen(payload) → Schema 校验 + 红线检查合并报告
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

__all__ = [
    "SCHEMA_DIR", "list_schemas", "load_schema", "validate_output", "validate_and_raise",
    "R1", "R2", "R3", "REDLINES",
    "CERTAINTY_MARKERS", "UNCERTAINTY_MARKERS",
    "LOW_INFO_CONFIDENCE_CEILING", "MIN_COVERAGE_RATIO", "LOW_CONFIDENCE",
    "Finding", "RedlineReport",
    "check_r1", "check_r2", "check_r3", "check_redlines",
]
