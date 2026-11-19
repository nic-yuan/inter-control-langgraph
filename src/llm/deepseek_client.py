"""
DeepSeek LLM 客户端（OpenAI 兼容接口）

提供：
- 通用 chat 调用
- 文档分析：从上传文件提取内控证据
- 访谈提纲生成：基于 COSO 五要素 + 公司信息生成针对性问题
- 访谈记录分析：将访谈回答映射为控制发现（findings）
- 控制证据综合提取：合并文档+访谈分析结果
"""

import os
import json
import time
from typing import Dict, List, Any, Optional, Tuple

from openai import OpenAI

from src.utils.logger import get_logger
from src.knowledge.defect_grading import LOSS_UNQUANTIFIED
# 审计是旁路：记录"哪个节点、多少字、哪个模型、耗时、成功与否"（2.1.0 · A3）
from .audit import audit_llm_call, llm_node

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# 客户端
# ---------------------------------------------------------------------------

# 优先使用 Meoo 内置百炼 AI 网关（部署环境自动注入 MEOO_PROJECT_API_KEY，用户无需自备 Key）
# 其次回退到自备 DeepSeek Key。两者均兼容 OpenAI SDK。
_MEOO_KEY = os.getenv("MEOO_PROJECT_API_KEY")
_MEOO_BASE = os.getenv("MEOO_AI_BASE_URL", "https://pre-api.meoo.host/meoo-ai/compatible-mode/v1")
_MEOO_MODEL = os.getenv("MEOO_AI_MODEL", "deepseek-v3.2")

_DS_API_KEY = os.getenv("DEEPSEEK_API_KEY", "")
_DS_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
_DS_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")

_client: Optional[OpenAI] = None
_using_meoo: bool = False


def _backend() -> Tuple[Optional[str], Optional[str], Optional[str], bool]:
    """返回 (api_key, base_url, default_model, is_meoo)。"""
    if _MEOO_KEY:
        return _MEOO_KEY, _MEOO_BASE, _MEOO_MODEL, True
    if _DS_API_KEY:
        return _DS_API_KEY, _DS_BASE_URL, _DS_MODEL, False
    return None, None, None, False


def _default_model() -> str:
    return _backend()[2] or "deepseek-v3.2"


def _get_client() -> OpenAI:
    global _client, _using_meoo
    if _client is None:
        key, base, _, is_meoo = _backend()
        if not key:
            raise RuntimeError(
                "未配置 LLM：缺少 MEOO_PROJECT_API_KEY 或 DEEPSEEK_API_KEY"
                "（如需启用 AI 解读，请在部署环境注入）。"
            )
        _client = OpenAI(api_key=key, base_url=base)
        _using_meoo = is_meoo
        logger.info("LLM 客户端就绪 (backend=%s, model=%s)",
                    "meoo-bailian" if is_meoo else "deepseek", _backend()[2])
    return _client


# 未指定严格契约时套用的默认出口契约（ARS 门 3 默认开启）
DEFAULT_GATE_SCHEMA = "llm_analysis"


def _prompt_chars(messages: List[Dict[str, str]]) -> int:
    """统计送入模型的提示词字符数（审计留痕用：衡量数据出境规模）。"""
    total = 0
    for m in messages or []:
        content = m.get("content", "") if isinstance(m, dict) else ""
        if isinstance(content, str):
            total += len(content)
        elif content:
            total += len(str(content))
    return total


def _elapsed_ms(started: float) -> int:
    return int(round((time.perf_counter() - started) * 1000))


