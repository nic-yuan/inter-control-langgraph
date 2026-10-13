"""安全总闸 —— 把四道门串成一条强制链路。

W2 的护栏层是"出口校验"：调用方主动调 `screen()` 才生效。
本模块把它变成**强制**：接进 `deepseek_client.chat_json()` 之后，
任何经过 LLM 的结构化输出都会被自动校验，不通过就拿不到结果。

链路
----
    不可信输入 → [1 消毒] → [2 LLM 生成] → [3 Schema 强校验] → [4 Critic 复核] → [5 封印]

门 1/3/4/5 在 `use_llm=False` 时全部照常工作（纯规则，可离线复现），
门 2 才需要 LLM——这也是基座"确定性优先"原则的延续。

策略（fail_mode）
----------------
- `"raise"`：不通过直接抛 `SafetyGateError`。适用于批量流水线，宁可中断。
- `"annotate"`：不通过也在输出里标注并封印，由下游决定是否使用。适用于交互场景。
- `"warn"`：只记录日志，不阻断。仅用于灰度观察，不建议生产使用。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, Optional, Sequence

from . import sanitize
from .critic import review_output, CriticReport
from .resolver import seal, is_sealed
from ..guardrails.schemas import validate_output

logger = logging.getLogger(__name__)

__all__ = [
    "SafetyGateError", "GateResult", "GatePolicy",
    "sanitize_input", "gate_output", "guarded_json",
]


class SafetyGateError(RuntimeError):
    """安全总闸阻断。携带完整的门结论，便于定位是哪一道门拦下的。"""

    def __init__(self, message: str, result: "GateResult"):
        super().__init__(message)
        self.result = result


@dataclass
class GatePolicy:
    """总闸策略。"""
    # 输入侧
    sanitize_input_enabled: bool = True
    max_input_chars: int = sanitize.MAX_BLOCK_CHARS
    reject_on_injection: bool = False   # True=命中注入特征即抛错；False=仅标记后放行

    # 输出侧
    validate_schema: bool = True
    run_critic: bool = True
    seal_output: bool = True
    fail_mode: str = "annotate"        # raise / annotate / warn
    require_critic_approved: bool = False   # True=非 approved 一律按 fail_mode 处理

    def __post_init__(self) -> None:
        if self.fail_mode not in ("raise", "annotate", "warn"):
            raise ValueError(f"fail_mode 必须是 raise/annotate/warn，收到 {self.fail_mode!r}")


@dataclass
class GateResult:
    """总闸结论。"""
    passed: bool
    payload: Dict[str, Any]
    sanitization: Optional[Dict[str, Any]] = None
    schema_ok: Optional[bool] = None
    schema_errors: list = field(default_factory=list)
    critic: Optional[CriticReport] = None
    blocked_by: list = field(default_factory=list)
    sealed: bool = False

    def as_dict(self) -> Dict[str, Any]:
        return {
            "passed": self.passed,
            "schema_ok": self.schema_ok,
            "schema_errors": self.schema_errors[:10],
            "blocked_by": self.blocked_by,
            "sealed": self.sealed,
            "sanitization": self.sanitization,
            "critic": self.critic.as_dict() if self.critic else None,
        }


def sanitize_input(
    text: str,
    *,
    policy: Optional[GatePolicy] = None,
    tag: str = "INPUT",
) -> Any:
    """门 1：不可信输入消毒与结构隔离。返回 sanitize.SanitizeResult。"""
    pol = policy or GatePolicy()
    if not pol.sanitize_input_enabled:
        return sanitize.SanitizeResult(text=text or "", original_length=len(text or ""))
    res = sanitize.wrap_untrusted(text or "", tag=tag, max_chars=pol.max_input_chars)
    if res.suspicious:
        cats = sorted({h.category for h in res.hits})
        logger.warning("输入命中指令注入特征：%s，共 %d 处", ",".join(cats), len(res.hits))
        if pol.reject_on_injection:
            raise SafetyGateError(
                f"输入包含指令注入特征（{','.join(cats)}），已拒绝处理",
                GateResult(passed=False, payload={}, sanitization=res.as_dict(),
                           blocked_by=[f"INJECTION:{c}" for c in cats]),
            )
    return res


def _ensure_minimal_envelope(payload: Dict[str, Any]) -> Dict[str, Any]:
    """补齐由封印环节填充的字段，用于 Schema 校验时还原"最终交付形态"。

    只补契约要求但由封印填充的字段（guardrails.statement、limitations），
    不改动业务字段，保证校验反映真实合规性而非流程顺序。
    """
    from .resolver import GUARDRAILS_STATEMENT, DEFAULT_SCOPE_LIMITATIONS, DEFAULT_ACCURACY_LIMITATIONS

    probe = dict(payload or {})
    gr = probe.get("guardrails")
    gr = dict(gr) if isinstance(gr, dict) else {}
    gr.setdefault("statement", GUARDRAILS_STATEMENT)
    probe["guardrails"] = gr

    lim = probe.get("limitations")
    lim = dict(lim) if isinstance(lim, dict) else {}
    lim.setdefault("scope_limitations", list(DEFAULT_SCOPE_LIMITATIONS))
    lim.setdefault("accuracy_limitations", list(DEFAULT_ACCURACY_LIMITATIONS))
    probe["limitations"] = lim
    return probe


def gate_output(
    payload: Dict[str, Any],
    *,
    policy: Optional[GatePolicy] = None,
    schema_name: Optional[str] = None,
    confirmed_evidence_ids: Optional[Sequence[str]] = None,
    items_key: str = "defects",
    use_llm: bool = False,
    input_sanitization: Optional[Dict[str, Any]] = None,
) -> GateResult:
    """门 3-5：Schema 强校验 → Critic 复核 → 封印。"""
    pol = policy or GatePolicy()
    blocked: list = []

    # --- 门 3：Schema ---
    # 关键：契约把 guardrails / limitations 列为必填，而它们由门 5 封印时填充。
    # 若直接校验裸 payload，任何未封印输出都会报 SCHEMA 失败，
    # 与"真的不合规"无法区分。因此先补最小信封，再校验"最终交付形态"。
    schema_ok: Optional[bool] = None
    schema_errors: list = []
    if pol.validate_schema:
        probe = _ensure_minimal_envelope(payload)
        ok, errors = (validate_output(probe, schema_name) if schema_name
                      else validate_output(probe))
        schema_ok, schema_errors = ok, list(errors or [])
        if not ok:
            blocked.append("SCHEMA")

    # --- 门 4：Critic ---
    # 与门 3 同理：limitations 由封印填充，若在裸 payload 上复核，
    # 任何未封印输出都会因"缺少局限性说明"被判闸门失败，与真的没披露无法区分。
    critic: Optional[CriticReport] = None
    if pol.run_critic:
        critic = review_output(_ensure_minimal_envelope(payload),
                               confirmed_evidence_ids=confirmed_evidence_ids,
                               items_key=items_key)
        if critic.review_status in ("rejected", "escalate_to_human"):
            blocked.append(f"CRITIC:{critic.review_status}")
        elif pol.require_critic_approved and critic.review_status != "approved":
            blocked.append(f"CRITIC:{critic.review_status}")

    passed = not blocked

    # --- 门 5：封印（无论是否通过都要封，绝不放裸输出）---
    out = payload
    if pol.seal_output:
        out = seal(payload,
                   critic=critic.as_dict() if critic else None,
                   input_sanitized=input_sanitization,
                   use_llm=use_llm,
                   schema_name=schema_name,
                   validate=False)   # 已在门 3 校验过，避免重复

    result = GateResult(
        passed=passed,
        payload=out,
        sanitization=input_sanitization,
        schema_ok=schema_ok,
        schema_errors=schema_errors,
        critic=critic,
        blocked_by=blocked,
        sealed=is_sealed(out),
    )

    if not passed:
        msg = "安全总闸阻断：" + "、".join(blocked)
        if pol.fail_mode == "raise":
            raise SafetyGateError(msg, result)
        if pol.fail_mode == "warn":
            logger.warning("%s（warn 模式，未阻断）", msg)
        else:
            logger.warning("%s（annotate 模式，输出已标注并封印）", msg)

    return result


def guarded_json(
    call: Callable[[], Dict[str, Any]],
    *,
    policy: Optional[GatePolicy] = None,
    schema_name: Optional[str] = None,
    confirmed_evidence_ids: Optional[Sequence[str]] = None,
    items_key: str = "defects",
) -> Dict[str, Any]:
    """包住一次 LLM 结构化调用，出口强制过闸。

    用法::

        data = guarded_json(lambda: chat_json(messages), schema_name="specialist_report")

    只负责出口。入口消毒在 `deepseek_client.chat()` 里做（见 `chat()` 的 sanitize 参数）。
    """
    pol = policy or GatePolicy()
    raw = call()
    if not isinstance(raw, dict):
        raise SafetyGateError(
            f"LLM 输出不是 JSON 对象，收到 {type(raw).__name__}",
            GateResult(passed=False, payload={}, blocked_by=["NOT_AN_OBJECT"]),
        )
    res = gate_output(
        raw,
        policy=pol,
        schema_name=schema_name,
        confirmed_evidence_ids=confirmed_evidence_ids,
        items_key=items_key,
        use_llm=True,
    )
    return res.payload