def chat(
    messages: List[Dict[str, str]],
    *,
    temperature: float = 0.3,
    max_tokens: int = 4096,
    model: str = "",
    sanitize_user: bool = True,
    sanitize_tag: str = "INPUT",
) -> str:
    """通用对话，返回纯文本。

    Args:
        sanitize_user: 是否对 role=user 的消息做消毒与结构隔离（ARS 门 1）。
            **默认 True（W6：门 1 默认强制）**。安全默认应当"包裹"，
            确信内容为引擎自产（非外部输入）时才显式传 False 并注明理由；
            这样"忘记开启"不会造成静默 bypass。
            注意：包裹会在超长时按 MAX_BLOCK_CHARS（2 万字）截断，
            内部超长提示词须显式置 False 以免被截断。
        sanitize_tag: 边界标签名，用于区分多个不可信来源。
    """
    model = model or _default_model()

    msgs = messages
    if sanitize_user:
        msgs = _sanitize_messages(messages, tag=sanitize_tag)

    # 出口审计（A3）：从真正发起调用开始计时，失败也留痕
    started = time.perf_counter()
    try:
        client = _get_client()
        resp = client.chat.completions.create(
            model=model,
            messages=msgs,
            temperature=temperature,
            max_tokens=max_tokens,
        )
        # 【W17 实测修正】空内容必须当作失败，不能静默返回 ""。
        # 真因（2026-10-14 真实模型实测发现）：deepseek-flash 默认开启思考，
        # reasoning token **计入 max_tokens**；而 ARS 门 1 的消毒包裹
        # （UNTRUSTED_DATA 边界声明）会让模型先花掉大量 token 解读这段声明，
        # 实测 max_tokens=64/256 时 reasoning_tokens 打满、finish_reason=length、
        # content 为空。原写法 `or ""` 把这种失败伪装成"模型说它是空的"，
        # 调用方拿到空串当正常结果 —— 报告正文/JSON 变空却不报错，是最坏的一类失败。
        # 抛 ValueError 后 chat_json / chat_text 的重试机制能兜住，
        # 且错误会被回灌给模型（"上一次输出不合格…"），实测可促使其缩短思考。
        choice = resp.choices[0]
        content = (choice.message.content or "").strip()
        if not content:
            raise ValueError(
                f"模型返回空内容（finish_reason={getattr(choice, 'finish_reason', '?')}）："
                f"极可能是 reasoning token 耗尽了 max_tokens={max_tokens}，"
                f"请提高 max_tokens 或降低模型思考强度后重试。"
            )
    except Exception as e:
        audit_llm_call(model, _prompt_chars(msgs), False,
                       _elapsed_ms(started), error=str(e))
        raise
    audit_llm_call(model, _prompt_chars(msgs), True, _elapsed_ms(started))
    return content


def _sanitize_messages(
    messages: List[Dict[str, str]],
    *,
    tag: str = "INPUT",
) -> List[Dict[str, str]]:
    """对 role=user 的消息做不可信输入包裹（system / assistant 不动）。

    命中注入特征时只记录告警，不阻断——阻断由上层 `GatePolicy` 决定，
    避免在这一层误伤正常业务文本（审计场景漏放优于误拒）。
    """
    from src.safety.sanitize import wrap_untrusted

    out: List[Dict[str, str]] = []
    for m in messages or []:
        if not isinstance(m, dict):
            out.append(m)
            continue
        if m.get("role") == "user" and isinstance(m.get("content"), str):
            res = wrap_untrusted(m["content"], tag=tag)
            if res.suspicious:
                cats = sorted({h.category for h in res.hits})
                logger.warning("不可信输入命中指令注入特征：%s（%d 处），已做结构隔离",
                              ",".join(cats), len(res.hits))
            out.append({"role": "user", "content": res.text})
        else:
            out.append(m)
    return out


def chat_json(
    messages: List[Dict[str, str]],
    *,
    temperature: float = 0.1,
    max_tokens: int = 4096,
    model: str = "",
    max_retries: int = 2,
    schema: Optional[str] = None,
    on_schema_fail: str = "raise",
    sanitize_user: bool = True,
    sanitize_tag: str = "INPUT",
    apply_gate: bool = True,
) -> Dict[str, Any]:
    """对话并要求 JSON 输出。自动追加 JSON 指令，内置重试。

    Args:
        schema: 可选。`schemas/` 下的 Schema 名（如 "specialist_report"、
            "risk_assessment"）。传入后出口强制校验：不合规会把**具体错误**
            回灌给模型重试，重试用尽后按 `on_schema_fail` 处理。
            这是 ARS 门 3（Schema 校验）。
        on_schema_fail:
            - "raise"（默认）：抛出 ValueError，错误串含 Schema 校验明细
            - "annotate"：不抛出，在返回值中附加 `_schema_validation`
              字段（passed=False + errors），由调用方决定是否降级使用
        sanitize_user: 透传给 `chat()`，见其说明（默认 True，门 1 强制）。
        apply_gate: 未传 `schema` 时是否仍套用**默认出口契约**
            `schemas/llm_analysis.schema.json`（默认 True，W6）。
            此前不传 schema 就完全不校验，等于门 3 默认关闭；现在默认锁定
            三类越界：自行定级、无出处的金额、自行引用制度。

    Note:
        传 `schema` 时以该严格契约为准；不传时用默认契约兜底。
    """
    if on_schema_fail not in ("raise", "annotate"):
        raise ValueError(f"on_schema_fail 必须是 raise/annotate，收到 {on_schema_fail!r}")

    msgs = list(messages)
    msgs.append({
        "role": "system",
        "content": "请以合法 JSON 对象直接返回，不要包含 markdown 代码块标记或任何其他说明文字。",
    })

    last_error = None
    last_schema_errors: List[str] = []
    # 出口审计（A3）：整次调用的总耗时（含重试），成功/失败都留痕
    started = time.perf_counter()
    audit_model = model or _default_model()
    # 【W17 实测修正】重试时自适应加大额度。
    # deepseek-flash 默认开启思考，reasoning token 计入 max_tokens；
    # ARS 门 1 的消毒包裹还会让模型先花掉几百 token 解读边界声明。
    # 实测 4096 能出结果，但 prompt 变长（如带制度库上下文）后可能被思考吃光，
    # 表现为 finish_reason=length / content 为空。重试时翻倍，让截断能自愈。
    budget = max_tokens
    for attempt in range(max_retries + 1):
        try:
            text = chat(msgs, temperature=temperature, max_tokens=budget, model=model,
                        sanitize_user=sanitize_user, sanitize_tag=sanitize_tag)
            text = text.strip()
            if text.startswith("```"):
                lines = text.split("\n")
                text = "\n".join(lines[1:-1] if lines[-1].strip() == "```" else lines[1:])
            data = json.loads(text)

            if schema:
                ok, errors = validate_against_schema(data, schema)
                if not ok:
                    last_schema_errors = list(errors or [])
                    raise ValueError(
                        f"输出不符合 Schema『{schema}』："
                        + "；".join(last_schema_errors[:5])
                    )
            elif apply_gate:
                # 门 3 默认契约：未指定严格契约时仍需锁定越界行为
                ok, errors = validate_against_schema(data, DEFAULT_GATE_SCHEMA)
                if not ok:
                    last_schema_errors = list(errors or [])
                    raise ValueError(
                        f"输出不符合默认出口契约『{DEFAULT_GATE_SCHEMA}』："
                        + "；".join(last_schema_errors[:5])
                    )
            audit_llm_call(audit_model, _prompt_chars(msgs), True,
                           _elapsed_ms(started))
            return data
        except (json.JSONDecodeError, ValueError, Exception) as e:
            last_error = e
            logger.warning("chat_json 第 %d/%d 次解析失败: %s", attempt + 1, max_retries + 1, e)
            if attempt < max_retries:
                budget = min(budget * 2, 32768)  # 额度不足是常见失败原因，重试时加大
                # 把具体错误回灌给模型，比笼统的"格式有误"修复率高得多
                hint = str(e)[:600]
                if last_schema_errors:
                    hint = "Schema 校验未通过，请修正以下问题：\n" + "\n".join(
                        f"- {x}" for x in last_schema_errors[:8])
                msgs.append({
                    "role": "user",
                    "content": f"上一次输出不合格：{hint}\n请严格按照要求的 JSON 结构与字段类型重新输出。",
                })

    if on_schema_fail == "annotate":
        audit_llm_call(audit_model, _prompt_chars(msgs), False,
                       _elapsed_ms(started), error=str(last_error))
        return {
            "_schema_validation": {
                "passed": False,
                "schema": schema,
                "errors": last_schema_errors[:10],
                "last_error": str(last_error)[:300],
            }
        }
    audit_llm_call(audit_model, _prompt_chars(msgs), False,
                   _elapsed_ms(started), error=str(last_error))
    raise ValueError(f"chat_json 重试 {max_retries + 1} 次后仍失败: {last_error}")


def validate_against_schema(data: Dict[str, Any], schema: str):
    """对一份数据做 Schema 校验。返回 (ok, errors)。

    抽成函数是为了让 `chat_json` 与 `src.safety.gate` 共用同一套校验入口，
    避免两处实现对 Schema 名的解析方式不一致。
    """
    from src.guardrails.schemas import validate_output
    return validate_output(data, schema)


def chat_text(
    messages: List[Dict[str, str]],
    *,
    temperature: float = 0.3,
    max_tokens: int = 8192,
    model: str = "",
    max_retries: int = 2,
) -> str:
    """对话返回纯文本，内置重试。"""
    last_error = None
    # 出口审计（A3）：整次调用的总耗时（含重试），成功/失败都留痕
    started = time.perf_counter()
    audit_model = model or _default_model()
    for attempt in range(max_retries + 1):
        try:
            text = chat(messages, temperature=temperature, max_tokens=max_tokens, model=model)
            audit_llm_call(audit_model, _prompt_chars(messages), True,
                           _elapsed_ms(started))
            return text
        except Exception as e:
            last_error = e
            logger.warning("chat_text 第 %d/%d 次调用失败: %s", attempt + 1, max_retries + 1, e)
    audit_llm_call(audit_model, _prompt_chars(messages), False,
                   _elapsed_ms(started), error=str(last_error))
    raise ConnectionError(f"chat_text 重试 {max_retries + 1} 次后仍失败: {last_error}")


# ---------------------------------------------------------------------------
# 文档分析
# ---------------------------------------------------------------------------

DOC_ANALYSIS_SYSTEM = """你是一位资深的内部控制专家（CPA/CISA），正在对一家公司进行内控专项检查。

你将收到一份或多份公司内部文件的文本内容。请仔细阅读后，按以下要求输出分析结果：

1. **已存在的控制措施**：文件中描述了哪些内控措施（如审批流程、职责分离、对账、盘点、制度规定等）？逐条列出。
2. **潜在的控制缺口**：根据 COSO 框架（控制环境、风险评估、控制活动、信息与沟通、监督），文件中反映出哪些可能缺失的控制？
3. **风险信号**：文件中是否有任何值得关注的异常描述（如"一人包办"、"口头约定"、"事后补签"、"暂代"等）？
4. **总体评估**：100 字以内概括该公司内控现状。

**你不得做的事（违反即为不合格输出）：**
- **不得给出严重程度判断**。不要输出"重大/重要/一般"，也不要用"严重""致命""重大风险"
  这类词给缺口定级 —— 缺陷等级由检查引擎按证据规则判定，模型定级会造成
  "模型说它重大 → 引擎按重大处理"的循环论证。
- **不得给出金额**。不要估算、推断或写"可能损失约XX万元"，除非文件原文里有明确金额，
  且此时必须把它放进 `evidence_quote` 原文引述。
- **不得引用制度条文号**，除非文件原文中出现该条文的完整名称。

请以 JSON 格式返回（不要带 markdown 代码块标记）：
{
  "existing_controls": [{"area": "领域", "description": "具体措施", "coso_element": "COSO要素", "confidence": "高/中/低"}],
  "control_gaps": [{"area": "领域", "description": "缺口描述（只写事实，不写严重程度）", "coso_element": "COSO要素", "evidence_quote": "文件中的原文措辞，无则空字符串"}],
  "risk_signals": [{"signal": "具体信号", "related_area": "相关领域"}],
  "overall_assessment": "100字总结"
}"""


def analyze_documents(documents: Dict[str, str]) -> Dict[str, Any]:
    """分析上传的文档，提取内控相关信息。

    Args:
        documents: {文件名: 文本内容} 的字典
    Returns:
        JSON 格式的分析结果
    """
    if not documents:
        return {"existing_controls": [], "control_gaps": [], "risk_signals": [], "overall_assessment": "未提供文档。"}

    doc_texts = []
    for name, content in documents.items():
        # 截断过长的文档（DeepSeek context 限制）
        truncated = content[:8000] if len(content) > 8000 else content
        doc_texts.append(f"=== 文件：{name} ===\n{truncated}")

    user_msg = "\n\n".join(doc_texts)
    logger.info("开始分析 %d 份文档，总字数约 %d", len(documents), len(user_msg))

    try:
        # 上传文件是不可信源，开启 ARS 门 1（结构隔离 + 注入检测）
        # 审计留痕：标记为 S1 文档分析节点
        with llm_node("S1 文档分析"):
            result = chat_json([
                {"role": "system", "content": DOC_ANALYSIS_SYSTEM},
                {"role": "user", "content": user_msg},
            ], sanitize_user=True, sanitize_tag="UPLOADED_DOC")
        logger.info("文档分析完成：已识别控制 %d 项，缺口 %d 项，风险信号 %d 条",
                    len(result.get("existing_controls", [])),
                    len(result.get("control_gaps", [])),
                    len(result.get("risk_signals", [])))
        return result
    except Exception as e:
        logger.error("文档分析失败: %s", e)
        return {"existing_controls": [], "control_gaps": [], "risk_signals": [],
                "overall_assessment": f"分析失败：{e}", "error": str(e)}


# ---------------------------------------------------------------------------
# 访谈提纲生成
# ---------------------------------------------------------------------------

INTERVIEW_OUTLINE_SYSTEM = """你是一位资深的内控审计专家，正在为一个专项检查准备访谈提纲。

你将收到被检查公司的基本信息。请基于这些信息，按照 COSO 五要素框架，生成一份针对性的访谈提纲。

访谈对象假定为：公司管理层（CEO/CFO）、业务负责人、财务负责人、运营负责人。

生成规则：
1. 每个 COSO 要素至少 3 个问题
2. 问题应能揭示控制设计的完整性（"有没有制度？"）和控制运行的有效性（"实际怎么做？"）
3. 问题要具体、可追问，避免泛泛的"你们内控怎么样"
4. 结合行业特点（跨境/物流/通用）生成差异化问题

请以 JSON 格式返回（不要带 markdown 代码块标记）：
{
  "company": "公司名称",
  "interview_objective": "访谈目标（50字）",
  "interviewees": ["建议访谈对象1", "建议访谈对象2"],
  "outline": [
    {
      "coso_element": "控制环境",
      "questions": [
        {"q": "问题文本", "target": "建议问谁", "purpose": "这个问题旨在验证什么"},
        ...
      ]
    },
    ...
  ]
}"""


def generate_interview_outline(company_info: Dict[str, Any]) -> Dict[str, Any]:
    """基于公司信息生成访谈提纲。

    Args:
        company_info: 包含 company, business_type, employee_count, revenue,
                      platforms, markets, org_structure 等字段
    Returns:
        访谈提纲 JSON
    """
    info_text = json.dumps(company_info, ensure_ascii=False, indent=2)
    logger.info("开始生成访谈提纲：%s / %s", company_info.get("company"), company_info.get("business_type"))

    try:
        # 审计留痕：标记为 S2 访谈提纲节点
        with llm_node("S2 访谈提纲"):
            result = chat_json([
                {"role": "system", "content": INTERVIEW_OUTLINE_SYSTEM},
                {"role": "user", "content": f"请为以下公司生成内控访谈提纲：\n\n{info_text}"},
            ])
        logger.info("访谈提纲生成完成，共 %d 个 COSO 要素",
                    len(result.get("outline", [])))
        return result
    except Exception as e:
        logger.error("访谈提纲生成失败: %s", e)
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# 访谈记录分析
# ---------------------------------------------------------------------------

INTERVIEW_ANALYSIS_SYSTEM = """你是一位资深的内控审计专家，正在分析一份访谈记录。

你将收到一段或多段访谈问答。请仔细阅读后，按以下要求输出分析结果：

1. **控制证据**：从回答中提取已存在的控制措施（逐条列出，每条注明来源问题）
2. **控制发现**：将回答中暴露的控制缺陷转为结构化发现。每条发现需包含：
   - area: 所属领域（如"资金管理""采购管理""税务合规"）
   - description: 缺陷的具体描述（用专业内控语言）
   - coso_element: 对应 COSO 要素
   - signals: **只允许填 {"absence_of_control": true}**。
     ⚠️ 严禁填写 is_key_control / major_violation / management_override ——
     定级引擎见到 major_violation 或 management_override 直接判"重大"、
     见到 is_key_control 直接判"重要"，模型填这些**等于模型在定缺陷等级**。
     这是比 severity 字段更隐蔽的越权通道（不写"重大"两个字，照样把等级定死）。
     如果回答确实反映出高管凌驾等情形，写进 description 的事实描述里，
     由检查引擎按证据规则判定，不要替它下结论。
   - basis_hint: 对应的法规依据提示（如"应用指引第7号"）。**仅当受访者原文提到
     某部制度名称时才填**，否则填空字符串 —— 凭印象补一个条文号会变成伪造依据。
   - severity / defect_level: **不要输出**。缺陷等级由检查引擎按证据规则判定，模型不参与定级。
3. **总体评估**：80 字以内概括访谈反映的控制水平。

**你不得做的事（违反即为不合格输出）：**
- **不得给出严重程度判断**。不要写"重大缺陷""重大风险""严重问题"这类定级表述
  —— 包括 overall_assessment 里也不行。缺陷等级由检查引擎按证据规则判定。
- **不得给出金额**。不要估算、推断或写"可能损失约XX万元"，也不要输出
  loss_estimate / loss_amount 之类的金额字段。**严禁按缺陷类型估测金额**
  （那会形成"先猜金额再按金额定级"的循环论证）。金额权属于引擎，且必须来自
  可核实的原始凭证；模型估出的金额会被当作定级依据，形成
  "先猜金额 → 再按金额定级"的循环论证。受访者原文提到金额时，
  放进 description 的原文引述即可。
- **不得引用制度条文号**，除非受访者原文中出现该制度的完整名称。

请以 JSON 格式返回（不要带 markdown 代码块标记）：
{
  "control_evidence": [{"area": "领域", "description": "证据描述", "source_question": "来源问题"}],
  "findings": [
    {
      "area": "领域",
      "description": "缺陷描述（只写事实，不写严重程度，不写金额）",
      "coso_element": "COSO要素",
      "signals": {"absence_of_control": true},
      "basis_hint": ""
    }
  ],
  "overall_assessment": "80字总结（不得出现重大/重要/一般等定级表述）"
}"""


def analyze_interview_records(records: List[Dict[str, str]]) -> Dict[str, Any]:
    """分析访谈记录，提取控制发现。

    Args:
        records: [{"question": "问题", "answer": "回答", "respondent": "回答人"}, ...]
    Returns:
        分析结果 JSON
    """
    if not records:
        return {"control_evidence": [], "findings": [], "overall_assessment": "未提供访谈记录。"}

    records_text = []
    for i, r in enumerate(records, 1):
        q = r.get("question", "")
        a = r.get("answer", "")
        resp = r.get("respondent", "未知")
        records_text.append(f"### 问答 {i}（回答人：{resp}）\n**问：**{q}\n**答：**{a}")

    user_msg = "\n\n".join(records_text)
    logger.info("开始分析 %d 条访谈记录", len(records))

    try:
        # 访谈回答由被访谈人提供，属不可信源，开启 ARS 门 1
        # 审计留痕：标记为 S3 访谈分析节点
        with llm_node("S3 访谈分析"):
            result = chat_json([
                {"role": "system", "content": INTERVIEW_ANALYSIS_SYSTEM},
                {"role": "user", "content": user_msg},
            ], sanitize_user=True, sanitize_tag="INTERVIEW_ANSWER")
        logger.info("访谈记录分析完成：发现控制证据 %d 项，控制缺陷 %d 项",
                    len(result.get("control_evidence", [])),
                    len(result.get("findings", [])))
        return result
    except Exception as e:
        logger.error("访谈记录分析失败: %s", e)
        return {"control_evidence": [], "findings": [], "overall_assessment": f"分析失败：{e}", "error": str(e)}


# ---------------------------------------------------------------------------
# 综合控制证据提取（文档 + 访谈 → 统一 findings）
# ---------------------------------------------------------------------------

def extract_control_evidence(
    doc_analysis: Optional[Dict[str, Any]] = None,
    interview_analysis: Optional[Dict[str, Any]] = None,
    questionnaire: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """合并文档分析、访谈分析、问卷的所有发现为统一的 control_evidence。

    Returns:
        {
            "findings": [...],       # 统一格式的结构化发现
            "existing_controls": [...],
            "risk_signals": [...],
            "sources": {"documents": N, "interviews": N, "questionnaire": N},
        }
    """
    all_findings: List[Dict[str, Any]] = []
    all_controls: List[Dict[str, Any]] = []
    all_signals: List[Dict[str, Any]] = []
    sources = {"documents": 0, "interviews": 0, "questionnaire": 0}

    # 文档分析 → findings
    if doc_analysis:
        for gap in doc_analysis.get("control_gaps", []):
            all_findings.append({
                "area": gap.get("area", "未分类"),
                "description": gap["description"],
                "coso_element": gap.get("coso_element", "控制活动"),
                # W14：文档分析路径的 severity_hint 与 _severity_to_signals 已删除。
                # 那条链路等于"模型说它重大 → 引擎给它 major_violation + is_key_control
                # → 定级更高"，是模型绕过确定性引擎直接定级的通道。
                # 文档分析只负责"报告存在缺口"，定级一律交给引擎按证据规则判定。
                "signals": {"absence_of_control": True},
                "loss_amount": None,
                "loss_source": LOSS_UNQUANTIFIED,
                "basis_hint": "",
                "source": "document",
            })
            sources["documents"] += 1
        for ctrl in doc_analysis.get("existing_controls", []):
            all_controls.append(ctrl)
        for sig in doc_analysis.get("risk_signals", []):
            all_signals.append(sig)

    # 访谈分析 → findings
    if interview_analysis:
        for f in interview_analysis.get("findings", []):
            all_findings.append({
                "area": f.get("area", "未分类"),
                "description": f["description"],
                "coso_element": f.get("coso_element", "控制活动"),
                # 【W17 实测修正】模型给的 signals **不得进入定级**。
                # `grade_defect` 直接消费这些信号：major_violation /
                # management_override → 重大，is_key_control → 重要。
                # 原来这里写的是 `f.get("signals", ...)`，等于模型填一个
                # major_violation=true 就能把缺陷顶到"重大"——
                # 与已封堵的 severity_hint 通道是同一类越权，但更隐蔽：
                # 静态审查只查 prompt 里有没有 severity 字段，抓不到 signals。
                # 是真实模型实测（模型在 overall_assessment 里写出"重大缺陷"）
                # 才暴露的。统一置为事实性信号，模型给的其他信号降级为待核线索。
                "signals": {"absence_of_control": True},
                "signal_lead": f.get("signals") or {},
                # LLM 输出的金额无法区分"来自访谈原文"还是幻觉，
                # 故不作为分级依据，仅保留为待核线索供人工复核。
                "loss_amount": None,
                "loss_source": LOSS_UNQUANTIFIED,
                "loss_lead": f.get("loss_estimate"),
                "basis_hint": f.get("basis_hint", ""),
                "source": "interview",
            })
            sources["interviews"] += 1
        for ev in interview_analysis.get("control_evidence", []):
            all_controls.append({**ev, "source": "interview"})

    # 去重（同一 area + 相似 description 合并，保留第一条）
    seen = set()
    deduped = []
    for f in all_findings:
        key = (f["area"], f["description"][:60])
        if key not in seen:
            seen.add(key)
            deduped.append(f)

    logger.info("综合提取完成：发现 %d 项（去重后），来源 文档%d + 访谈%d",
                len(deduped), sources["documents"], sources["interviews"])

    return {
        "findings": deduped,
        "existing_controls": all_controls,
        "risk_signals": all_signals,
        "sources": sources,
    }




