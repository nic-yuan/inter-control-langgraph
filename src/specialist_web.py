"""
内控专项检查 · Web 三栏工作台 v2

输入双通道：
  A) 左栏：第一层基础信息（公司/业务/规模/架构/平台/市场）
  B) 上传区：文档上传 + 访谈记录（LLM 分析后注入检查流程）

驱动 LangGraph 编排的专项检查 Agent；若缺 LangGraph 则回退确定性引擎。

运行：
  cd agent && python -m src.specialist_web
访问：http://127.0.0.1:8501
"""

import os, sys, json, io, hmac, secrets, time, threading, uuid
from typing import Dict, Any
from flask import (Flask, request, jsonify, Response, send_file,
                   session, redirect)

_AGENT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _AGENT_ROOT not in sys.path:
    sys.path.insert(0, _AGENT_ROOT)

from src import config as C
from src.ic_specialist.director import run_specialist_check, decide_effectiveness
from src.ic_specialist import templates as T
from src.ic_specialist.prefill_templates import get_prefill_template, normalize_answers
from src.policy_radar import format_alerts
from src.parser import parse_file
from src.utils.markdown import render as render_markdown

try:
    from src.exporters.word_exporter import export_to_word
    _WORD_EXPORT_OK = True
except Exception:
    _WORD_EXPORT_OK = False

try:
    from src.graph.specialist_workflow import run_specialist_graph
    _GRAPH_AVAILABLE = True
except Exception:
    _GRAPH_AVAILABLE = False

# 懒加载以避免触发 collectors 全量导入链
_UPLOAD_AVAILABLE = None  # None = 未检测


def _ensure_upload():
    global _UPLOAD_AVAILABLE
    if _UPLOAD_AVAILABLE is None:
        try:
            import importlib
            globals()["_process_uploads"] = importlib.import_module("src.collectors.file_upload").process_uploads
            _UPLOAD_AVAILABLE = True
        except Exception:
            _UPLOAD_AVAILABLE = False
    return _UPLOAD_AVAILABLE


def _get_interview_modules():
    try:
        import importlib
        mod = importlib.import_module("src.collectors.interview")
        return mod.build_outline, mod.process_interview, mod.parse_interview_text
    except Exception:
        return None, None, None


def _get_technique_guide() -> str:
    """访谈作业指导全文（静态知识，不依赖 LLM，也不受 LLM 开关限制）。

    注意：这里直接从 `src.knowledge` 取，**不走 `src.collectors.interview`**。
    后者顶部 import 了 LLM 客户端（openai），在未装 LLM 依赖的环境里会整体导入失败，
    导致一份纯静态的作业指导拿不到——现场访谈要能随时翻，不能被这种依赖拖死。
    """
    try:
        import importlib
        kb = importlib.import_module("src.knowledge")
        return kb.get_interview_technique_guide() or ""
    except Exception as exc:  # noqa: BLE001 - 缺文档不该让整个接口 500
        try:
            logger.warning("访谈作业指导不可用：%s", exc)
        except Exception:
            pass
        return ""


_LLM_AVAILABLE_WEB = None


def _ensure_llm_web():
    global _LLM_AVAILABLE_WEB
    if _LLM_AVAILABLE_WEB is None:
        try:
            from src.llm.deepseek_client import chat as _llm_chat
            globals()["_llm_chat"] = _llm_chat
            _LLM_AVAILABLE_WEB = True
        except Exception:
            _LLM_AVAILABLE_WEB = False
    return _LLM_AVAILABLE_WEB

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = C.max_upload_bytes()
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
# 会话密钥：优先用 .env 的 WEB_SECRET_KEY；未配置则进程内随机（重启后旧会话失效）
app.secret_key = C.web_secret_key() or secrets.token_hex(32)


class _LazyStore:
    """延迟创建存储后端。

    为什么要延迟：`python -m src.specialist_web` 先 import 本模块、再执行 main()，
    而 .env 的加载发生在 main()/bootstrap 里。若在 import 时 get_store()，
    配置就永远读不到（这正是 2.1.0 修掉的"cp .env.example .env 静默无效"）。
    """

    def __init__(self):
        self._impl = None

    def _get(self):
        if self._impl is None:
            from src.persistence import get_store
            self._impl = get_store()
        return self._impl

    def __getattr__(self, name):
        return getattr(self._get(), name)


_store = _LazyStore()

# 进程启动时刻：/healthz 的 uptime_s 必须是"已运行秒数"，
# 2.2.0 首版误用了 time.monotonic() 的绝对值（会显示成"已运行 5.7 天"）。
_APP_STARTED_AT = time.time()


def create_app():
    """WSGI 工厂（waitress / gunicorn 使用）：返回已配置的 Flask app。"""
    return app


# ---------------------------------------------------------------------------
# 异步检查任务：让中栏的 S0–S8 进度变成真实进度而不是装饰
# ---------------------------------------------------------------------------

_CHECK_TASKS: Dict[str, Dict[str, Any]] = {}
_CHECK_TASKS_LOCK = threading.Lock()
_TASK_TTL_SECONDS = 3600


def _task_cleanup() -> None:
    now = time.time()
    with _CHECK_TASKS_LOCK:
        for tid in [k for k, v in _CHECK_TASKS.items()
                    if now - (v.get("updated") or 0) > _TASK_TTL_SECONDS]:
            _CHECK_TASKS.pop(tid, None)


def _task_set(task_id: str, **kw) -> None:
    with _CHECK_TASKS_LOCK:
        t = _CHECK_TASKS.setdefault(task_id, {})
        t.update(kw)
        t["updated"] = time.time()


def _task_get(task_id: str):
    with _CHECK_TASKS_LOCK:
        t = _CHECK_TASKS.get(task_id)
        return dict(t) if t else None


def _run_check_task(task_id: str, case: Dict[str, Any], use_llm: bool) -> None:
    """后台线程跑一次检查，按节点回调更新进度，最后持久化并回传结果。"""
    started = time.time()
    try:
        from src.graph.specialist_workflow import NODE_TO_STEP, run_specialist_graph_stream

        def on_node(node: str, phase: str) -> None:
            step = NODE_TO_STEP.get(node, 0)
            with _CHECK_TASKS_LOCK:
                t = _CHECK_TASKS.get(task_id)
                if not t:
                    return
                t["node"] = node
                t["phase"] = phase
                t["step"] = max(int(t.get("step") or 0), step)
                t["updated"] = time.time()
                ev = t.setdefault("events", [])
                ev.append({"node": node, "phase": phase,
                           "t": round(time.time() - started, 2)})
                del ev[:-50]

        _task_set(task_id, status="running", started_at=started, step=0,
                  node="", phase="", elapsed_s=0)
        out = run_specialist_graph_stream(case, use_llm=use_llm, on_node=on_node)
        out = _attach_safety_meta(out, case)
        s = out["summary"]
        docs = out["docs"]
        summary = {
            "company": s["company"], "findings": s["findings"],
            "major": s["major"], "important": s["important"], "general": s["general"],
            "effectiveness": s.get("effectiveness", ""),
            "verification_closed": s["verification_closed"],
            "verification_total": s["verification_total"],
            "policy_count": s["policy_count"], "ic_built": s["ic_built"],
            "llm_used": bool(s.get("use_llm", use_llm)),
        }
        summary.update(_score_summary(out))
        summary["schema_checks"] = _schema_summary(out)
        summary["safety"] = _safety_summary(out)
        case_id = _store.save_case(case, {"summary": summary, **out}, docs)
        _task_set(task_id, status="done", step=8, phase="done",
                  elapsed_s=round(time.time() - started, 2),
                  result={"summary": summary, "docs": docs,
                          "docs_html": _docs_html(docs), "case_id": case_id})
    except Exception as e:  # 后台失败必须可见，不能静默
        app.logger.exception("异步检查失败")
        _task_set(task_id, status="failed",
                  error=f"{type(e).__name__}: {e}",
                  elapsed_s=round(time.time() - started, 2))

_RUNTIME_READY = False


def _prepare_runtime():
    """加载 .env 并应用运行期配置（幂等）。只应在真正的服务入口调用。

    测试里不调用它：否则 `.env` 中的真实 key 会被注入进程，
    可能把"应跳过"的 LLM 实测套件唤醒并发起真实网络请求。
    """
    global _RUNTIME_READY
    if _RUNTIME_READY:
        return
    try:
        C.bootstrap()
    except Exception as e:  # 配置加载失败不得阻止启动
        app.logger.warning("加载 .env 失败：%s", e)
    app.secret_key = C.web_secret_key() or app.secret_key
    app.config["MAX_CONTENT_LENGTH"] = C.max_upload_bytes()
    _RUNTIME_READY = True


# ---------------------------------------------------------------------------
# 安全：登录 / CSRF / 只监听本机 / 上传限额
# ---------------------------------------------------------------------------

_PUBLIC_PATHS = ("/healthz", "/login", "/favicon.ico")


def _auth_enabled() -> bool:
    return bool(C.web_auth_password())


def _is_public_path(path: str) -> bool:
    return path in _PUBLIC_PATHS or path.startswith("/static/")


def _csrf_token() -> str:
    tok = session.get("csrf")
    if not tok:
        tok = secrets.token_urlsafe(24)
        session["csrf"] = tok
    return tok


def csrf_required() -> bool:
    """只有启用登录后才强制 CSRF。

    未启用登录时本应用没有"已认证会话"可被借用来伪造请求，
    强制 CSRF 只会打断既有 API 调用方（含测试）。
    """
    return _auth_enabled()


@app.before_request
def _security_guard():
    path = request.path
    if _is_public_path(path):
        return None
    if _auth_enabled() and not session.get("authed"):
        if path.startswith("/api/") or request.method != "GET":
            return jsonify({"error": "未登录", "code": "UNAUTHORIZED"}), 401
        return redirect("/login")
    if csrf_required() and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        sent = request.headers.get("X-CSRF-Token", "")
        expected = session.get("csrf", "")
        if not sent or not expected or not hmac.compare_digest(sent, expected):
            return jsonify({"error": "CSRF 校验失败，请刷新页面重试", "code": "CSRF"}), 403
    return None


@app.errorhandler(413)
def _too_large(_e):
    limit_mb = C.env_int("MAX_UPLOAD_MB", 32)
    return jsonify({"error": f"上传内容超过 {limit_mb}MB 限制", "code": "TOO_LARGE"}), 413


def _llm_allowed() -> bool:
    """外部模型总闸：服务端开关 + 模块可用。"""
    return bool(C.llm_enabled()) and bool(_ensure_llm_web())


@app.route("/healthz")
def healthz():
    return jsonify({
        "ok": True,
        "version": C.APP_VERSION,
        "persistence": C.persistence_backend(),
        "llm_enabled": bool(C.llm_enabled()),
        "auth_enabled": _auth_enabled(),
        "langgraph": _GRAPH_AVAILABLE,
        "uptime_s": max(0, int(time.time() - _APP_STARTED_AT)),
    })


@app.route("/login", methods=["GET", "POST"])
def login():
    if not _auth_enabled():
        return redirect("/")
    error = ""
    if request.method == "POST":
        pwd = request.form.get("password", "")
        if hmac.compare_digest(pwd, C.web_auth_password()):
            session["authed"] = True
            session["csrf"] = secrets.token_urlsafe(24)
            return redirect("/")
        error = "口令错误"
    return Response(
        '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>登录 · 内控专项检查工作台</title>'
        '<style>body{font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;'
        'background:#f5f7fa;display:flex;align-items:center;justify-content:center;height:100vh;margin:0}'
        '.card{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:28px 32px;width:320px}'
        'h1{font-size:16px;margin:0 0 16px;color:#0c447c}input{width:100%;box-sizing:border-box;'
        'padding:8px 10px;border:1px solid #d1d5db;border-radius:8px;font-size:14px}'
        'button{margin-top:12px;width:100%;background:#0c447c;color:#fff;border:0;padding:9px;'
        'border-radius:8px;font-size:14px;cursor:pointer}.err{color:#dc2626;font-size:12px;margin-top:8px}</style>'
        '</head><body><form class="card" method="post" action="/login">'
        '<h1>内控专项检查工作台</h1>'
        '<label style="font-size:12px;color:#374151">访问口令</label>'
        '<input type="password" name="password" autofocus required>'
        f'<div class="err">{error}</div>'
        '<button type="submit">进入</button>'
        '</form></body></html>',
        mimetype="text/html", status=401 if error else 200,
    )


@app.route("/logout")
def logout():
    session.clear()
    return redirect("/login" if _auth_enabled() else "/")


# 数据持久化单例（延迟创建，见 _LazyStore）

STEPS = [
    ("S0", "立项与范围"), ("S1", "了解与资料"), ("S2", "风险识别"),
    ("S3", "控制测试"), ("S4", "缺陷认定"), ("S5", "整改建议"),
    ("S6", "整改验证"), ("S7", "检查报告"), ("S8", "从零建制度"),
]


# 行业标准输入资料清单（15 项，分三层）
INPUT_MATERIAL_KEYS = [
    # 第一层：基础资料
    "org_chart",              # 组织架构图+部门职责
    "job_description",        # 岗位说明书+权限指引表
    "policy_manual",          # 制度汇编/内控手册
    "business_process",       # 业务流程图+系统说明
    "major_decision_rules",   # 三重一大议事规则
    # 第二层：经济业务
    "contract_registry",      # 合同台账+供应商名录
    "asset_inventory",        # 资产盘点报告
    "budget_execution",       # 预算执行情况
    "bank_reconciliation",    # 银行对账单/调节表
    # 第三层：历史资料
    "prior_ic_report",        # 最近内控评价报告
    "audit_reports",          # 内外审计报告+整改
    "board_minutes",          # 董事会/总办会纪要
    "prior_defect_log",       # 上期缺陷整改台账
]

INPUT_MATERIAL_LABELS = {
    "org_chart": "组织架构图+部门职责",
    "job_description": "岗位说明书+权限指引表",
    "policy_manual": "制度汇编/内控手册",
    "business_process": "业务流程图+系统说明",
    "major_decision_rules": "三重一大议事规则",
    "contract_registry": "合同台账+供应商名录",
    "asset_inventory": "资产盘点报告",
    "budget_execution": "预算执行情况",
    "bank_reconciliation": "银行对账单/调节表",
    "prior_ic_report": "最近内控评价报告",
    "audit_reports": "内外审计报告+整改",
    "board_minutes": "董事会/总办会纪要",
    "prior_defect_log": "上期缺陷整改台账",
}


def _extract_input_materials(form: dict) -> dict:
    """从表单提取行业标准输入资料。未提供的项不放入 dict（缺失本身就是发现）。"""
    materials = {}
    for key in INPUT_MATERIAL_KEYS:
        val = form.get(f"input_{key}", "")
        if isinstance(val, str) and val.strip():
            materials[key] = val.strip()
    return materials


def _extract_questionnaire(form: dict) -> dict:
    """从表单提取问卷回答。

    问卷项由插件题库决定（不再写死 12 项），因此这里遍历全部已知键。
    **未回答（空值）不入 questionnaire**：留空是"未回答"不是"已检查且无问题"，
    计入作答数会制造"全都查过了"的假象。
    """
    from src import plugins as _plugins
    q = {}
    for k in _plugins.known_question_keys():
        v = form.get("q_" + k) or form.get(k) or ""
        v = str(v).strip()
        if v:
            q[k] = v
    return q


def _extract_check_domains(form: dict) -> list:
    """提取本次检查的业务域。

    全部勾选或全不勾选 → 返回空列表（表示全部生效域），避免"勾了全部"
    被当成"只查这些"而把后续新增域排除在外。
    """
    from src import plugins as _plugins
    raw = form.getlist("check_domains") if hasattr(form, "getlist") else []
    if isinstance(raw, str):
        raw = [x.strip() for x in raw.split(",") if x.strip()]
    picked = {str(x).strip() for x in raw if str(x).strip()}
    all_ids = set(_plugins.domain_ids())
    if not picked or picked >= all_ids:
        return []
    return sorted(picked)


def _build_case(form: dict, uploaded_files: dict = None, uploaded_interviews: list = None) -> dict:
    platforms = form.getlist("platforms") if hasattr(form, "getlist") else form.get("platforms", [])
    if isinstance(platforms, str):
        platforms = [p.strip() for p in platforms.split(",") if p.strip()]
    markets = form.getlist("markets") if hasattr(form, "getlist") else form.get("markets", [])
    if isinstance(markets, str):
        markets = [m.strip() for m in markets.split(",") if m.strip()]
    bt = form.get("business_type", "跨境-Temu半托管合规")
    return {
        "company": form.get("company", "示例公司"),
        "business_type": bt,
        "industry": "跨境" if "跨境" in bt else ("物流" if "物流" in bt else "通用"),
        "platforms": platforms or ["Temu"],
        "markets": markets or ["美国", "欧洲"],
        "has_existing_system": str(form.get("has_existing_system", "")) == "on",
        # 检查域：未勾选任何域时留空=全部生效域
        "check_domains": _extract_check_domains(form),
        "as_of": "2026-07-13",
        "employee_count": form.get("employee_count", ""),
        "annual_revenue": form.get("annual_revenue", ""),
        "main_business": form.get("main_business", ""),
        "org_structure": form.get("org_structure", ""),
        "questionnaire": _extract_questionnaire(form),
        "uploaded_files": uploaded_files or {},
        "uploaded_interviews": uploaded_interviews or [],
        "input_materials": _extract_input_materials(form),
    }


def _render_docs(result: dict) -> dict:
    docs = {
        "scope": T.render_scope_markdown(result.get("scope", {})),
        "rcm": T.render_rcm_markdown(result.get("rcm", [])),
        "walkthrough": T.render_walkthrough_markdown(result.get("walkthrough", [])),
        "sampling": T.render_sampling_markdown(result.get("sampling", [])),
        "defect_table": T.render_defect_table_markdown(result.get("defect_table", [])),
        "remediation": T.render_remediation_markdown(result.get("remediation_measures", [])),
        "verification": T.render_verification_markdown(result.get("verification", {})),
        "report": T.render_report_markdown(result),
        "mgmt_response": T.render_management_response_markdown(
            result.get("defect_table", []), result.get("remediation_measures", [])),
        "tracker": T.render_remediation_tracker_markdown(
            result.get("remediation_measures", []), result.get("verification", {})),
        "policy": format_alerts(result.get("policy_alerts", [])),
    }
    if result.get("ic_system_doc"):
        docs["ic_system"] = T.render_ic_system_markdown(result["ic_system_doc"])
    return docs


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------

def _render_questionnaire_section() -> str:
    """按插件题库动态渲染问卷区。

    新增检查域后表单自动多出对应题目，无需改前端 —— 与后端插件机制一致。
    选项统一为「是 / 否」：反向措辞规则由"否"触发，正向措辞规则由"是"触发，
    因此同一组选项对两类规则都成立。
    """
    from src import plugins as _plugins
    bank = _plugins.question_bank()
    if not bank:
        return ""
    groups: Dict[str, list] = {}
    for b in bank:
        groups.setdefault(b["plugin_name"], []).append(b)
    total = len(bank)
    dom_ids = [pid for pid in {b["plugin_id"] for b in bank}]
    html = [
        '    <div class="section">',
        f'      <h3>第二层：控制现状问卷（{total} 项，按检查域分组）</h3>',
        '      <p style="font-size:11px;color:#9ca3af;margin:0 0 6px">'
        '请逐一回答，用于风险识别与控制测试。<b>留空视为未回答</b>，'
        '不会据此认定缺陷；覆盖率低于 <b>30%</b> 时不出有效性结论（只会判「无法评定」）。</p>',
        '      <div class="q-toolbar">',
        '        <span id="qCounters" class="hint">已答 0 / 0</span>',
        '        <button type="button" class="small secondary" onclick="pickAllDomains(true)">全选域</button>',
        '        <button type="button" class="small secondary" onclick="pickAllDomains(false)">清空域</button>',
        '        <button type="button" class="small secondary" onclick="pickRecommendedDomains()">只查推荐域</button>',
        '      </div>',
        '      <div style="border:1px solid #e5e7eb;border-radius:6px;padding:8px;margin-bottom:8px;background:#f9fafb">',
        '        <div style="font-size:12px;font-weight:600;margin-bottom:4px">'
        '检查范围（专项检查请只勾选本次要查的域）</div>',
        '        <div style="font-size:11px;color:#6b7280;margin-bottom:6px">'
        '结论只对勾选范围内的域负责；覆盖率按范围内题目计算。'
        '勾选全部即为全面检查，需回答足够多的题目才能得出整体结论。</div>',
        '        <div class="row">',
    ]
    for pid in dom_ids:
        label = next((b["plugin_name"] for b in bank if b["plugin_id"] == pid), pid)
        html.append(f'          <label class="chk"><input type="checkbox" '
                    f'name="check_domains" value="{pid}" checked '
                    f'onchange="_toggleDomain(\'{pid}\',this.checked)">{label}</label>')
    html += [
        '        </div>',
        '      </div>',
    ]
    for pname, items in groups.items():
        std = items[0].get("standard_ref", "")
        pid = items[0]["plugin_id"]
        html.append(f'      <details id="dom-{pid}" data-domain="{pid}" style="margin-bottom:6px">')
        html.append(f'      <summary style="font-size:12px;font-weight:600;cursor:pointer;'
                    f'color:#374151">{pname}（{len(items)} 项）'
                    f'<span style="font-weight:400;color:#9ca3af"> · {std}</span></summary>')
        for b in items:
            key = b["key"]
            # 四态（W19/R1）：二值装不下"有制度但执行不到位"，而它恰恰是最常见的
            # 真实情况。取值直接取自插件层的标准字典，界面不再自己造词。
            opts = _plugins.FOUR_STATE_OPTIONS["risk" if b["positive"] else "control"]
            option_html = "".join(
                f'<option value="{label}">{label}</option>' for label, _ in opts)
            html.append(
                f'      <label for="q_{key}" title="{std}">{b["question"]}</label>'
                f'<select id="q_{key}" name="q_{key}" data-plugin="{b["plugin_id"]}">'
                f'<option value="">未回答</option>'
                f'{option_html}'
                f'</select>'
            )
        html.append('      </details>')
    html.append('    </div>')
    return "\n".join(html)


@app.route("/")
def index():
    page = PAGE_HTML
    page = page.replace("__QUESTIONNAIRE_SECTION__", _render_questionnaire_section())
    page = page.replace("__CSRF_TOKEN__", _csrf_token())
    page = page.replace("__APP_VERSION__", C.APP_VERSION)
    page = page.replace("__LLM_ENABLED__", "true" if C.llm_enabled() else "false")
    page = page.replace("__LLM_DISABLED__", "" if C.llm_enabled() else "disabled")
    page = page.replace("__AUTH_ENABLED__", "true" if _auth_enabled() else "false")
    return Response(page, mimetype="text/html")


def _score_summary(result: Dict[str, Any], docs: Dict[str, str] = None) -> Dict[str, Any]:
    """把产出质量分与量化看板挂到摘要上。

    这两项是判断"这份报告能信几分"的唯一抓手，此前只存在于 JSON 里，
    界面上看不到 —— 使用者拿到满分报告和低质量报告长得一模一样。
    任一组件失败都不影响主流程，但要在界面上显示"未评估"而不是假装没有。
    """
    out: Dict[str, Any] = {"quality_score": None, "quality_verdict": "未评估",
                           "health_score": None, "risk_index": None}
    try:
        from src.metrics.quality import assess
        rep = assess(result, docs or {})
        out["quality_score"] = rep.get("total")
        out["quality_verdict"] = rep.get("verdict") or "未评估"
    except Exception as e:      # 评分失败不得拖垮检查
        app.logger.warning("质量评分失败: %s", e)
        out["quality_verdict"] = "评估失败"
    try:
        from src.metrics.dashboard import build_dashboard
        dash = build_dashboard(result)
        out["health_score"] = (dash.get("health") or {}).get("overall_score")
        out["health_level"] = (dash.get("health") or {}).get("risk_level") or ""
        comp = ((dash.get("risk") or {}).get("composite_index") or {})
        out["risk_index"] = comp.get("value")
        out["risk_level"] = comp.get("level") or ""
    except Exception as e:
        app.logger.warning("量化看板失败: %s", e)
    return out


def _collect_uploads(form) -> tuple:
    """解析上传文件 + 访谈文本，返回 (uploaded_files, uploaded_interviews)。

    HITL 与普通检查共用同一套采集逻辑：此前 HITL 分支直接传空 dict，
    导致"人工确认模式"静默丢弃上传文件和访谈记录。
    """
    uploaded_files = {}
    uploaded_interviews = []
    if not _ensure_upload():
        return uploaded_files, uploaded_interviews
    raw_files = {}
    for key in request.files:
        f = request.files[key]
        raw_files[f.filename] = f.read()
    if raw_files:
        uploaded_files = _process_uploads(raw_files)
    interview_text = str(form.get("interview_text", "") or "")
    if interview_text.strip():
        _, _, parse_fn = _get_interview_modules()
        if parse_fn:
            uploaded_interviews = parse_fn(interview_text)
    return uploaded_files, uploaded_interviews


def _form_use_llm(form) -> bool:
    """是否调用外部大模型：前端勾选 **且** 服务端 LLM_ENABLED 打开。"""
    asked = str(form.get("use_llm", "")).lower() in ("1", "true", "yes", "on")
    return bool(asked and C.llm_enabled())


def _safety_summary(result: Dict[str, Any]) -> Dict[str, Any]:
    """提取安全层结果（W4）：封印 / 复核 / 红线 / 契约，页面可见。"""
    gr = (result or {}).get("guardrails") or {}
    crit = gr.get("critic_review") or {}
    gate = gr.get("gate") or {}
    policy = gr.get("policy") or {}
    audit = gr.get("schema_audit") or {}
    return {
        "sealed": bool(gr.get("statement") and (result or {}).get("audit_trail")),
        "critic_status": crit.get("review_status") or "",
        "critic_score": crit.get("overall_score"),
        "critic_requires_human": bool(crit.get("requires_human_review")),
        "gate_passed": bool(gate.get("passed", True)),
        "gate_blocked": list(gate.get("blocked_by") or []),
        "policy_passed": bool(policy.get("passed", True)),
        "policy_blocking": list(policy.get("blocking") or []),
        "schema_failed": int(audit.get("failed") or 0),
    }


def _input_refusal(case: Dict[str, Any]):
    """W4：入口守卫（refusal 模块）。命中拒绝清单时返回结构化 refusal。"""
    try:
        from src.guardrails.apply import screen_case_inputs
        return screen_case_inputs(case)
    except Exception as e:  # 守卫不可用不得挡住正常检查
        app.logger.warning("入口拒绝守卫不可用：%s", e)
        return None


def _attach_safety_meta(result: Dict[str, Any], case: Dict[str, Any] | None = None):
    """W4：补 guardrails 的 policy/红线/契约披露（apply 模块）。"""
    try:
        from src.guardrails.apply import attach_safety_meta
        return attach_safety_meta(result, case)
    except Exception as e:
        app.logger.warning("guardrails 披露不可用：%s", e)
        return result


def _schema_summary(result: Dict[str, Any]) -> Dict[str, Any]:
    """从结果里提取 Schema 审计摘要（W3）：页面/接口都能看到契约校验结果。"""
    audit = ((result or {}).get("guardrails") or {}).get("schema_audit") or {}
    return {
        "checked": int(audit.get("checked") or 0),
        "passed": int(audit.get("passed") or 0),
        "failed": int(audit.get("failed") or 0),
        "skipped": int(audit.get("skipped") or 0),
        "envelope_status": audit.get("envelope_status") or "",
    }


def _docs_html(docs: Dict[str, str]) -> Dict[str, str]:
    """把 Markdown 产出物渲染成 HTML（页面/打印共用同一渲染器）。"""
    out = {}
    for k, v in (docs or {}).items():
        try:
            out[k] = render_markdown(str(v or ""))
        except Exception:
            out[k] = ""
    return out


@app.route("/api/check", methods=["POST"])
def api_check():
    form = request.form if request.form else request.get_json(force=True, silent=True) or {}
    uploaded_files, uploaded_interviews = _collect_uploads(form)
    case = _build_case(form, uploaded_files, uploaded_interviews)
    refusal = _input_refusal(case)
    if refusal:
        return jsonify({"error": refusal.get("message") or "该请求不在可服务范围内",
                        "code": "REFUSED", "refusal": refusal}), 422
    use_llm = _form_use_llm(form)

    if _GRAPH_AVAILABLE:
        try:
            from src.graph.specialist_workflow import run_specialist_graph
            out = run_specialist_graph(case, hitl=False, use_llm=use_llm)
            out = _attach_safety_meta(out, case)
            s = out["summary"]
            docs = out["docs"]
            summary = {
                "company": s["company"], "findings": s["findings"],
                "major": s["major"], "important": s["important"], "general": s["general"],
                "effectiveness": s.get("effectiveness", ""),
                "verification_closed": s["verification_closed"],
                "verification_total": s["verification_total"],
                "policy_count": s["policy_count"], "ic_built": s["ic_built"],
                "llm_used": bool(s.get("use_llm", use_llm)),
            }
            summary.update(_score_summary(out))
            summary["schema_checks"] = _schema_summary(out)
            summary["safety"] = _safety_summary(out)
            # 持久化
            case_id = _store.save_case(case, {"summary": summary, **out}, docs)
            return jsonify({"summary": summary, "docs": docs,
                            "docs_html": _docs_html(docs), "case_id": case_id})
        except Exception as e:
            app.logger.warning("LangGraph fail, fallback: %s", e)

    result = run_specialist_check(case)
    result = _attach_safety_meta(result, case)
    _s = result["defect_summary"]
    docs = _render_docs(result)
    # 结论必须走统一入口：直接按缺陷数判等级会绕过 W7 的输入充分性闸门，
    # 导致"一项没查也给有效"。
    _rating, _basis = decide_effectiveness(_s, result.get("input_sufficiency") or {})
    summary = {
        "company": result["scope"]["company"], "findings": result["findings_count"],
        "major": _s["重大缺陷"], "important": _s["重要缺陷"], "general": _s["一般缺陷"],
        "effectiveness": _rating,
        "verification_closed": result["verification"]["closed"],
        "verification_total": result["verification"]["total"],
        "policy_count": len(result["policy_alerts"]),
        "ic_built": "ic_system" in result,
        "llm_used": False,
    }
    summary.update(_score_summary(result, docs))
    summary["schema_checks"] = _schema_summary(result)
    summary["safety"] = _safety_summary(result)
    # 持久化
    case_id = _store.save_case(case, result, docs)
    return jsonify({"summary": summary, "docs": docs,
                    "docs_html": _docs_html(docs), "case_id": case_id})


# ---------------------------------------------------------------------------
# 异步检查（工作台实时进度）：start → progress 轮询
# ---------------------------------------------------------------------------

@app.route("/api/check/start", methods=["POST"])
def api_check_start():
    form = request.form if request.form else request.get_json(force=True, silent=True) or {}
    if not str(form.get("company", "") or "").strip():
        return jsonify({"error": "公司名称不能为空"}), 400
    uploaded_files, uploaded_interviews = _collect_uploads(form)
    case = _build_case(form, uploaded_files, uploaded_interviews)
    refusal = _input_refusal(case)
    if refusal:
        return jsonify({"error": refusal.get("message") or "该请求不在可服务范围内",
                        "code": "REFUSED", "refusal": refusal}), 422
    use_llm = _form_use_llm(form)
    _task_cleanup()
    task_id = "chk-" + uuid.uuid4().hex[:12]
    _task_set(task_id, status="queued", created=time.time(), elapsed_s=0, step=0)
    th = threading.Thread(target=_run_check_task,
                          args=(task_id, case, use_llm), daemon=True)
    th.start()
    return jsonify({"task_id": task_id, "status": "queued"})


@app.route("/api/check/progress/<task_id>")
def api_check_progress(task_id):
    task = _task_get(task_id)
    if not task:
        return jsonify({"error": "任务不存在或已过期"}), 404
    payload = {k: task.get(k) for k in
               ("status", "step", "node", "phase", "elapsed_s", "error")}
    events = task.get("events") or []
    payload["events_count"] = len(events)
    payload["nodes_done"] = len({e.get("node") for e in events if e.get("phase") == "done"})
    if task.get("status") == "done":
        payload["result"] = task.get("result")
    return jsonify(payload)


# ---------------------------------------------------------------------------
# HITL 人工确认（W0-R2）：三处决策点（S2/S3 控制发现、S4 缺陷分级、S5 整改方案）
# ---------------------------------------------------------------------------

def _hitl_unavailable():
    return jsonify({"error": "HITL 编排不可用（缺少 langgraph 或检查点依赖）。"}), 503


@app.route("/api/check/hitl", methods=["POST"])
def api_check_hitl_start():
    """启动一次带人工确认的检查，推进到第一个决策点后返回。"""
    try:
        from src.graph.specialist_workflow import start_specialist_run
    except Exception as e:
        app.logger.warning("HITL 模块不可用: %s", e)
        return _hitl_unavailable()

    form = request.form if request.form else request.get_json(force=True, silent=True) or {}
    # 与普通检查同一套采集：此前这里传空，人工确认模式会静默丢弃上传文件/访谈
    uploaded_files, uploaded_interviews = _collect_uploads(form)
    case = _build_case(form, uploaded_files, uploaded_interviews)
    refusal = _input_refusal(case)
    if refusal:
        return jsonify({"error": refusal.get("message") or "该请求不在可服务范围内",
                        "code": "REFUSED", "refusal": refusal}), 422
    use_llm = _form_use_llm(form)
    try:
        run = start_specialist_run(case, use_llm=use_llm)
    except Exception as e:
        app.logger.exception("HITL 启动失败")
        return jsonify({"error": f"启动失败：{e}"}), 500
    return jsonify(run)


@app.route("/api/check/hitl/resume", methods=["POST"])
def api_check_hitl_resume():
    """注入人工决策并继续推进。body: {thread_id, decision}"""
    try:
        from src.graph.specialist_workflow import resume_specialist_run
    except Exception as e:
        app.logger.warning("HITL 模块不可用: %s", e)
        return _hitl_unavailable()

    data = request.get_json(force=True, silent=True) or {}
    thread_id = data.get("thread_id")
    if not thread_id:
        return jsonify({"error": "缺少 thread_id"}), 400
    try:
        run = resume_specialist_run(thread_id, decision=data.get("decision", "approved"))
    except KeyError as e:
        return jsonify({"error": str(e)}), 404
    except Exception as e:
        app.logger.exception("HITL 恢复失败")
        return jsonify({"error": f"恢复失败：{e}"}), 500

    if run["status"] == "completed" and _GRAPH_AVAILABLE:
        case_id = None
        try:
            case_id = _store.save_case(
                {"company": (run["result"]["summary"] or {}).get("company"),
                 "thread_id": thread_id, "mode": "hitl"},
                run["result"], run["result"]["docs"])
        except Exception as e:  # pragma: no cover
            app.logger.warning("HITL 结果持久化失败: %s", e)
        # 页面用同一个渲染器显示产出物（此前 HITL 完成路径没有 docs_html，
        # 前端只能退回原始 Markdown）
        run["result"] = _attach_safety_meta(run["result"])
        run["result"]["docs_html"] = _docs_html(run["result"].get("docs") or {})
        run["result"].setdefault("summary", {})["schema_checks"] = _schema_summary(run["result"])
        run["result"]["summary"]["safety"] = _safety_summary(run["result"])
        run["case_id"] = case_id
    return jsonify(run)


@app.route("/api/check/hitl/cancel", methods=["POST"])
def api_check_hitl_cancel():
    """放弃一次待人工确认的运行：服务端真正标记为 abandoned。

    此前前端"放弃本次"只清空本地变量，服务端 pending 永远留着，
    重启后 /api/check/hitl/pending 还会把它列出来。
    """
    data = request.get_json(force=True, silent=True) or {}
    thread_id = data.get("thread_id") or request.form.get("thread_id")
    if not thread_id:
        return jsonify({"error": "缺少 thread_id"}), 400
    try:
        from src.graph.specialist_workflow import cancel_specialist_run
    except Exception:
        return _hitl_unavailable()
    ok = cancel_specialist_run(thread_id)
    if not ok:
        return jsonify({"error": "运行不存在或已结束"}), 404
    return jsonify({"ok": True, "thread_id": thread_id, "status": "abandoned"})


@app.route("/api/check/hitl/pending", methods=["GET"])
def api_check_hitl_pending():
    """列出待人工确认的运行（重启工作台后可继续，不丢失中断现场）。"""
    try:
        from src.graph.specialist_workflow import list_pending_runs
    except Exception:
        return jsonify({"pending": []})
    return jsonify({"pending": list_pending_runs()})


@app.route("/api/check/hitl/pending/<thread_id>", methods=["GET"])
def api_check_hitl_pending_detail(thread_id):
    """读取一个待确认运行的中断载荷，供"继续确认"展示。"""
    try:
        from src.graph.specialist_workflow import get_pending_run
    except Exception:
        return _hitl_unavailable()
    item = get_pending_run(thread_id)
    if not item:
        return jsonify({"error": "待确认任务不存在"}), 404
    return jsonify(item)


@app.route("/api/interview/outline", methods=["POST"])
def api_interview_outline():
    if not _llm_allowed():
        return jsonify({"error": "外部模型未启用：默认关闭。"
                                 "需服务端设置 LLM_ENABLED=1 并在页面勾选后方可调用。",
                        "code": "LLM_DISABLED"}), 403
    data = request.get_json(force=True, silent=True) or {}
    info = {
        "company": data.get("company", ""),
        "business_type": data.get("business_type", ""),
        "main_business": data.get("main_business", ""),
        "employee_count": data.get("employee_count", ""),
        "annual_revenue": data.get("annual_revenue", ""),
        "org_structure": data.get("org_structure", ""),
        "platforms": data.get("platforms", []),
        "markets": data.get("markets", []),
    }
    try:
        build_outline_fn, _, _ = _get_interview_modules()
        outline = build_outline_fn(info)
        return jsonify({"outline": outline, "technique_guide": _get_technique_guide()})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/interview/guide")
def api_interview_guide():
    """访谈作业指导：怎么问、问谁、怎么记。

    纯静态知识，不调用外部模型，因此**不受 LLM_ENABLED 开关限制**——
    现场访谈时要能随时翻，不该被"外部模型未启用"挡住。
    """
    guide = _get_technique_guide()
    if not guide:
        return jsonify({"error": "访谈作业指导不可用"}), 503
    return jsonify({"title": "内控访谈作业指导", "guide": guide})


@app.route("/api/interview/analyze", methods=["POST"])
def api_interview_analyze():
    if not _llm_allowed():
        return jsonify({"error": "外部模型未启用：默认关闭。"
                                 "需服务端设置 LLM_ENABLED=1 并在页面勾选后方可调用。",
                        "code": "LLM_DISABLED"}), 403
    data = request.get_json(force=True, silent=True) or {}
    text = data.get("text", "")
    if not text.strip():
        return jsonify({"error": "请提供访谈文本"}), 400
    try:
        _, pi_fn, parse_fn = _get_interview_modules()
        records = parse_fn(text)
        result = pi_fn(records=records)
        return jsonify({"records": records, "analysis": result})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/status")
def api_status():
    return jsonify({
        "langgraph": _GRAPH_AVAILABLE,
        "upload": _ensure_upload(),
        "llm": _ensure_llm_web(),
        "llm_enabled": bool(C.llm_enabled()),
        "llm_available": _llm_allowed(),
        "auth_enabled": _auth_enabled(),
        "persistence": C.persistence_backend(),
        "version": C.APP_VERSION,
        "max_upload_mb": C.env_int("MAX_UPLOAD_MB", 32),
    })


@app.route("/api/prefill")
def api_prefill():
    """行业智能预填：根据业务类型返回预填模板。"""
    business_type = request.args.get("business_type", "")
    if not business_type.strip():
        return jsonify({"error": "请提供 business_type 参数"}), 400
    template = get_prefill_template(business_type)
    return jsonify({
        "business_type": business_type,
        "industry_name": template.get("industry_name"),
        "main_business": template.get("main_business", ""),
        "employee_count": template.get("employee_count", ""),
        "annual_revenue": template.get("annual_revenue", ""),
        "org_structure": template.get("org_structure", ""),
        "platforms": template.get("platforms", []),
        "markets": template.get("markets", []),
        "questionnaire": template.get("questionnaire", {}),
        "questionnaire_preset": normalize_answers(template.get("questionnaire", {})),
        "check_domains": template.get("check_domains", []),
        "input_materials": template.get("input_materials", {}),
        "common_weaknesses": template.get("common_weaknesses", []),
    })


# ---------------------------------------------------------------------------
# 数据持久化 API
# ---------------------------------------------------------------------------

@app.route("/api/cases")
def api_list_cases():
    """列出所有保存的检查案例。"""
    limit = int(request.args.get("limit", 50))
    offset = int(request.args.get("offset", 0))
    cases = _store.list_cases(limit=limit, offset=offset)
    total = _store.count_cases()
    return jsonify({"cases": cases, "total": total})


@app.route("/api/cases/<case_id>")
def api_get_case(case_id):
    """获取保存的案例详情（附渲染后的 HTML，便于在工作台内重新打开）。"""
    case = _store.get_case(case_id)
    if not case:
        return jsonify({"error": "案例不存在"}), 404
    case["docs_html"] = _docs_html(case.get("docs_json") or {})
    return jsonify(case)


@app.route("/api/cases/<case_id>", methods=["DELETE"])
def api_delete_case(case_id):
    """删除案例。"""
    if _store.delete_case(case_id):
        return jsonify({"ok": True})
    return jsonify({"error": "案例不存在"}), 404


@app.route("/api/cases/compare")
def api_compare_cases():
    """两期检查对比（整改跟踪）。

    ?a=<上期case_id>&b=<本期case_id>，返回对比结果与《整改跟踪对比表》。
    """
    from src.persistence.compare import compare_results, render_compare_markdown
    a, b = request.args.get("a"), request.args.get("b")
    if not a or not b:
        return jsonify({"error": "须提供 a（上期）与 b（本期）两个 case_id"}), 400
    prev, curr = _store.get_case(a), _store.get_case(b)
    if not prev or not curr:
        return jsonify({"error": "案例不存在"}), 404
    rp, rc = prev.get("result") or {}, curr.get("result") or {}
    cmp_ = compare_results(rp, rc,
                           prev_label=(prev.get("created_at") or "上期")[:10],
                           curr_label=(curr.get("created_at") or "本期")[:10])
    return jsonify({"compare": cmp_, "markdown": render_compare_markdown(cmp_),
                    "prev_company": prev.get("company"),
                    "curr_company": curr.get("company")})


# ---------------------------------------------------------------------------
# 报告导出 API
# ---------------------------------------------------------------------------

@app.route("/api/export/<case_id>")
def api_export(case_id):
    """导出检查报告为 Word 文档。"""
    if not _WORD_EXPORT_OK:
        return jsonify({"error": "Word 导出模块不可用（缺少 python-docx）"}), 503
    case = _store.get_case(case_id)
    if not case:
        return jsonify({"error": "案例不存在"}), 404
    docs = case.get("docs_json") or {}
    result = case.get("result_json") or {}
    summary = result.get("summary") or {}
    if not summary and "defect_summary" in result:
        ds = result["defect_summary"]
        summary = {
            "findings": result.get("findings_count", 0),
            "major": ds.get("重大缺陷", 0),
            "important": ds.get("重要缺陷", 0),
            "general": ds.get("一般缺陷", 0),
            "effectiveness": result.get("effectiveness_rating", ""),
        }
    company = case.get("company", "")
    if "llm_used" not in summary:
        summary["llm_used"] = bool((result.get("summary") or {}).get("llm_used")
                                   or result.get("use_llm"))
    fmt = request.args.get("format", "word")
    if fmt == "word":
        docx_bytes = export_to_word(docs, summary, company,
                                    interview_guide=_get_technique_guide())
        return send_file(
            io.BytesIO(docx_bytes),
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            as_attachment=True,
            download_name=f"内控专项检查报告_{company}_{case_id[:8]}.docx",
        )
    elif fmt == "html":
        # 返回打印友好的 HTML 页面（用户可浏览器 Ctrl+P → 保存PDF）
        return Response(_build_print_html(docs, summary, company), mimetype="text/html")
    return jsonify({"error": "不支持的格式"}), 400


@app.route("/api/export/<case_id>/doc/<doc_key>")
def api_export_doc(case_id, doc_key):
    """单篇文档导出（W3）：`?format=md|docx`。

    结果区左侧导航的「下载 .md / 下载 Word」走这里；仍是同一套 Markdown/Word
    渲染器，不另起一套导出实现。
    """
    case = _store.get_case(case_id)
    if not case:
        return jsonify({"error": "案例不存在"}), 404
    docs = case.get("docs_json") or {}
    try:
        from src.exporters.doc_export import (export_single_doc_word,
                                              single_doc_filename,
                                              single_doc_markdown)
    except Exception as e:
        app.logger.warning("单篇导出模块不可用: %s", e)
        return jsonify({"error": "单篇导出模块不可用"}), 503
    try:
        md = single_doc_markdown(docs, doc_key)
    except KeyError:
        return jsonify({"error": f"未知或未生成的文档：{doc_key}"}), 404
    fmt = (request.args.get("format") or "md").lower()
    if fmt in ("md", "markdown"):
        name = single_doc_filename(case_id, doc_key, ".md")
        # 不能用 Response(headers={"Content-Disposition": '...中文...'})：
        # WSGI header 只允许 latin-1，中文文件名会在真实 HTTP 服务上抛 UnicodeEncodeError。
        # send_file(as_attachment=True, download_name=...) 会生成 ASCII fallback +
        # RFC 5987 的 filename*=UTF-8''…，浏览器可正确下载中文名。
        return send_file(
            io.BytesIO(md.encode("utf-8")),
            mimetype="text/markdown",
            as_attachment=True,
            download_name=name,
        )
    if fmt in ("docx", "word"):
        result = case.get("result_json") or {}
        summary = result.get("summary") or {}
        company = case.get("company", "")
        try:
            blob = export_single_doc_word(docs, doc_key, summary, company)
        except ImportError:
            return jsonify({"error": "Word 导出依赖不可用（缺少 python-docx）"}), 503
        name = single_doc_filename(case_id, doc_key, ".docx")
        return send_file(
            io.BytesIO(blob),
            mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            as_attachment=True,
            download_name=name,
        )
    return jsonify({"error": "不支持的格式（md / docx）"}), 400


@app.route("/api/export/<case_id>/excel")
def api_export_excel(case_id):
    """导出 Excel 台账（W7）：`?kind=defect` 缺陷台账 / `?kind=tracker` 整改跟踪表。"""
    case = _store.get_case(case_id)
    if not case:
        return jsonify({"error": "案例不存在"}), 404
    kind = (request.args.get("kind") or "defect").lower()
    try:
        from src.exporters.excel_ledger import (export_defect_ledger,
                                                export_rectification_tracker)
    except Exception as e:
        app.logger.warning("Excel 导出模块不可用: %s", e)
        return jsonify({"error": "Excel 导出模块不可用"}), 503
    try:
        if kind in ("defect", "defects", "ledger"):
            blob = export_defect_ledger([case])
            name = f"缺陷台账_{case_id[:8]}.xlsx"
        elif kind in ("tracker", "remediation", "rectification"):
            blob = export_rectification_tracker(case)
            name = f"整改跟踪表_{case_id[:8]}.xlsx"
        else:
            return jsonify({"error": "不支持的 Excel 类型（defect / tracker）"}), 400
    except Exception as e:
        app.logger.warning("Excel 导出失败: %s", e)
        return jsonify({"error": f"Excel 导出失败：{e}"}), 500
    return send_file(
        io.BytesIO(blob),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=name,
    )


def _build_print_html(docs, summary, company):
    """生成打印友好的 HTML 报告页面（Markdown 已渲染为真表格/标题）。"""
    from datetime import datetime
    llm_used = bool(summary.get("llm_used"))
    parts = ['<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">']
    parts.append('<title>内控专项检查报告</title>')
    parts.append('<style>')
    parts.append('body{font-family:"Microsoft YaHei",sans-serif;font-size:11pt;line-height:1.7;color:#1a1a1a;margin:40px;max-width:860px}')
    parts.append('h1{text-align:center;font-size:20pt;color:#0c447c;margin-bottom:4px}')
    parts.append('h2{font-size:14pt;color:#0c447c;border-bottom:2px solid #0c447c;padding-bottom:4px;margin-top:30px}')
    parts.append('h3{font-size:12pt;margin-top:16px}')
    parts.append('h4{font-size:11pt;margin-top:12px}')
    parts.append('table{border-collapse:collapse;width:100%;font-size:9.5pt;margin:8px 0}')
    parts.append('td,th{border:1px solid #ccc;padding:4px 8px;text-align:left;vertical-align:top}')
    parts.append('th{background:#0c447c;color:#fff}')
    parts.append('pre{white-space:pre-wrap;font-family:inherit;background:#f8fafc;padding:8px;border-radius:4px;font-size:9.5pt}')
    parts.append('code{background:#f1f5f9;padding:1px 4px;border-radius:3px;font-size:9.5pt}')
    parts.append('blockquote{border-left:3px solid #cbd5e1;margin:8px 0;padding:2px 12px;color:#475569}')
    parts.append('ul,ol{margin:4px 0 10px 20px}li{margin:2px 0}')
    parts.append('.summary{background:#f0f5ff;padding:12px;border-radius:8px;margin:16px 0}')
    parts.append('.meta{color:#6b7280;font-size:9pt;margin-top:20px;border-top:1px solid #e5e7eb;padding-top:8px}')
    parts.append('@media print{body{margin:0;max-width:none}}')
    parts.append('</style></head><body>')
    parts.append(f'<h1>内部控制专项检查报告</h1>')
    parts.append(f'<p style="text-align:center;font-size:14pt;color:#444">{company or "标的公司"}</p>')
    parts.append(f'<div class="summary">')
    parts.append(f'<b>内控有效性结论：</b>{summary.get("effectiveness","未评级")}<br>')
    parts.append(f'<b>发现总数：</b>{summary.get("findings",0)} 项 ｜ ')
    parts.append(f'重大 {summary.get("major",0)} / 重要 {summary.get("important",0)} / 一般 {summary.get("general",0)}')
    parts.append(f'</div>')
    titles = {
        "scope": "一、检查方案", "rcm": "二、风险控制矩阵", "walkthrough": "三、穿行测试底稿",
        "sampling": "四、抽样记录", "defect_table": "五、缺陷认定表", "remediation": "六、整改建议",
        "verification": "七、验证报告", "report": "八、检查报告", "mgmt_response": "九、管理层回复",
        "tracker": "十、整改台账", "ic_system": "十一、内控制度", "policy": "十二、政策雷达",
    }
    for key, title in titles.items():
        content = docs.get(key, "")
        if not content or content == "（未生成）":
            continue
        parts.append(f'<h2>{title}</h2>')
        parts.append(f'<div class="md">{render_markdown(content)}</div>')
    parts.append(f'<div class="meta">')
    parts.append(f'生成方式：内控专项检查引擎 v{C.APP_VERSION}（确定性规则）｜ '
                 f'外部模型：{"已调用（材料已发送至外部 API）" if llm_used else "未调用"}<br>')
    parts.append(f'出具日期：{datetime.now().strftime("%Y年%m月%d日")}　'
                 f'｜ 本报告由内控智能体生成，不构成审计意见或鉴证结论</div>')
    parts.append('</body></html>')
    return "".join(parts)


# ---------------------------------------------------------------------------
# 文档解析 API
# ---------------------------------------------------------------------------

@app.route("/api/parse", methods=["POST"])
def api_parse():
    """上传文件 → 解析 → 返回智能匹配的输入材料字段。"""
    if "file" not in request.files:
        return jsonify({"error": "请上传文件"}), 400
    f = request.files["file"]
    file_data = f.read()
    if not file_data:
        return jsonify({"error": "文件为空"}), 400
    try:
        matches = parse_file(f.filename, file_data)
        return jsonify({
            "filename": f.filename,
            "file_size": len(file_data),
            "matches": matches,
        })
    except Exception as e:
        return jsonify({"error": f"解析失败: {e}"}), 500


# ---------------------------------------------------------------------------
# 证据管理 API
# ---------------------------------------------------------------------------

@app.route("/api/evidence/<case_id>", methods=["POST"])
def api_upload_evidence(case_id):
    """上传证据文件。"""
    if "file" not in request.files:
        return jsonify({"error": "请上传文件"}), 400
    f = request.files["file"]
    file_data = f.read()
    finding_ref = request.form.get("finding_ref", "")
    description = request.form.get("description", "")
    ext = os.path.splitext(f.filename)[1].lower().lstrip(".")
    try:
        ev = _store.save_evidence(
            case_id=case_id,
            filename=f.filename,
            file_data=file_data,
            file_type=ext,
            finding_ref=finding_ref,
            description=description,
        )
        return jsonify(ev)
    except Exception as e:
        return jsonify({"error": f"保存失败: {e}"}), 500


@app.route("/api/evidence/<case_id>")
def api_list_evidence(case_id):
    """列出案例的证据文件。"""
    evidence = _store.list_evidence(case_id)
    return jsonify({"evidence": evidence, "case_id": case_id})


@app.route("/api/evidence/<evidence_id>/download")
def api_download_evidence(evidence_id):
    """下载证据文件。"""
    data = _store.read_evidence(evidence_id)
    if not data:
        return jsonify({"error": "文件不存在"}), 404
    file_bytes, filename, content_type = data
    return send_file(
        io.BytesIO(file_bytes),
        mimetype=content_type or "application/octet-stream",
        as_attachment=True,
        download_name=filename,
    )


@app.route("/api/evidence/<evidence_id>", methods=["DELETE"])
def api_delete_evidence(evidence_id):
    """删除证据文件。"""
    if _store.delete_evidence(evidence_id):
        return jsonify({"ok": True})
    return jsonify({"error": "文件不存在"}), 404


# ---------------------------------------------------------------------------
# HTML
# ---------------------------------------------------------------------------

PAGE_HTML = r"""<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="csrf-token" content="__CSRF_TOKEN__">
<title>内控专项检查工作台 v__APP_VERSION__</title>
<style>
*{box-sizing:border-box}
body{margin:0;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;background:#f5f7fa;color:#1f2937;font-size:13px}
header{background:#0c447c;color:#fff;padding:10px 16px;font-weight:600;display:flex;justify-content:space-between;align-items:center}
.wrap{display:flex;gap:12px;padding:12px;align-items:flex-start}
.col{background:#fff;border:1px solid #e5e7eb;border-radius:12px;padding:12px}
.left{flex:1 1 300px;min-width:280px;max-height:calc(100vh - 64px);overflow-y:auto}
.mid{flex:0 1 180px;min-width:160px}
.right{flex:2 1 460px;min-width:340px;max-height:calc(100vh - 64px);overflow-y:auto}
h3{font-size:13px;margin:0 0 8px;color:#374151}
label{display:block;margin:6px 0 2px;color:#374151;font-size:12px}
input,select,textarea{width:100%;padding:6px 8px;border:1px solid #d1d5db;border-radius:8px;font-size:13px;font-family:inherit}
textarea{resize:vertical;min-height:80px}
.row{display:flex;gap:8px;flex-wrap:wrap}
.chk{display:inline-flex;align-items:center;gap:4px;margin:2px 8px 2px 0;font-size:12px}
button{margin-top:8px;background:#0c447c;color:#fff;border:0;padding:8px 16px;border-radius:8px;font-size:13px;cursor:pointer}
button:hover{background:#185fa5}
button.secondary{background:#6b7280}
button.secondary:hover{background:#4b5563}
button.small{padding:4px 10px;font-size:12px;margin-top:4px}
.step{display:flex;align-items:center;gap:8px;padding:5px 0}
.dot{width:9px;height:9px;border-radius:50%;background:#d1d5db;flex-shrink:0}
.dot.done{background:#0f6e56}
.tabs{display:flex;gap:4px;flex-wrap:wrap;margin-bottom:8px}
.tab{padding:4px 8px;border:1px solid #d1d5db;border-radius:8px;cursor:pointer;background:#f9fafb;font-size:12px}
.tab.active{background:#0c447c;color:#fff;border-color:#0c447c}
.doc{background:#fafafa;border:1px solid #e5e7eb;border-radius:8px;padding:10px;max-height:520px;overflow:auto;white-space:pre-wrap;font-size:12px;line-height:1.55}
.sum{background:#eef2ff;border:1px solid #c7d2fe;border-radius:8px;padding:8px 10px;margin-bottom:10px;font-size:12px}
.upload-zone{border:2px dashed #d1d5db;border-radius:10px;padding:16px;text-align:center;color:#9ca3af;margin:8px 0;cursor:pointer;transition:border-color .2s}
.upload-zone:hover,.upload-zone.dragover{border-color:#0c447c;color:#0c447c}
.upload-zone input{display:none}
.file-list{font-size:11px;margin:4px 0}
.file-list span{display:inline-block;background:#e5e7eb;border-radius:6px;padding:2px 8px;margin:2px 4px 2px 0}
.loading{display:inline-block;width:14px;height:14px;border:2px solid #d1d5db;border-top-color:#0c447c;border-radius:50%;animation:spin .6s linear infinite;vertical-align:middle;margin-right:4px}
@keyframes spin{to{transform:rotate(360deg)}}
.badge{display:inline-block;padding:1px 6px;border-radius:10px;font-size:10px;font-weight:600}
.badge.ok{background:#d1fae5;color:#065f46}
.badge.warn{background:#fef3c7;color:#92400e}
.section{border-top:1px solid #e5e7eb;padding-top:10px;margin-top:10px}
.prefill-flash{animation:pflash 1.2s ease}
@keyframes pflash{0%{background:#dcfce7;border-color:#86efac}100%{background:transparent;border-color:#d1d5db}}
.header-btn{background:rgba(255,255,255,.15);color:#fff;border:1px solid rgba(255,255,255,.3);padding:4px 12px;border-radius:8px;font-size:12px;cursor:pointer}
.header-btn:hover{background:rgba(255,255,255,.25)}
.export-bar{display:flex;gap:6px;margin-bottom:8px}
.export-bar button{padding:4px 10px;font-size:12px;margin-top:0}
.export-bar .word{background:#1d6e3b}
.export-bar .word:hover{background:#27500a}
.export-bar .print{background:#6b7280}
.export-bar .print:hover{background:#4b5563}
.modal-bg{position:fixed;inset:0;background:rgba(0,0,0,.4);z-index:1000;display:flex;align-items:center;justify-content:center}
.modal{background:#fff;border-radius:12px;padding:16px;max-width:680px;width:90%;max-height:80vh;overflow:auto}
.case-row{display:flex;justify-content:space-between;align-items:center;padding:8px 10px;border-bottom:1px solid #f3f4f6;cursor:pointer}
.case-row:hover{background:#f9fafb}
.evidence-item{display:flex;align-items:center;gap:8px;padding:6px 8px;border-bottom:1px solid #f3f4f6;font-size:12px}
/* ---- 2.1.0 W1：Markdown 渲染 / 状态提示 / 打印 ---- */
.hint{font-size:11px;color:#6b7280}
.q-toolbar{display:flex;gap:6px;align-items:center;flex-wrap:wrap;margin:0 0 8px}
.q-toolbar .hint{margin-right:auto}
.doc.rendered{white-space:normal;font-size:13px;line-height:1.7;color:#1f2937}
.doc.rendered h1{font-size:18px;margin:14px 0 8px;color:#0c447c;border-bottom:1px solid #e5e7eb;padding-bottom:4px}
.doc.rendered h2{font-size:15px;margin:14px 0 6px;color:#0c447c}
.doc.rendered h3{font-size:13.5px;margin:12px 0 4px;color:#334155}
.doc.rendered h4{font-size:13px;margin:10px 0 4px;color:#334155}
.doc.rendered table{border-collapse:collapse;width:100%;margin:8px 0;font-size:12px}
.doc.rendered th,.doc.rendered td{border:1px solid #e2e8f0;padding:4px 7px;vertical-align:top;text-align:left}
.doc.rendered th{background:#f1f5f9;font-weight:600}
.doc.rendered tr:nth-child(even) td{background:#fafafa}
.doc.rendered pre{background:#f8fafc;border:1px solid #e2e8f0;border-radius:6px;padding:8px;overflow:auto;font-size:12px}
.doc.rendered code{background:#f1f5f9;border-radius:3px;padding:1px 4px;font-size:12px}
.doc.rendered blockquote{border-left:3px solid #cbd5e1;margin:8px 0;padding:2px 12px;color:#475569;background:#f8fafc}
.doc.rendered ul,.doc.rendered ol{margin:4px 0 10px 22px}
.doc.rendered li{margin:2px 0}
.doc.rendered hr{border:0;border-top:1px solid #e5e7eb;margin:12px 0}
.pending-banner{margin:0 12px;border:1px solid #fcd34d;background:#fffbeb;border-radius:10px;padding:8px 12px;font-size:12px}
.pending-row{display:flex;align-items:center;gap:8px;padding:4px 0;border-top:1px dashed #fcd34d;margin-top:4px}
.pending-row span{flex:1}
.run-bar{position:sticky;bottom:0;background:#fff;border-top:1px solid #e5e7eb;padding:8px 0 4px;margin-top:8px;z-index:5}
.run-bar .hint{display:block;margin-bottom:4px}
#toast{position:fixed;right:18px;bottom:18px;z-index:2000;display:flex;flex-direction:column;gap:8px}
.toast-item{background:#111827;color:#fff;font-size:12px;padding:8px 14px;border-radius:8px;box-shadow:0 4px 12px rgba(0,0,0,.18);max-width:420px}
.toast-item.err{background:#b91c1c}
.toast-item.ok{background:#0f6e56}
.hitl-table{width:100%;border-collapse:collapse;font-size:11px;margin:4px 0}
.hitl-table th,.hitl-table td{border:1px solid #fcd34d;padding:3px 6px;text-align:left;vertical-align:top}
.hitl-table th{background:#fef3c7}
/* ---- 2.2.0 W2：填写向导 ---- */
.wizard-head{display:flex;gap:6px;margin-bottom:10px;position:sticky;top:0;background:#fff;z-index:6;padding-bottom:6px}
.wstep{flex:1;text-align:center;border:1px solid #e5e7eb;border-radius:8px;padding:5px 4px;font-size:11px;color:#6b7280;cursor:pointer;background:#f9fafb;line-height:1.3}
.wstep b{display:block;font-size:13px;color:#9ca3af}
.wstep.active{border-color:#0c447c;background:#eff6ff;color:#0c447c}
.wstep.active b{color:#0c447c}
.wstep.done{border-color:#0f6e56;background:#f0fdf4;color:#0f6e56}
.wstep.done b{color:#0f6e56}
.wizard-step[hidden]{display:none}
.wizard-nav{position:sticky;bottom:0;background:#fff;border-top:1px solid #e5e7eb;padding:8px 0 4px;margin-top:10px;display:flex;align-items:center;gap:8px;z-index:6}
.wizard-nav .hint{flex:1;text-align:center}
.wizard-nav button{margin-top:0;padding:7px 16px}
.dot.active{background:#f59e0b;box-shadow:0 0 0 3px #fef3c7}
/* ---- 2.3.0 W3：结果区（分组导航 + 目录 + 单篇工具条） ---- */
.result-layout{display:flex;gap:12px;align-items:flex-start}
.result-nav{flex:0 0 150px;border-right:1px solid #e5e7eb;padding-right:8px;position:sticky;top:0;max-height:560px;overflow:auto}
.result-nav .rgroup{font-size:11px;color:#9ca3af;margin:10px 0 4px;font-weight:600}
.result-nav .ritem{display:block;width:100%;text-align:left;background:none;color:#374151;border:0;padding:5px 8px;border-radius:6px;font-size:12px;cursor:pointer;margin:1px 0}
.result-nav .ritem:hover{background:#f1f5f9}
.result-nav .ritem.active{background:#0c447c;color:#fff}
.result-nav .ritem.missing{color:#cbd5e1}
.result-main{flex:1;min-width:0}
.doc-toolbar{display:flex;align-items:center;gap:6px;margin-bottom:6px;flex-wrap:wrap}
.doc-toolbar .doc-title{font-size:13px;font-weight:600;color:#0c447c}
.doc-toolbar .spacer{flex:1}
.doc-toolbar button{margin-top:0;padding:3px 8px;font-size:11px}
.doc-body-wrap{display:flex;gap:10px;align-items:flex-start}
.toc{flex:0 0 132px;font-size:11px;max-height:520px;overflow:auto;border-left:1px solid #f1f5f9;padding-left:8px;display:none}
.toc a{display:block;color:#64748b;text-decoration:none;padding:2px 0;line-height:1.4}
.toc a:hover{color:#0c447c}
.doc.rendered{font-size:var(--doc-font,13px)}
/* ---- 2.7.0 W7：响应式 + 可访问性 ---- */
.skip-link{position:absolute;left:-9999px;top:0;background:#0c447c;color:#fff;padding:6px 10px;z-index:9999;border-radius:0 0 8px 0}
.skip-link:focus{left:8px}
:focus-visible{outline:2px solid #2563eb;outline-offset:2px}
button:focus-visible,a:focus-visible{outline:2px solid #f59e0b;outline-offset:2px}
@media (max-width:1439px){
  .left{flex:1 1 42%}.right{flex:1 1 55%}
  .mid{flex:1 1 100%;order:3}
}
@media (max-width:1024px){
  .wrap{flex-wrap:wrap}
  .left,.right{flex:1 1 100%;max-height:none}
  .mid{display:none}
  .result-layout{flex-direction:column}
  .result-nav{flex:none;display:flex;flex-wrap:wrap;gap:4px;border-right:0;position:static;max-height:none;padding:0}
  .result-nav .rgroup{display:none}
  .result-nav .ritem{width:auto;border:1px solid #e5e7eb}
  .toc{display:none!important}
}
@media (max-width:767px){
  header{flex-wrap:wrap;gap:6px}
  header>span{font-size:12px}
  .header-btn{padding:3px 8px;font-size:11px}
  .wstep span{display:none}
  .wizard-head{gap:4px}
  .wrap{padding:8px;gap:8px}
  .doc-toolbar button{font-size:10px;padding:3px 6px}
  .doc.rendered{font-size:12px}
  .col.left,.col.right{padding:8px}
}

@media print{
  header,#pendingBanner,.col.left,.col.mid,#exportBar,#resultNav,#docToolbar,#toc,#tabs,#evidencePanel,#hitlPanel,.run-bar,.wizard-nav{display:none!important}
  .wrap{display:block;padding:0}.col{border:0;padding:0;max-height:none!important;overflow:visible!important}
  .col.right{max-height:none!important;overflow:visible!important}
  .result-layout,.result-main,.doc-body-wrap{display:block}
  .doc{max-height:none!important;overflow:visible!important;border:0;padding:0}
  .doc.rendered table{page-break-inside:auto}.doc.rendered tr{page-break-inside:avoid}
}
</style></head>
<body>
<a class="skip-link" href="#doc">跳到检查结果</a>
<header>
  <span>内控专项检查工作台 v__APP_VERSION__ · 专项检查（S0–S8）</span>
  <div style="display:flex;gap:8px;align-items:center">
    <button type="button" class="header-btn" onclick="loadPending()" id="btnPending" style="display:none">待确认 <span id="pendingCount">0</span></button>
    <button type="button" class="header-btn" onclick="compareDialog()" id="btnCompare">两期对比</button>
    <button type="button" class="header-btn" onclick="loadHistory()" id="btnHistory">历史案例</button>
    <span id="statusBar" style="font-size:11px;opacity:.8"></span>
  </div>
</header>
<div id="pendingBanner" class="pending-banner" style="display:none"></div>
<div class="wrap">
  <!-- ====== 左栏：基础信息 + 上传 ====== -->
  <div class="col left">
    <div class="wizard-head">
      <div class="wstep active" data-w="1" onclick="showWizard(1)"><b>1</b><span>基础信息</span></div>
      <div class="wstep" data-w="2" onclick="showWizard(2)"><b>2</b><span>检查域/问卷</span></div>
      <div class="wstep" data-w="3" onclick="showWizard(3)"><b>3</b><span>材料与访谈</span></div>
      <div class="wstep" data-w="4" onclick="showWizard(4)"><b>4</b><span>运行</span></div>
    </div>
    <div class="wizard-step" data-w="1">
    <h3>第一层：基础信息 <button type="button" class="small secondary" style="float:right;margin-top:0" onclick="clearDraft()">清空草稿</button></h3>
    <label>公司名称 *</label><input id="company" value="星海跨境贸易（深圳）有限公司">
    <label>主营业务</label><input id="main_business" value="通过 Temu/Amazon 向欧美销售家居用品">
    <label>业务类型 *</label>
    <div style="display:flex;gap:6px">
      <select id="business_type" style="flex:1" onchange="autoPrefill()">
        <option>跨境-Temu半托管合规</option><option>跨境-TikTok Shop合规</option>
        <option>跨境选品合规</option>
        <option>物流管理</option>
        <option>制造业-通用</option><option>制造业-精密制造</option>
        <option>零售管理</option><option>连锁门店管理</option>
        <option>金融-信贷管理</option><option>金融-反洗钱合规</option>
        <option>通用</option>
      </select>
      <button type="button" class="small" onclick="autoPrefill()" style="white-space:nowrap;margin-top:0">一键预填</button>
    </div>
    <div id="prefillHint" style="display:none;margin-top:6px;padding:8px 10px;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;font-size:11px"></div>
    <label>员工人数</label><input id="employee_count" value="50-100人">
    <label>年营收</label><input id="annual_revenue" value="约3000万元">
    <label>组织架构</label><textarea id="org_structure" rows="2">采购部、运营部、财务部、仓储部，共4个部门，总经理直管</textarea>
    <label>销售平台</label>
    <div class="row">
      <label class="chk"><input type="checkbox" name="platforms" value="Temu" checked>Temu</label>
      <label class="chk"><input type="checkbox" name="platforms" value="Amazon">Amazon</label>
      <label class="chk"><input type="checkbox" name="platforms" value="TikTok Shop">TikTok Shop</label>
    </div>
    <label>目标市场</label>
    <div class="row">
      <label class="chk"><input type="checkbox" name="markets" value="美国" checked>美国</label>
      <label class="chk"><input type="checkbox" name="markets" value="欧洲" checked>欧洲</label>
      <label class="chk"><input type="checkbox" name="markets" value="英国">英国</label>
      <label class="chk"><input type="checkbox" name="markets" value="东南亚">东南亚</label>
    </div>
    <label class="chk"><input type="checkbox" name="has_existing_system"> 公司已有内控制度</label>
    </div>

    <div class="wizard-step" data-w="2" hidden>
    __QUESTIONNAIRE_SECTION__
    </div>

    <div class="wizard-step" data-w="3" hidden>
    <div class="section">
      <h3>第三层：行业标准输入资料（13 项）</h3>
      <p style="font-size:11px;color:#9ca3af;margin:0 0 6px">以下资料有助于更精准的内控检查。可直接填写文字描述，或上传文件后由系统解析。未提供的项将自动标记为"资料缺失"。</p>
      
      <details open style="margin-bottom:8px">
      <summary style="font-size:12px;font-weight:600;cursor:pointer;color:#374151">第一层：基础资料（5 项）</summary>
      <label>1. 组织架构图+部门职责</label>
      <textarea name="input_org_chart" rows="2" placeholder="例：公司设总经理1名，下设采购部(5人)、运营部(8人)、财务部(3人)、仓储部(10人)。采购经理负责供应商选择和采购审批…"></textarea>
      <label>2. 岗位说明书+权限指引表</label>
      <textarea name="input_job_description" rows="2" placeholder="例：采购专员负责下单和跟进，采购经理审批金额<5万的订单，5万以上需总经理签字…"></textarea>
      <label>3. 制度汇编/内控手册</label>
      <textarea name="input_policy_manual" rows="2" placeholder="例：公司目前有《采购管理办法》《财务报销制度》，但无完整内控手册…"></textarea>
      <label>4. 业务流程图+系统说明</label>
      <textarea name="input_business_process" rows="2" placeholder="例：采购流程：需求部门提请→采购部询价比价→采购经理审批→下单→验收入库→付款。使用ERP系统管理订单…"></textarea>
      <label>5. 三重一大议事规则</label>
      <textarea name="input_major_decision_rules" rows="2" placeholder="例：重大决策、重要人事任免、重大项目安排、大额资金运作需经管理层集体讨论…"></textarea>
      </details>

      <details style="margin-bottom:8px">
      <summary style="font-size:12px;font-weight:600;cursor:pointer;color:#374151">第二层：经济业务资料（4 项）</summary>
      <label>6. 合同台账+供应商名录</label>
      <textarea name="input_contract_registry" rows="2" placeholder="例：现有供应商28家，其中活跃供应商15家。年度采购合同12份，框架协议5份…"></textarea>
      <label>7. 资产盘点报告</label>
      <textarea name="input_asset_inventory" rows="2" placeholder="例：最近一次盘点为2026年6月，仓库存货账实相符率92%，差异主要为退货未及时入库…"></textarea>
      <label>8. 预算执行情况</label>
      <textarea name="input_budget_execution" rows="2" placeholder="例：2026年上半年营收1500万(预算1800万)，采购成本900万(预算1000万)，费用率35%…"></textarea>
      <label>9. 银行对账单/调节表</label>
      <textarea name="input_bank_reconciliation" rows="2" placeholder="例：每月由出纳编制银行存款余额调节表，财务主管复核。最近3个月未发现重大未达账项…"></textarea>
      </details>

      <details style="margin-bottom:8px">
      <summary style="font-size:12px;font-weight:600;cursor:pointer;color:#374151">第三层：历史检查资料（4 项）</summary>
      <label>10. 最近内控评价报告</label>
      <textarea name="input_prior_ic_report" rows="2" placeholder="例：2025年度内控自评报告显示3项一般缺陷已整改，1项重要缺陷（VAT申报）待跟进…"></textarea>
      <label>11. 内外审计报告+整改</label>
      <textarea name="input_audit_reports" rows="2" placeholder="例：2025年外部审计出具无保留意见，管理建议书提出5项改进建议，已整改3项…"></textarea>
      <label>12. 董事会/总办会纪要</label>
      <textarea name="input_board_minutes" rows="2" placeholder="例：2026年上半年共召开6次总办会，涉及业务转型、人员调整、大额采购等议题…"></textarea>
      <label>13. 上期缺陷整改台账</label>
      <textarea name="input_prior_defect_log" rows="2" placeholder="例：上期发现4项缺陷，已闭环3项，1项（数据安全控制）计划2026年Q3完成…"></textarea>
      </details>
    </div>

    <div class="section">
      <h3>第四层A：上传现有文件</h3>
      <div class="upload-zone" id="docDropZone" onclick="document.getElementById('docInput').click()">
        <div>拖拽文件到此处 或 点击选择</div>
        <div style="font-size:11px;margin-top:4px">支持 PDF / Word / Excel / TXT — 解析后自动填充下方输入材料</div>
        <input type="file" id="docInput" multiple accept=".pdf,.docx,.doc,.xlsx,.xls,.txt" onchange="handleDocFiles(this.files)">
      </div>
      <div class="file-list" id="docFileList"></div>
      <button type="button" class="small" onclick="parseUploadedFiles()" id="btnParse" style="display:none">解析文件 → 自动填充输入材料</button>
    </div>

    <div class="section">
      <h3>第四层B：上传访谈记录</h3>
      <button class="secondary small" onclick="generateOutline()" id="btnOutline">生成访谈提纲</button>
      <button class="secondary small" onclick="analyzeInterview()" id="btnAnalyze">分析访谈（LLM）</button>
      <div id="interviewAnalysis" style="display:none;margin-top:8px;font-size:11px;background:#f0fdf4;border:1px solid #bbf7d0;border-radius:8px;padding:8px"></div>
      <div id="outlinePreview" style="margin-top:8px;font-size:11px;max-height:180px;overflow:auto;background:#f9fafb;border-radius:8px;padding:8px;display:none"></div>
      <label style="margin-top:8px">粘贴访谈记录（Q: / A: 格式）</label>
      <textarea id="interviewText" rows="4" placeholder="问：公司是否有书面的内控政策？&#10;答：没有，都是口头约定。&#10;&#10;问：采购下单前有独立审批吗？&#10;答：采购经理自己决定，没有第二人审核。"></textarea>
    </div>
    </div>

    <div class="wizard-step" data-w="4" hidden>
    <div class="section">
      <div id="runSummary" class="sum" style="font-size:12px">运行前检查清单</div>
      <label style="display:flex;align-items:center;gap:6px;font-size:12px">
        <input type="checkbox" id="hitlToggle" style="width:auto"> 启用人工确认（S2/S3 控制发现 · S4 缺陷分级 · S5 整改方案）
      </label>
      <label style="display:flex;align-items:flex-start;gap:6px;margin-top:6px;font-size:12px">
        <input type="checkbox" id="llmToggle" style="width:auto;margin-top:2px" __LLM_DISABLED__>
        <span>允许调用外部大模型（材料将发送至 DeepSeek；<b>默认关闭</b>）
          <span id="llmState" class="hint" style="display:block"></span>
        </span>
      </label>
      <div class="run-bar">
        <span class="hint" id="runHint">尚未运行。建议先填完问卷并上传材料，覆盖率 ≥30% 才有结论。</span>
        <button id="btnRun" onclick="runCheck()" style="font-size:14px;padding:10px">开始专项检查</button>
      </div>

      <div id="hitlPanel" style="display:none;margin-top:10px;border:1px solid #fcd34d;background:#fffbeb;border-radius:8px;padding:10px">
        <div style="font-size:12px;font-weight:600;color:#92400e">⚠️ 待人工确认</div>
        <div id="hitlContent" style="font-size:12px;margin-top:6px;max-height:340px;overflow:auto"></div>
        <div style="display:flex;gap:6px;margin-top:6px">
          <input id="hitlOperator" placeholder="操作人（默认：本机操作员）" style="flex:1;font-size:12px;padding:4px 8px">
        </div>
        <textarea id="hitlComment" rows="2" placeholder="修改意见（可留空；填写后将作为决策一并提交）" style="margin-top:6px"></textarea>
        <div style="margin-top:6px;display:flex;gap:6px">
          <button onclick="confirmHitl()" style="font-size:12px;padding:6px 10px">确认并继续</button>
          <button class="secondary" onclick="abandonHitl()" style="font-size:12px;padding:6px 10px">放弃本次</button>
        </div>
      </div>
    </div>
    </div>

    <div class="wizard-nav">
      <button type="button" class="secondary" id="btnPrev" onclick="wizardPrev()">上一步</button>
      <span id="wizardHint" class="hint"></span>
      <button type="button" id="btnNext" onclick="wizardNext()">下一步</button>
    </div>
  </div>

  <!-- ====== 中栏：进度 ====== -->
  <div class="col mid">
    <h3>检查进度</h3>
    <div id="steps"></div>
    <div id="liveProgress" class="hint" style="margin-top:8px">运行后显示 S0–S8 实时进度。</div>
    <div style="margin-top:10px;font-size:11px;color:#9ca3af" id="llmStatus"></div>
  </div>

  <!-- ====== 右栏：产出物 ====== -->
  <div class="col right">
    <h3>产出物</h3>
    <div id="exportBar" class="export-bar" style="display:none">
      <button class="word" onclick="exportWord()" id="btnWord">导出 Word 报告</button>
      <button class="print" onclick="exportPrint()">打印 / PDF</button>
      <button type="button" class="small" onclick="exportExcel('defect')">缺陷台账 Excel</button>
      <button type="button" class="small" onclick="exportExcel('tracker')">整改跟踪 Excel</button>
      <span id="caseIdLabel" style="font-size:10px;color:#9ca3af;align-self:center;margin-left:auto"></span>
    </div>
    <div id="summary" class="sum" style="display:none"></div>
    <div id="resultLayout" class="result-layout">
      <nav id="resultNav" class="result-nav" aria-label="产出物导航"></nav>
      <div class="result-main">
        <div id="docToolbar" class="doc-toolbar" style="display:none">
          <span id="docTitle" class="doc-title"></span>
          <span class="spacer"></span>
          <button type="button" class="small" onclick="docCopy()">复制</button>
          <button type="button" class="small" onclick="docDownload('md')">下载 .md</button>
          <button type="button" class="small" onclick="docDownload('docx')">下载 Word</button>
          <button type="button" class="small" onclick="printDoc()">打印本篇</button>
          <button type="button" class="small" onclick="docFont(-1)">A−</button>
          <button type="button" class="small" onclick="docFont(1)">A+</button>
        </div>
        <div class="doc-body-wrap">
          <div id="toc" class="toc"></div>
          <div id="doc" class="doc" aria-live="polite" role="document">填写左侧基础信息和上传文件/访谈记录后，点击「开始专项检查」。</div>
        </div>
      </div>
    </div>
    <div id="tabs" style="display:none"></div>
    <div id="evidencePanel" style="display:none;margin-top:10px;border-top:1px solid #e5e7eb;padding-top:10px">
      <h3 style="display:flex;justify-content:space-between;align-items:center">证据管理 <button type="button" class="small" onclick="showEvidenceUpload()">+ 上传证据</button></h3>
      <div id="evidenceList" style="font-size:12px"></div>
    </div>
  </div>
</div>
<div id="toast" role="status" aria-live="polite"></div>

<script>
const STEPS=[["S0","立项与范围"],["S1","了解与资料"],["S2","风险识别"],["S3","控制测试"],
  ["S4","缺陷认定"],["S5","整改建议"],["S6","整改验证"],["S7","检查报告"],["S8","从零建制度"]];
const DOC_GROUPS=[
  ["方案与底稿",[["scope","检查方案"],["rcm","风险控制矩阵"],["walkthrough","穿行测试"],["sampling","抽样记录"]]],
  ["结论与整改",[["defect_table","缺陷认定表"],["remediation","整改建议书"],["verification","验证报告"],["report","检查报告"]]],
  ["声明与跟踪",[["mgmt_response","管理层回复"],["tracker","整改跟踪台账"],["policy","政策雷达"],["ic_system","内控制度"]]],
  ["量化与质量",[["dashboard","量化看板"],["quality","质量评分"]]]
];
const DOCS=DOC_GROUPS.flatMap(g=>g[1]);
let _current="scope",_uploadedFiles=[],_currentCaseId=null,_docScale=1.0;
const LLM_SERVER_ENABLED = __LLM_ENABLED__;
const AUTH_ENABLED = __AUTH_ENABLED__;
const CSRF_TOKEN = (document.querySelector('meta[name="csrf-token"]')||{}).content||"";

// ---- 统一请求封装：CSRF / 超时 / 网络错误可读化 ----
const _nativeFetch = window.fetch.bind(window);
window.fetch = function(input, init){
  init = Object.assign({}, init||{});
  init.headers = Object.assign({}, init.headers||{});
  if(CSRF_TOKEN) init.headers["X-CSRF-Token"] = CSRF_TOKEN;
  const ctl = new AbortController();
  init.signal = ctl.signal;
  const timer = setTimeout(()=>ctl.abort(), init.timeoutMs || 180000);
  return _nativeFetch(input, init).then(r=>{
    if(r.status===401 && AUTH_ENABLED){ window.location.href="/login"; }
    return r;
  }).catch(e=>{
    if(e && e.name==="AbortError") throw new Error("请求超时，请重试");
    throw new Error("网络错误，请检查服务是否在运行");
  }).finally(()=>clearTimeout(timer));
};
async function readJson(r){
  try{ return await r.json(); }
  catch(e){ return {error:"服务返回异常（HTTP "+r.status+"）"}; }
}
function toast(msg,type){
  let box=document.getElementById("toast");
  if(!box){alert(msg);return}
  let el=document.createElement("div");
  el.className="toast-item "+(type||"");
  el.textContent=msg;
  box.appendChild(el);
  setTimeout(()=>el.remove(),4200);
}
function setRunBusy(on,text){
  let b=document.getElementById("btnRun");
  if(!b)return;
  b.disabled=!!on;
  if(on){ b.innerHTML='<span class="loading"></span>'+(text||"检查中…"); }
  else { b.textContent="开始专项检查"; }
}
function resetResult(){
  window._docs=null; window._docs_html=null; _currentCaseId=null;
  document.getElementById("summary").style.display="none";
  document.getElementById("summary").innerHTML="";
  document.getElementById("exportBar").style.display="none";
  document.getElementById("caseIdLabel").textContent="";
  document.getElementById("evidencePanel").style.display="none";
  document.getElementById("evidenceList").innerHTML="";
  document.getElementById("hitlPanel").style.display="none";
  document.getElementById("llmStatus").textContent="";
  let tb=document.getElementById("docToolbar");if(tb)tb.style.display="none";
  let toc=document.getElementById("toc");if(toc){toc.style.display="none";toc.innerHTML="";}
  let nav=document.getElementById("resultNav");if(nav)nav.innerHTML="";
  STEPS.forEach(([k])=>{let d=document.getElementById("dot-"+k);if(d)d.classList.remove("done")});
  let doc=document.getElementById("doc");
  doc.classList.remove("rendered");
  doc.textContent="检查中…";
}

// ---- 问卷覆盖率实时提示（覆盖率 <30% 不出结论，此前界面上完全看不到） ----
function _domainBoxes(){return Array.from(document.querySelectorAll("input[name=check_domains]"))}
function _activeDomains(){return _domainBoxes().filter(c=>c.checked)}
function _visibleSelects(){
  return Array.from(document.querySelectorAll("details[data-domain]"))
    .filter(d=>d.getAttribute("data-on")!=="0")
    .flatMap(d=>Array.from(d.querySelectorAll("select[name^='q_']")));
}
function updateCounters(){
  let totalDom=_domainBoxes().length, selDom=_activeDomains().length;
  let sels=_visibleSelects(), total=sels.length, answered=sels.filter(s=>s.value).length;
  let pct= total? Math.round(answered*100/total):0;
  let el=document.getElementById("qCounters");
  if(el){
    el.innerHTML=`已选 <b>${selDom}</b>/${totalDom} 域 ｜ 已答 <b>${answered}</b>/${total} 项 ｜ 覆盖率 <b>${pct}%</b>`+
      (pct<30?' <span style="color:#dc2626">（&lt;30%，只会判「无法评定」）</span>':'');
  }
  let hint=document.getElementById("runHint");
  if(hint) hint.textContent = total
    ? `已答 ${answered}/${total}，覆盖率 ${pct}%${pct<30?"（建议至少 30% 再运行）":""}`
    : "尚未运行。建议先填完问卷并上传材料。";
  let wh=document.getElementById("wizardHint");
  if(wh&&_wizardStep===2) wh.textContent=`已答 ${answered}/${total}（${pct}%）${pct<30?" · <30% 只会判「无法评定」":""}`;
}
function pickAllDomains(on){
  _domainBoxes().forEach(c=>{c.checked=on;_toggleDomain(c.value,on)});
  updateCounters();
}
async function pickRecommendedDomains(){
  try{
    let bt=document.getElementById("business_type").value;
    let r=await fetch("/api/prefill?business_type="+encodeURIComponent(bt));
    let j=await readJson(r);
    let doms=j.check_domains||[];
    if(!doms.length) doms=["core_controls","fund_management","sales_revenue","tax_management"];
    _domainBoxes().forEach(c=>{let on=doms.includes(c.value);c.checked=on;_toggleDomain(c.value,on)});
    updateCounters();
    toast("已切换到推荐检查域（"+doms.length+" 个）","ok");
  }catch(e){ toast("推荐域加载失败："+e.message,"err"); }
}

// ---- 填写向导（2.2.0 W2）：4 步 + 粘性导航 + 真实进度 ----
let _wizardStep=1;
const WIZARD_STEPS=4;
function _wizardValidate(step){
  if(step===1){
    let c=document.getElementById("company");
    if(c&&!c.value.trim()){toast("请先填写公司名称","err");c.focus();return false}
  }
  return true;
}
function showWizard(n){
  if(n<1||n>WIZARD_STEPS)return;
  if(n>1&&!_wizardValidate(1))return;
  _wizardStep=n;
  document.querySelectorAll(".wizard-step").forEach(el=>{el.hidden=String(el.dataset.w)!==String(n)});
  document.querySelectorAll(".wstep").forEach(el=>{
    let w=Number(el.dataset.w);
    el.classList.toggle("active",w===n);
    el.classList.toggle("done",w<n);
  });
  let prev=document.getElementById("btnPrev"),next=document.getElementById("btnNext");
  if(prev)prev.style.visibility=(n===1?"hidden":"visible");
  if(next)next.textContent=(n===WIZARD_STEPS?"开始专项检查 ▶":"下一步 ▶");
  let hint=document.getElementById("wizardHint");
  if(hint)hint.textContent=(n===1?"填写公司基本信息（带 * 必填）":
    n===2?"作答问卷；覆盖率低于 30% 只会判「无法评定」":
    n===3?"可粘贴材料或上传文件；未提供项会标记资料缺失":
    "确认配置后开始检查；外部模型默认关闭");
  if(n===2)updateCounters();
  if(n===4)_updateReadiness();
  let col=document.querySelector(".col.left");
  if(col)col.scrollTop=0;
}
function wizardNext(){if(_wizardStep<WIZARD_STEPS)showWizard(_wizardStep+1);else runCheck();}
function wizardPrev(){showWizard(_wizardStep-1);}
function _updateReadiness(){
  let sels=_visibleSelects(),answered=sels.filter(s=>s.value).length,total=sels.length;
  let pct=total?Math.round(answered*100/total):0;
  let hitl=document.getElementById("hitlToggle")&&document.getElementById("hitlToggle").checked;
  let llm=document.getElementById("llmToggle")&&document.getElementById("llmToggle").checked;
  let mats=Array.from(document.querySelectorAll("textarea[name^='input_']")).filter(t=>t.value.trim()).length;
  let files=_uploadedFiles.length;
  let company=((document.getElementById("company")||{}).value||"").trim();
  let domCount=_activeDomains().length,domTotal=_domainBoxes().length;
  let el=document.getElementById("runSummary");
  if(el){
    let ok=v=>v?'<span style="color:#0f6e56">✓</span>':'<span style="color:#dc2626">!</span>';
    el.innerHTML=`<b>运行前检查清单</b><br>`+
      `${ok(company)} 公司名称：${_esc(company||"未填写")}<br>`+
      `${ok(domCount>0)} 检查域：${domCount}/${domTotal} 个<br>`+
      `${ok(pct>=30)} 问卷覆盖：${answered}/${total}（${pct}%）${pct<30?" — 低于 30% 只会判「无法评定」":""}<br>`+
      `${ok(mats>0||files>0)} 输入材料：已填 ${mats} 项${files?`，待解析文件 ${files} 个`:""}<br>`+
      `人工确认：<b>${hitl?"开启":"关闭"}</b> ｜ 外部模型：<b>${llm?"开启（材料将发送至外部）":"关闭"}</b>`;
  }
  let hint=document.getElementById("wizardHint");
  if(hint)hint.textContent=`已答 ${answered}/${total}（${pct}%）· 人工确认 ${hitl?"开":"关"} · 外部模型 ${llm?"开":"关"}`;
}

// ---- 中栏真实进度：start + 轮询 ----
function _setLive(text){let el=document.getElementById("liveProgress");if(el)el.innerHTML=text;}
function _paintProgress(step,phase){
  STEPS.forEach(([k],i)=>{
    let d=document.getElementById("dot-"+k);if(!d)return;
    d.classList.remove("active");
    if(i<step||(i===step&&phase==="done"))d.classList.add("done");
    if(i===step&&phase!=="done")d.classList.add("active");
  });
}
async function _pollProgress(taskId){
  let started=Date.now();
  while(true){
    await new Promise(r=>setTimeout(r,700));
    let r=await fetch("/api/check/progress/"+taskId);
    let j=await readJson(r);
    if(j.error)throw new Error(j.error);
    if(j.result)return j.result;
    if(j.status==="failed")throw new Error(j.error||"检查失败");
    let step=Number(j.step||0),node=j.node||"",phase=j.phase||"";
    _paintProgress(step,phase);
    let label=(STEPS[step]?STEPS[step][0]+" "+STEPS[step][1]:"准备中");
    _setLive(`<span class="loading"></span> ${label}${node?" · "+node:""}（${j.elapsed_s||0}s）`);
    if(Date.now()-started>10*60*1000)throw new Error("检查超时（10 分钟）");
  }
}

async function loadPending(){
  try{
    let r=await fetch("/api/check/hitl/pending");
    let j=await readJson(r);
    let list=j.pending||[];
    let banner=document.getElementById("pendingBanner");
    let btn=document.getElementById("btnPending");
    if(btn){btn.style.display=list.length?"inline-block":"none";}
    let cnt=document.getElementById("pendingCount");if(cnt)cnt.textContent=list.length;
    if(!list.length){banner.style.display="none";return}
    banner.style.display="block";
    banner.innerHTML=`<b>有 ${list.length} 个待人工确认的检查</b>`+list.map(p=>
      `<div class="pending-row"><span>${p.company||"未命名"} · ${(p.created_at||"").replace("T"," ")}</span>
       <button class="small" onclick="resumePending('${p.thread_id}')">继续确认</button>
       <button class="small secondary" onclick="cancelPending('${p.thread_id}')">放弃</button></div>`).join("");
  }catch(e){}
}
async function resumePending(tid){
  try{
    let r=await fetch("/api/check/hitl/pending/"+encodeURIComponent(tid));
    let j=await readJson(r);
    if(j.error){toast(j.error,"err");return}
    _hitlThread=tid;
    _renderHitl(j.interrupts||[]);
    document.getElementById("hitlPanel").scrollIntoView({behavior:"smooth",block:"center"});
    toast("已载入待确认任务："+(j.company||tid),"ok");
  }catch(e){toast("加载待确认任务失败："+e.message,"err")}
}
async function cancelPending(tid){
  if(!confirm("确认放弃该待确认任务？服务端会标记为已放弃。"))return;
  try{
    let r=await fetch("/api/check/hitl/cancel",{method:"POST",
      headers:{"Content-Type":"application/json"},
      body:JSON.stringify({thread_id:tid})});
    let j=await readJson(r);
    if(j.error){toast(j.error,"err");return}
    toast("已放弃待确认任务","ok");
    loadPending();
  }catch(e){toast(e.message,"err")}
}

// 加载状态
fetch("/api/status").then(r=>r.json()).then(s=>{
  let b=document.getElementById("statusBar");
  let llmTxt = s.llm_enabled ? (s.llm_available?'<span class="badge ok">外部模型 可用</span>':'<span class="badge warn">外部模型 无key</span>')
                             : '<span class="badge warn">外部模型 关闭</span>';
  b.innerHTML=(s.langgraph?'<span class="badge ok">LangGraph</span> ':'<span class="badge warn">No Graph</span> ')+
    llmTxt+' '+(s.upload?'<span class="badge ok">Upload</span>':'')+
    ` <span style="font-size:11px;opacity:.75">v${s.version}</span>`;
  let lt=document.getElementById("llmToggle");
  if(lt){
    lt.disabled = !s.llm_enabled;
    let st=document.getElementById("llmState");
    if(st) st.textContent = s.llm_enabled ? (s.llm_available?"服务端已开启，勾选后本次检查会调用外部模型":"服务端已开启但缺少 API key") : "服务端未开启（LLM_ENABLED=0），无法调用外部模型";
  }
}).catch(()=>{});

function renderSteps(){
  document.getElementById("steps").innerHTML=STEPS.map(([k,v])=>
    `<div class="step"><span class="dot" id="dot-${k}"></span>${k} ${v}</div>`).join("");
}
function light(on){STEPS.forEach(([k],i)=>{if(i<=on)document.getElementById("dot-"+k).classList.add("done")})}
function _docAvailable(k){
  return !!((window._docs_html&&window._docs_html[k])||(window._docs&&window._docs[k]));
}
function renderResultNav(){
  let nav=document.getElementById("resultNav");
  if(!nav)return;
  let html="";
  DOC_GROUPS.forEach(([gname,items])=>{
    html+=`<div class="rgroup">${gname}</div>`;
    items.forEach(([k,v])=>{
      let cls="ritem"+(k===_current?" active":"")+(_docAvailable(k)?"":" missing");
      html+=`<button type="button" class="${cls}" data-k="${k}" onclick="showDoc('${k}')">${v}</button>`;
    });
  });
  nav.innerHTML=html;
}
// 兼容旧调用（_applyResult/_finishHitl 里调 renderTabs）
function renderTabs(){renderResultNav();}
function _buildToc(){
  let el=document.getElementById("doc"),toc=document.getElementById("toc");
  if(!el||!toc)return;
  let hs=Array.from(el.querySelectorAll("h2,h3"));
  if(hs.length<2){toc.style.display="none";toc.innerHTML="";return;}
  let html="";
  hs.forEach((h,i)=>{
    let id="sec-"+(i+1); h.id=id;
    let text=h.textContent.replace(/^[一二三四五六七八九十百]+、/,"").trim();
    html+=`<a href="#${id}" style="padding-left:${h.tagName==="H3"?"10px":"0"}" onclick="event.preventDefault();document.getElementById('${id}').scrollIntoView({behavior:'smooth',block:'start'});return false;">${_esc(text)}</a>`;
  });
  toc.innerHTML=html; toc.style.display="block";
}
function showDoc(k){
  _current=k;
  renderResultNav();
  let title=(DOCS.find(x=>x[0]===k)||[])[1]||k;
  let tb=document.getElementById("docToolbar");
  if(tb)tb.style.display=(window._docs_html||window._docs)?"flex":"none";
  let dt=document.getElementById("docTitle");if(dt)dt.textContent=title;
  let el=document.getElementById("doc");
  if(!el)return;
  if(window._docs_html&&window._docs_html[k]){
    el.classList.add("rendered");
    el.innerHTML=window._docs_html[k];
  }else if(window._docs&&window._docs[k]){
    el.classList.remove("rendered");
    el.textContent=window._docs[k];
  }else{
    el.classList.remove("rendered");
    el.textContent="（未生成）";
  }
  el.style.setProperty("--doc-font",(13*_docScale).toFixed(1)+"px");
  _buildToc();
}
function docCopy(){
  let text=(window._docs&&window._docs[_current])||"";
  if(!text){toast("当前文档为空","err");return}
  let done=()=>toast("已复制到剪贴板","ok");
  if(navigator.clipboard&&navigator.clipboard.writeText){
    navigator.clipboard.writeText(text).then(done).catch(()=>_fallbackCopy(text,done));
  }else{_fallbackCopy(text,done);}
}
function _fallbackCopy(text,done){
  let ta=document.createElement("textarea");ta.value=text;document.body.appendChild(ta);
  ta.select();try{document.execCommand("copy");done();}catch(e){toast("复制失败，请手动选择","err");}
  ta.remove();
}
function docDownload(fmt){
  if(!_currentCaseId){toast("请先运行检查","err");return}
  window.location.href="/api/export/"+_currentCaseId+"/doc/"+encodeURIComponent(_current)+"?format="+fmt;
}
function printDoc(){window.print();}
function docFont(delta){
  _docScale=Math.min(1.6,Math.max(0.8,Math.round((_docScale+delta)*10)/10));
  let el=document.getElementById("doc");
  if(el)el.style.setProperty("--doc-font",(13*_docScale).toFixed(1)+"px");
  toast("正文字号 "+Math.round(13*_docScale)+"px");
}

function handleDocFiles(files){
  _uploadedFiles=Array.from(files);
  document.getElementById("docFileList").innerHTML=_uploadedFiles.map(f=>
    `<span>${f.name} (${(f.size/1024).toFixed(0)}KB)</span>`).join("");
  document.getElementById("btnParse").style.display=_uploadedFiles.length?"block":"none";
}

// 拖拽
let dropZone=document.getElementById("docDropZone");
dropZone.addEventListener("dragover",e=>{e.preventDefault();dropZone.classList.add("dragover")});
dropZone.addEventListener("dragleave",()=>dropZone.classList.remove("dragover"));
dropZone.addEventListener("drop",e=>{
  e.preventDefault();dropZone.classList.remove("dragover");
  handleDocFiles(e.dataTransfer.files);document.getElementById("docInput").files=e.dataTransfer.files;
});

async function generateOutline(){
  let btn=document.getElementById("btnOutline");
  btn.disabled=true;btn.innerHTML='<span class="loading"></span>生成中…';
  let info={
    company:document.getElementById("company").value,
    business_type:document.getElementById("business_type").value,
    main_business:document.getElementById("main_business").value,
    employee_count:document.getElementById("employee_count").value,
    annual_revenue:document.getElementById("annual_revenue").value,
    org_structure:document.getElementById("org_structure").value,
    platforms:Array.from(document.querySelectorAll("input[name=platforms]:checked")).map(c=>c.value),
    markets:Array.from(document.querySelectorAll("input[name=markets]:checked")).map(c=>c.value),
  };
  try{
    let r=await fetch("/api/interview/outline",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(info)});
    let j=await r.json();
    let prev=document.getElementById("outlinePreview");
    prev.style.display="block";
    if(j.error){prev.innerHTML=`<span style="color:red">${j.error}</span>`;return}
    let o=j.outline;
    let html=`<b>访谈目标：</b>${o.interview_objective||""}<br><b>建议对象：</b>${(o.interviewees||[]).join("、")}<br><br>`;
    (o.outline||[]).forEach(sec=>{
      html+=`<b>${sec.coso_element}</b><br>`;
      (sec.questions||[]).forEach((q,i)=>html+=`${i+1}. <b>${q.q}</b> <span style="color:#9ca3af">→ ${q.target}</span><br>`);
      html+="<br>";
    });
    prev.innerHTML=html;
  }catch(e){document.getElementById("outlinePreview").innerHTML=`<span style="color:red">生成失败: ${e}</span>`;document.getElementById("outlinePreview").style.display="block"}
  finally{btn.disabled=false;btn.textContent="生成访谈提纲"}
}

// ---- HITL 人工确认流程（W0-R2）----
let _hitlThread=null;
function buildFormData(){
  let fd=new FormData();
  fd.set("company",document.getElementById("company").value);
  fd.set("business_type",document.getElementById("business_type").value);
  fd.set("main_business",document.getElementById("main_business").value);
  fd.set("employee_count",document.getElementById("employee_count").value);
  fd.set("annual_revenue",document.getElementById("annual_revenue").value);
  fd.set("org_structure",document.getElementById("org_structure").value);
  fd.set("interview_text",document.getElementById("interviewText").value);
  fd.set("has_existing_system",document.querySelector("input[name=has_existing_system]").checked?"on":"");
  document.querySelectorAll("input[name=platforms]:checked").forEach(c=>fd.append("platforms",c.value));
  document.querySelectorAll("input[name=markets]:checked").forEach(c=>fd.append("markets",c.value));
  // 问卷字段：由插件题库动态生成，遍历 q_ 前缀的 select
  // 只提交处于已勾选检查域内的题目，未勾选域的回答不参与结论
  document.querySelectorAll("select[name^='q_']").forEach(e=>{
    let dom=e.closest("details[data-domain]");
    let on=dom?dom.getAttribute("data-on")!=="0":true;
    if(on && e.value) fd.set(e.name, e.value);
  });
  // 检查域（未勾选任何域时视为全部）
  let doms=[];
  document.querySelectorAll("input[name=check_domains]").forEach(c=>{if(c.checked)doms.push(c.value)});
  doms.forEach(d=>fd.append("check_domains",d));
  // 行业标准输入资料
  ["org_chart","job_description","policy_manual","business_process","major_decision_rules",
   "contract_registry","asset_inventory","budget_execution","bank_reconciliation",
   "prior_ic_report","audit_reports","board_minutes","prior_defect_log"]
   .forEach(n=>{let e=document.querySelector(`textarea[name=input_${n}]`);if(e)fd.set(`input_${n}`,e.value)});
  _uploadedFiles.forEach(f=>fd.append("files",f));
  // 外部模型：只有用户明确勾选才随请求发送（服务端还会用 LLM_ENABLED 再拦一次）
  let lt=document.getElementById("llmToggle");
  if(lt&&lt.checked)fd.set("use_llm","1");
  return fd;
}

function _toggleDomain(pid,on){
  let d=document.getElementById("dom-"+pid);
  if(!d)return;
  d.setAttribute("data-on",on?"1":"0");
  d.style.display=on?"":"none";
  d.querySelectorAll("select[name^='q_']").forEach(e=>{if(!on)e.value=""});
  updateCounters();
}

function _esc(s){return String(s==null?"":s).replace(/[&<>"']/g,m=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[m]))}
function _hasKeys(rows,keys){return (rows||[]).some(r=>r&&keys.some(k=>r[k]!==undefined))}
function _table(cols,rows){
  if(!rows||!rows.length)return "";
  let head=cols.map(c=>`<th>${_esc(c[1])}</th>`).join("");
  let body=rows.map(r=>"<tr>"+cols.map(c=>`<td>${_esc(r[c[0]])}</td>`).join("")+"</tr>").join("");
  return `<table class="hitl-table"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table>`;
}
function _hitlSelects(row, withSeverity, current){
  // W9 修复：等级下拉必须预选"引擎原等级"，否则点通过时会被动改级
  let sev = withSeverity
    ? `<select data-hitl-severity style="font-size:11px">`+
      ["重大","重要","一般"].map(x=>`<option value="${x}"${current&&String(current).indexOf(x)>=0?" selected":""}>${x}</option>`).join("")+`</select>`
    : "";
  let act = `<select data-hitl-action style="font-size:11px"><option value="approve">通过</option><option value="reject">驳回</option></select>`;
  return sev + act;
}
function _renderHitl(interrupts){
  let box=document.getElementById("hitlPanel"),c=document.getElementById("hitlContent");
  box.style.display="block";
  c.innerHTML=(interrupts||[]).map(it=>{
    let p=it&&it.value!==undefined?it.value:it;
    let d=p&&p.decision_point?p.decision_point:"决策点";
    let note=p&&p.note?`<div style="color:#92400e;margin-top:4px">${_esc(p.note)}</div>`:"";
    let body="";
    if(p&&_hasKeys(p.findings,["id","risk_id","area","description"])){
      body+=`<table class="hitl-table"><thead><tr><th>#</th><th>编号</th><th>领域</th><th>控制发现</th><th>决策</th></tr></thead><tbody>`+
        p.findings.map((r,i)=>`<tr data-hitl-index="${i}"><td>${i+1}</td><td>${_esc(r.risk_id||r.id||"")}</td><td>${_esc(r.area||"")}</td><td>${_esc((r.description||"").slice(0,90))}</td><td>${_hitlSelects()}</td></tr>`).join("")+
        `</tbody></table>`;
    }
    if(p&&_hasKeys(p.defect_table,["id","area","severity","description"])){
      body+=`<table class="hitl-table"><thead><tr><th>#</th><th>编号</th><th>领域</th><th>等级（可改）</th><th>描述</th><th>决策</th></tr></thead><tbody>`+
        p.defect_table.map((r,i)=>`<tr data-hitl-index="${i}"><td>${i+1}</td><td>${_esc(r.id||"")}</td><td>${_esc(r.area||"")}</td><td>${_hitlSelects(true, r.severity)}</td><td>${_esc((r.description||"").slice(0,90))}</td></tr>`).join("")+
        `</tbody></table>`;
    }
    if(p&&_hasKeys(p.measures,["id","measure","responsible","deadline"])){
      body+=`<table class="hitl-table"><thead><tr><th>#</th><th>编号</th><th>整改措施</th><th>责任</th><th>时限</th><th>决策</th></tr></thead><tbody>`+
        p.measures.map((r,i)=>`<tr data-hitl-index="${i}"><td>${i+1}</td><td>${_esc(r.id||"")}</td><td>${_esc((r.measure||"").slice(0,90))}</td><td>${_esc(r.responsible||"")}</td><td>${_esc(r.deadline||"")}</td><td>${_hitlSelects()}</td></tr>`).join("")+
        `</tbody></table>`;
    }
    if(p&&p.summary){
      let s=p.summary;
      body+=`<div class="hint" style="margin:4px 0">统计：重大 ${s["重大缺陷"]??0} ｜ 重要 ${s["重要缺陷"]??0} ｜ 一般 ${s["一般缺陷"]??0}</div>`;
    }
    if(!body) body=`<pre style="white-space:pre-wrap;font-size:11px">${_esc(JSON.stringify(p,null,1))}</pre>`;
    return `<div style="margin-bottom:12px"><b>${_esc(d)}</b>${note}${body}</div>`;
  }).join("")||"（无内容）";
}
function _collectHitlItems(){
  let items=[];
  document.querySelectorAll("#hitlContent tr[data-hitl-index]").forEach(tr=>{
    let idx=Number(tr.getAttribute("data-hitl-index"));
    let act=(tr.querySelector("[data-hitl-action]")||{}).value||"approve";
    let sevEl=tr.querySelector("[data-hitl-severity]");
    let it={index:idx, action:act};
    if(sevEl&&sevEl.value&&act==="approve")it.severity=sevEl.value;
    items.push(it);
  });
  return items;
}
function _summaryHtml(s){
  let eff=s.effectiveness||"未评级";
  let effColor=eff==="有效"?"#0f6e56":eff==="一般"?"#92400e":"#dc2626";
  let llmBadge=s.llm_used?'<span class="badge warn">本次已调用外部模型</span>':'<span class="badge ok">未调用外部模型</span>';
  let sc=s.schema_checks;
  let schemaBadge=sc?` <span class="badge ${sc.failed?"warn":"ok"}">契约校验 ${sc.passed}/${sc.checked}${sc.failed?` · ${sc.failed} 失败`:""}${sc.skipped?` · 跳过 ${sc.skipped}`:""}</span>`:"";
  let sf=s.safety, safetyBadge="";
  if(sf){
    let cs=sf.critic_status?`复核 ${sf.critic_status}`+(sf.critic_score!=null?` ${sf.critic_score}/10`:""):"未复核";
    let cls=(sf.critic_status==="rejected"||sf.critic_status==="escalate_to_human"||!sf.gate_passed||!sf.policy_passed||sf.critic_requires_human)?"warn":"ok";
    safetyBadge=` <span class="badge ${cls}">${_esc(cs)}${sf.critic_requires_human?" · 升人工":""}</span>`;
    if(!sf.sealed)safetyBadge+=` <span class="badge warn">未封印</span>`;
  }
  return `公司：<b>${_esc(s.company||"")}</b> ｜ 有效性：<b style="color:${effColor}">${_esc(eff)}</b> ${llmBadge}${schemaBadge}${safetyBadge}<br>`+
    `发现 <b>${s.findings??0}</b> 项 → 重大 <b>${s.major??0}</b>/重要 <b>${s.important??0}</b>/一般 <b>${s.general??0}</b> ｜ `+
    `整改闭环 <b>${s.verification_closed??0}/${s.verification_total??0}</b> ｜ 政策待办 <b>${s.policy_count??0}</b> ｜ 内控制度：<b>${s.ic_built?"已生成":"不适用"}</b>`+
    `<div style="margin-top:6px;font-size:12px;color:#4b5563;border-top:1px dashed #d1d5db;padding-top:6px">`+
    `产出质量 <b style="color:${(s.quality_score||0)>=80?'#0f6e56':(s.quality_score||0)>=60?'#92400e':'#dc2626'}">${s.quality_score!=null?s.quality_score+' 分':'—'}</b>`+
    `（${_esc(s.quality_verdict||"未评估")}） ｜ 内控健全度 <b>${s.health_score!=null?s.health_score:'未出分'}</b>`+
    ` ｜ 风险指数 <b>${s.risk_index!=null?s.risk_index:'未出分'}</b>`+
    `<br><span style="color:#6b7280">分数仅反映本次检查的可核验程度，不代表被检查方内控的实际水平。</span></div>`;
}
function _applyResult(j){
  window._docs=j.docs||{}; window._docs_html=j.docs_html||null;
  if(j.case_id)_currentCaseId=j.case_id;
  let s=j.summary||{};
  document.getElementById("summary").style.display="block";
  document.getElementById("summary").innerHTML=_summaryHtml(s);
  document.getElementById("exportBar").style.display="flex";
  document.getElementById("caseIdLabel").textContent="案例ID: "+String(_currentCaseId||"").substring(0,8);
  document.getElementById("evidencePanel").style.display="block";
  if(_currentCaseId)loadEvidence(_currentCaseId);
  light(8);_current="report";renderTabs();showDoc("report");
  try{saveDraft();}catch(e){}
}

async function runCheckHitl(){
  _hitlThread=null;
  resetResult();
  setRunBusy(true,"启动人工确认…");
  document.getElementById("doc").textContent="检查中（人工确认模式）…";
  try{
    let fd=buildFormData();
    let r=await fetch("/api/check/hitl",{method:"POST",body:fd});
    let j=await readJson(r);
    if(j.error)throw new Error(j.error);
    if(j.status==="completed"){_finishHitl(j);return}
    _hitlThread=j.thread_id;
    _renderHitl(j.interrupts);
    document.getElementById("doc").textContent="已暂停，等待人工确认（见左侧「待人工确认」面板）";
    document.getElementById("hitlPanel").scrollIntoView({behavior:"smooth",block:"center"});
    loadPending();
  }catch(e){
    document.getElementById("doc").textContent="启动失败："+e.message;
    toast("启动失败："+e.message,"err");
  }finally{setRunBusy(false);}
}

async function confirmHitl(){
  if(!_hitlThread)return;
  let comment=document.getElementById("hitlComment").value.trim();
  let items=_collectHitlItems();
  // W6：记录操作人（当前无账号体系，先记本机操作员；W9+ 账号体系后可换成登录名）
  let operator=(document.getElementById("hitlOperator")||{}).value||"本机操作员";
  let decision=items.length
    ? {action:"items", comment:comment, operator:operator, items:items}
    : {action:"approved", comment:comment, operator:operator};
  document.getElementById("doc").textContent="提交决策，继续推进…";
  try{
    let r=await fetch("/api/check/hitl/resume",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({thread_id:_hitlThread,decision:decision})});
    let j=await readJson(r);
    if(j.error)throw new Error(j.error);
    if(j.status==="completed"){_finishHitl(j);loadPending();return}
    _renderHitl(j.interrupts);document.getElementById("hitlComment").value="";
    toast("已确认，进入下一个决策点","ok");
  }catch(e){
    document.getElementById("doc").textContent="恢复失败："+e.message;
    toast("恢复失败："+e.message,"err");
  }
}

async function abandonHitl(){
  let tid=_hitlThread;
  _hitlThread=null;
  document.getElementById("hitlPanel").style.display="none";
  if(tid){
    try{ await fetch("/api/check/hitl/cancel",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({thread_id:tid})}); }catch(e){}
  }
  document.getElementById("doc").textContent="已放弃本次人工确认流程。";
  loadPending();
}

function _finishHitl(j){
  document.getElementById("hitlPanel").style.display="none";
  document.getElementById("hitlComment").value="";
  let result=j.result||{};
  window._docs=result.docs||{};
  window._docs_html=result.docs_html||{};
  // HITL 完成路径此前不写 case_id/证据面板，导致跑完点导出弹"请先运行检查"
  if(j.case_id){_currentCaseId=j.case_id;}
  else if(result.case_id){_currentCaseId=result.case_id;}
  let s=result.summary||{};
  document.getElementById("summary").style.display="block";
  document.getElementById("summary").innerHTML=_summaryHtml(s);
  document.getElementById("exportBar").style.display="flex";
  document.getElementById("caseIdLabel").textContent="案例ID: "+String(_currentCaseId||"").substring(0,8);
  document.getElementById("evidencePanel").style.display="block";
  if(_currentCaseId)loadEvidence(_currentCaseId);
  light(8);_current="report";renderTabs();showDoc("report");
  toast("人工确认流程完成","ok");
}

async function runCheck(){
  let hitlOn=document.getElementById("hitlToggle")&&document.getElementById("hitlToggle").checked;
  if(hitlOn){return runCheckHitl()}

  resetResult();
  setRunBusy(true,"检查中…");
  let llmOn=document.getElementById("llmToggle")&&document.getElementById("llmToggle").checked&&LLM_SERVER_ENABLED;
  document.getElementById("llmStatus").innerHTML=llmOn
    ? '<span class="loading"></span> 已开启外部模型，分析中…'
    : '<span class="loading"></span> 本地规则引擎运行中（未调用外部模型）…';
  _setLive('<span class="loading"></span> 正在启动检查…');
  try{
    let fd=buildFormData();
    // 2.2.0：走异步任务 + 轮询，中栏 S0–S8 显示真实节点进度
    let r=await fetch("/api/check/start",{method:"POST",body:fd});
    let j=await readJson(r);
    if(j.error)throw new Error(j.error);
    let result=await _pollProgress(j.task_id);
    _applyResult(result);
    _setLive("✅ 检查完成（耗时见汇总）");
    document.getElementById("llmStatus").textContent="分析完成";
    toast("检查完成","ok");
  }catch(e){
    let el=document.getElementById("doc");
    el.classList.remove("rendered");
    el.innerHTML='<div style="color:#b91c1c">检查失败：'+_esc(e.message)+'</div>'+
      '<div style="margin-top:8px"><button type="button" class="small" onclick="runCheck()">重试</button>'+
      '<span class="hint" style="margin-left:8px">可修改左侧内容后重试；案例不会写入。</span></div>';
    document.getElementById("llmStatus").textContent="失败";
    _setLive("❌ "+e.message);
    toast("检查失败："+e.message,"err");
  }finally{setRunBusy(false);}
}
// ── 智能预填 ──
async function autoPrefill(){
  let bt=document.getElementById("business_type").value;
  if(!bt) return;
  let hint=document.getElementById("prefillHint");
  hint.style.display="block";
  hint.innerHTML='<span class="loading"></span>正在加载预填模板…';
  try{
    let r=await fetch("/api/prefill?business_type="+encodeURIComponent(bt));
    let j=await r.json();
    if(j.error){hint.innerHTML='<span style="color:red">'+j.error+'</span>';return}

    // 基础信息
    _fillVal("main_business",j.main_business);
    _fillVal("employee_count",j.employee_count);
    _fillVal("annual_revenue",j.annual_revenue);
    _fillVal("org_structure",j.org_structure);

    // 平台
    if(j.platforms&&j.platforms.length){
      document.querySelectorAll("input[name=platforms]").forEach(c=>{
        c.checked=j.platforms.includes(c.value);
        if(c.checked)c.closest("label").classList.add("prefill-flash");
      });
    }
    // 市场
    if(j.markets&&j.markets.length){
      document.querySelectorAll("input[name=markets]").forEach(c=>{
        c.checked=j.markets.includes(c.value);
        if(c.checked)c.closest("label").classList.add("prefill-flash");
      });
    }

    // 检查域：模板只预填了部分域的题目，本次即按这些域的专项检查下结论
    let doms=j.check_domains||[];
    if(doms.length){
      document.querySelectorAll("input[name=check_domains]").forEach(c=>{
        let on=doms.includes(c.value);
        c.checked=on; _toggleDomain(c.value,on);
      });
    }

    // 问卷：使用服务端归一化后的取值（模板原文可能是"未注册"等自由文本，
    // 与表单的"是/否"选项不一一对应，故由服务端按规则极性归一化后下发）
    let q=j.questionnaire_preset||{};
    document.querySelectorAll("select[name^='q_']").forEach(e=>{
      let k=e.name.slice(2);
      if(q[k]){e.value=q[k];e.classList.add("prefill-flash")}
    });

    // 输入资料13项
    let m=j.input_materials||{};
    ["org_chart","job_description","policy_manual","business_process","major_decision_rules",
     "contract_registry","asset_inventory","budget_execution","bank_reconciliation",
     "prior_ic_report","audit_reports","board_minutes","prior_defect_log"]
     .forEach(n=>{let e=document.querySelector(`textarea[name=input_${n}]`);if(e&&m[n]){e.value=m[n];e.classList.add("prefill-flash")}});

    // 常见弱点提示
    let w=j.common_weaknesses||[];
    if(w.length){
      hint.style.background="#fff7ed";hint.style.borderColor="#fed7aa";
      hint.innerHTML='<b style="color:#c2410c">该行业常见内控弱点：</b><br>'+
        w.map(x=>'• '+x).join('<br>')+
        '<br><span style="color:#9ca3af;margin-top:4px;display:block">已根据行业特征预填表单，请根据实际情况微调。</span>';
    }else{
      hint.style.display="none";
    }
    // 清除闪烁
    setTimeout(()=>document.querySelectorAll(".prefill-flash").forEach(e=>e.classList.remove("prefill-flash")),1500);
  }catch(e){
    hint.innerHTML='<span style="color:red">预填失败: '+e+'</span>';
  }
}
function _fillVal(id,val){let e=document.getElementById(id);if(e&&val){e.value=val;e.classList.add("prefill-flash")}}

// ── 导出 ──
function exportWord(){
  if(!_currentCaseId){alert("请先运行检查");return}
  window.location.href="/api/export/"+_currentCaseId+"?format=word";
}
function exportExcel(kind){
  if(!_currentCaseId){toast("请先运行检查","err");return}
  window.location.href="/api/export/"+_currentCaseId+"/excel?kind="+encodeURIComponent(kind);
}
function exportPrint(){
  if(!_currentCaseId){alert("请先运行检查");return}
  window.open("/api/export/"+_currentCaseId+"?format=html","_blank");
}

// ── 历史案例 ──
async function loadHistory(){
  try{
    let r=await fetch("/api/cases");
    let j=await r.json();
    let cases=j.cases||[];
    let modal=document.createElement("div");
    modal.className="modal-bg";
    modal.onclick=e=>{if(e.target===modal)modal.remove()};
    let html='<div class="modal"><h3 style="margin-top:0">历史检查案例</h3>';
    if(cases.length===0){
      html+='<p style="color:#9ca3af">暂无保存的案例。完成检查后会自动存档。</p>';
    }else{
      cases.forEach(c=>{
        let effColor=c.effectiveness==='有效'?'#0f6e56':c.effectiveness==='一般'?'#92400e':'#dc2626';
        html+=`<div class="case-row" onclick="openCase('${c.id}')">
          <div>
            <b>${c.company}</b> <span style="font-size:11px;color:#9ca3af">${c.business_type||""}</span><br>
            <span style="font-size:11px;color:${effColor}">${c.effectiveness||"未评级"}</span> ·
            发现 ${c.findings_count} 项 (重大${c.major_count}/重要${c.important_count}/一般${c.general_count})
            · ${c.created_at?c.created_at.substring(0,10):""}
          </div>
          <span style="display:flex;gap:4px">
            <button class="small" onclick="event.stopPropagation();compareWith('${c.id}')">对比</button>
            <button class="small" onclick="event.stopPropagation();window.open('/api/export/${c.id}?format=html','_blank')">导出</button>
            <button class="small" onclick="event.stopPropagation();deleteCase('${c.id}',this)">删除</button>
          </span>
        </div>`;
      });
    }
    html+='</div>';
    modal.innerHTML=html;
    document.body.appendChild(modal);
  }catch(e){alert("加载失败: "+e)}
}
async function openCase(caseId){
  // W6：在工作台内重开历史案例（不是新窗口看 HTML 导出）
  try{
    let r=await fetch("/api/cases/"+caseId);
    let j=await readJson(r);
    if(j.error){toast(j.error,"err");return}
    window._docs=j.docs_json||{};
    window._docs_html=j.docs_html||{};
    _currentCaseId=caseId;
    let result=j.result_json||{};
    let summary=result.summary||{};
    document.getElementById("summary").style.display="block";
    document.getElementById("summary").innerHTML=_summaryHtml(summary);
    document.getElementById("exportBar").style.display="flex";
    document.getElementById("caseIdLabel").textContent="案例ID: "+String(caseId).substring(0,8);
    document.getElementById("evidencePanel").style.display="block";
    loadEvidence(caseId);
    light(8);_current="report";renderTabs();showDoc("report");
    document.querySelectorAll(".modal-bg").forEach(m=>m.remove());
    toast("已在工作台打开历史案例（可继续看证据/导出/对比）","ok");
  }catch(e){toast("打开案例失败："+e.message,"err")}
}
async function deleteCase(caseId,btn){
  if(!confirm("确认删除此案例？"))return;
  try{
    await fetch("/api/cases/"+caseId,{method:"DELETE"});
    btn.closest(".case-row").remove();
  }catch(e){alert("删除失败: "+e)}
}

// ── 文档解析 ──
async function parseUploadedFiles(){
  if(_uploadedFiles.length===0)return;
  let btn=document.getElementById("btnParse");
  btn.disabled=true;btn.innerHTML='<span class="loading"></span>解析中…';
  let filled={};
  for(let f of _uploadedFiles){
    try{
      let fd=new FormData();fd.append("file",f);
      let r=await fetch("/api/parse",{method:"POST",body:fd});
      let j=await r.json();
      if(j.error){console.warn(f.name+"解析失败:",j.error);continue}
      let matches=j.matches||{};
      for(let key in matches){
        if(key==="_raw_text")continue;
        let ta=document.querySelector('textarea[name=input_'+key+']');
        if(ta&&matches[key]){
          ta.value=matches[key].substring(0,500);
          ta.classList.add("prefill-flash");
          filled[key]=true;
        }
      }
    }catch(e){console.error("parse error:",e)}
  }
  let count=Object.keys(filled).length;
  btn.disabled=false;btn.textContent="解析文件 → 自动填充输入材料";
  if(count>0){
    alert("已解析 "+count+" 项输入材料，请检查并补充。");
    setTimeout(()=>document.querySelectorAll(".prefill-flash").forEach(e=>e.classList.remove("prefill-flash")),1500);
  }else{
    alert("未能自动匹配输入材料字段。文件内容已记录，可在下方手动填写。");
  }
}

// ── 证据管理 ──
async function loadEvidence(caseId){
  if(!caseId)return;
  try{
    let r=await fetch("/api/evidence/"+caseId);
    let j=await r.json();
    let list=j.evidence||[];
    let el=document.getElementById("evidenceList");
    if(list.length===0){
      el.innerHTML='<span style="color:#9ca3af">暂无证据文件。点击「+ 上传证据」添加。</span>';
    }else{
      el.innerHTML=list.map(ev=>
        `<div class="evidence-item">
          <a href="/api/evidence/${ev.id}/download" target="_blank" style="color:#0c447c;text-decoration:none">${ev.filename}</a>
          <span style="color:#9ca3af">(${(ev.file_size/1024).toFixed(0)}KB · ${ev.file_type||"?"})</span>
          ${ev.finding_ref?'<span style="color:#9ca3af">→ '+ev.finding_ref+'</span>':''}
          <button class="small" style="margin-left:auto" onclick="deleteEvidence('${ev.id}')">删除</button>
        </div>`).join("");
    }
  }catch(e){console.error("loadEvidence error:",e)}
}
async function showEvidenceUpload(){
  if(!_currentCaseId){toast("请先运行检查","err");return}
  let options='<option value="">（不关联）</option>';
  try{
    let r=await fetch("/api/cases/"+_currentCaseId);
    let j=await readJson(r);
    let defects=((j.result_json||{}).defect_table)||[];
    options+=defects.map(d=>`<option value="${_esc(d.id||"")}">${_esc(d.id||"")} ${_esc(((d.area||"")+' '+(d.description||"")).slice(0,28))}</option>`).join("");
  }catch(e){}
  let modal=document.createElement("div");
  modal.className="modal-bg";
  modal.onclick=e=>{if(e.target===modal)modal.remove()};
  modal.innerHTML=`<div class="modal">
    <h3 style="margin-top:0">上传证据文件</h3>
    <p style="font-size:12px;color:#6b7280">支持截图、签字件、系统导出等。可关联到特定缺陷编号（来自本次检查结果）。</p>
    <input type="file" id="evFile" style="margin:8px 0">
    <label>关联缺陷（可选）</label>
    <select id="evFindingRef">${options}</select>
    <label>描述</label>
    <input id="evDesc" placeholder="证据说明">
    <button onclick="uploadEvidence()">上传</button>
  </div>`;
  document.body.appendChild(modal);
}
async function uploadEvidence(){
  let f=document.getElementById("evFile").files[0];
  if(!f){alert("请选择文件");return}
  let fd=new FormData();
  fd.append("file",f);
  fd.append("finding_ref",document.getElementById("evFindingRef").value);
  fd.append("description",document.getElementById("evDesc").value);
  try{
    let r=await fetch("/api/evidence/"+_currentCaseId,{method:"POST",body:fd});
    let j=await r.json();
    if(j.error){alert("上传失败: "+j.error);return}
    document.querySelector(".modal-bg").remove();
    loadEvidence(_currentCaseId);
  }catch(e){alert("上传失败: "+e)}
}
async function deleteEvidence(evId){
  if(!confirm("确认删除此证据文件？"))return;
  try{
    await fetch("/api/evidence/"+evId,{method:"DELETE"});
    loadEvidence(_currentCaseId);
  }catch(e){alert("删除失败: "+e)}
}


// ── W6：两期对比 ──
async function compareDialog(prefillA){
  try{
    let r=await fetch("/api/cases");
    let j=await readJson(r);
    let cases=j.cases||[];
    if(cases.length<2){toast("至少需要两个案例才能对比","err");return}
    let opts=cases.map(c=>`<option value="${c.id}">${_esc(c.company)} · ${(c.created_at||"").slice(0,10)} · ${_esc(c.effectiveness||"未评级")}</option>`).join("");
    let modal=document.createElement("div");
    modal.className="modal-bg";
    modal.onclick=e=>{if(e.target===modal)modal.remove()};
    modal.innerHTML=`<div class="modal"><h3 style="margin-top:0">两期整改对比</h3>
      <label>上期案例</label><select id="cmpA">${opts}</select>
      <label>本期案例</label><select id="cmpB">${opts}</select>
      <div style="margin-top:8px"><button type="button" onclick="runCompare()">开始对比</button>
      <button type="button" class="secondary" onclick="this.closest('.modal-bg').remove()">关闭</button></div>
      <div id="cmpResult" style="margin-top:10px;font-size:12px;white-space:pre-wrap;max-height:52vh;overflow:auto"></div></div>`;
    document.body.appendChild(modal);
    if(prefillA){let a=modal.querySelector("#cmpA");if(a)a.value=prefillA;}
    if(cases.length>=2){let b=modal.querySelector("#cmpB");if(b)b.value=cases[0].id;}
  }catch(e){toast("加载案例失败："+e.message,"err")}
}
async function compareWith(caseId){
  await compareDialog(caseId);
}
async function runCompare(){
  let a=document.getElementById("cmpA").value,b=document.getElementById("cmpB").value;
  let box=document.getElementById("cmpResult");
  box.textContent="对比中…";
  try{
    let r=await fetch("/api/cases/compare?a="+encodeURIComponent(a)+"&b="+encodeURIComponent(b));
    let j=await readJson(r);
    if(j.error){box.textContent=j.error;return}
    box.textContent=j.markdown||JSON.stringify(j.compare,null,1);
  }catch(e){box.textContent="对比失败："+e.message}
}

// ── W6：访谈 LLM 分析（服务端未启用外部模型时返回 403）──
async function analyzeInterview(){
  let text=(document.getElementById("interviewText")||{}).value||"";
  if(!text.trim()){toast("请先粘贴访谈记录","err");return}
  let btn=document.getElementById("btnAnalyze");
  btn.disabled=true;btn.innerHTML='<span class="loading"></span>分析中…';
  try{
    let r=await fetch("/api/interview/analyze",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({text:text})});
    let j=await readJson(r);
    if(r.status===403){toast(j.error||"外部模型未启用：需服务端 LLM_ENABLED=1 并勾选","err");return}
    if(j.error){toast(j.error,"err");return}
    let a=j.analysis||{};
    let box=document.getElementById("interviewAnalysis");
    box.style.display="block";
    box.innerHTML=`<b>访谈分析完成</b>：记录 ${(j.records||[]).length} 条 · 证据 ${(a.evidence||[]).length||0} 条 · 待核线索 ${(a.control_gaps||[]).length||0} 条`+
      `<div class="hint" style="margin-top:4px">分析结果仅作待核线索，缺陷等级仍由引擎按证据判定。</div>`;
    toast("访谈分析完成","ok");
  }catch(e){toast("分析失败："+e.message,"err")}
  finally{btn.disabled=false;btn.textContent="分析访谈（LLM）"}
}

// ── W6：草稿自动保存/恢复（localStorage，110+ 题刷新不丢）──
const DRAFT_KEY="ic_draft_v2";
let _draftTimer=null,_draftDirty=false;
function _val(id){let e=document.getElementById(id);return e?e.value:""}
function _checked(name){return Array.from(document.querySelectorAll(`input[name=${name}]:checked`)).map(c=>c.value)}
function _collectDraft(){
  let d={v:2,saved_at:new Date().toISOString(),
    company:_val("company"),main_business:_val("main_business"),business_type:_val("business_type"),
    employee_count:_val("employee_count"),annual_revenue:_val("annual_revenue"),org_structure:_val("org_structure"),
    platforms:_checked("platforms"),markets:_checked("markets"),
    has_existing_system:!!(document.querySelector("input[name=has_existing_system]")||{}).checked,
    questionnaire:{},input_materials:{},interviewText:_val("interviewText"),
    hitl:!!(document.getElementById("hitlToggle")||{}).checked,
    llm:!!(document.getElementById("llmToggle")||{}).checked,
    domains:_checked("check_domains")};
  document.querySelectorAll("select[name^='q_']").forEach(e=>{if(e.value)d.questionnaire[e.name.slice(2)]=e.value;});
  document.querySelectorAll("textarea[name^='input_']").forEach(e=>{
    if(e.value.trim())d.input_materials[e.getAttribute("name").slice(6)]=e.value;
  });
  return d;
}
function saveDraft(){
  try{localStorage.setItem(DRAFT_KEY,JSON.stringify(_collectDraft()));_draftDirty=false;}catch(e){}
}
function scheduleDraft(){
  _draftDirty=true;clearTimeout(_draftTimer);_draftTimer=setTimeout(saveDraft,800);
}
function _setVal(id,v){let e=document.getElementById(id);if(e&&v!==undefined&&v!==null){e.value=v;}}
function restoreDraft(){
  let raw=null;try{raw=localStorage.getItem(DRAFT_KEY);}catch(e){}
  if(!raw)return false;
  let d=null;try{d=JSON.parse(raw);}catch(e){return false;}
  if(!d||d.v!==2)return false;
  ["company","main_business","business_type","employee_count","annual_revenue","org_structure","interviewText"].forEach(k=>_setVal(k,d[k]));
  (d.platforms||[]).forEach(v=>{let c=document.querySelector(`input[name=platforms][value="${v}"]`);if(c)c.checked=true;});
  (d.markets||[]).forEach(v=>{let c=document.querySelector(`input[name=markets][value="${v}"]`);if(c)c.checked=true;});
  let hs=document.querySelector("input[name=has_existing_system]");if(hs)hs.checked=!!d.has_existing_system;
  Object.keys(d.questionnaire||{}).forEach(k=>{let e=document.querySelector(`select[name='q_${k}']`);if(e)e.value=d.questionnaire[k];});
  Object.keys(d.input_materials||{}).forEach(k=>{let e=document.querySelector(`textarea[name='input_${k}']`);if(e)e.value=d.input_materials[k];});
  let ht=document.getElementById("hitlToggle");if(ht)ht.checked=!!d.hitl;
  let lt=document.getElementById("llmToggle");if(lt&&LLM_SERVER_ENABLED)lt.checked=!!d.llm;
  if(Array.isArray(d.domains)&&d.domains.length){
    document.querySelectorAll("input[name=check_domains]").forEach(c=>{
      let on=d.domains.includes(c.value);c.checked=on;_toggleDomain(c.value,on);
    });
  }
  updateCounters();
  toast("已恢复上次草稿（"+(d.saved_at||"").slice(0,16).replace("T"," ")+"）","ok");
  return true;
}
function clearDraft(){
  if(!confirm("确认清空本机草稿？已填内容不会被删除。"))return;
  try{localStorage.removeItem(DRAFT_KEY);}catch(e){}
  _draftDirty=false;
  toast("草稿已清空","ok");
}

renderSteps();renderTabs();updateCounters();loadPending();showWizard(1);
// 问卷/检查域变化时实时刷新覆盖率
document.addEventListener("change",e=>{
  if(e.target&&(e.target.matches("select[name^='q_']")||e.target.matches("input[name=check_domains]")))updateCounters();
});
// W6：草稿自动保存 + 离开提示
if(!restoreDraft())updateCounters();
document.addEventListener("input",e=>{if(e.target&&e.target.closest&&e.target.closest(".col.left"))scheduleDraft();});
document.addEventListener("change",e=>{if(e.target&&e.target.closest&&e.target.closest(".col.left"))scheduleDraft();});
window.addEventListener("beforeunload",e=>{if(_draftDirty){e.preventDefault();e.returnValue="";}});
</script>
<!-- 访谈作业指导：静态知识，不经 LLM、不受 LLM 开关限制 —— 现场访谈时可随时翻 -->
<div id="zyGuideFab" title="访谈作业指导（怎么问、问谁、怎么记）">📖 访谈指导</div>
<div id="zyGuideMask" hidden>
  <div id="zyGuideBox" role="dialog" aria-modal="true" aria-labelledby="zyGuideTitle">
    <div class="zyg-head">
      <span id="zyGuideTitle">内控访谈作业指导</span>
      <button id="zyGuideClose" type="button" aria-label="关闭">×</button>
    </div>
    <div class="zyg-note">访谈不是结论来源，是线索来源。证据效力：制度原文／系统留痕／原始单据 &gt; 访谈陈述。</div>
    <pre id="zyGuidePre">加载中…</pre>
    <div class="zyg-foot">
      <button id="zyGuideCopy" type="button">复制全文</button>
      <span class="zyg-hint">该内容为静态知识，不调用外部模型</span>
    </div>
  </div>
</div>
<style>
  #zyGuideFab{position:fixed;right:18px;bottom:18px;z-index:9998;cursor:pointer;
    background:#1d6b4a;color:#fff;border-radius:999px;padding:10px 16px;font-size:13px;
    box-shadow:0 6px 18px rgba(0,0,0,.18);user-select:none}
  #zyGuideFab:hover{background:#175a3e}
  #zyGuideMask{position:fixed;inset:0;z-index:9999;background:rgba(20,17,14,.45);
    display:flex;align-items:center;justify-content:center;padding:24px}
  /* 关键：作者样式的 display:flex 会覆盖 hidden 属性的 display:none，
     不加这条遮罩会一直盖住页面并吞掉点击 */
  #zyGuideMask[hidden]{display:none !important}
  #zyGuideBox{background:#fbfaf6;border:1px solid #d8ddd6;border-radius:10px;
    width:min(900px,96vw);max-height:86vh;display:flex;flex-direction:column;overflow:hidden}
  .zyg-head{display:flex;align-items:center;justify-content:space-between;
    padding:14px 18px;border-bottom:1px solid #e3dccf;font-weight:600;color:#1d6b4a}
  #zyGuideClose{border:none;background:transparent;font-size:22px;line-height:1;cursor:pointer;color:#8c8478}
  .zyg-note{padding:12px 18px 0;font-size:13px;color:#5c554c;line-height:1.7}
  #zyGuidePre{margin:12px 18px;padding:14px 16px;background:#fff;border:1px solid #e8e2d6;
    border-radius:8px;overflow:auto;flex:1;font-family:ui-monospace,Consolas,"Courier New",monospace;
    font-size:12.5px;line-height:1.75;white-space:pre-wrap;color:#2a2723}
  .zyg-foot{display:flex;align-items:center;gap:12px;padding:12px 18px;border-top:1px solid #e3dccf}
  #zyGuideCopy{padding:6px 14px;border:1px solid #1d6b4a;background:#fff;color:#1d6b4a;
    border-radius:6px;cursor:pointer;font-size:13px}
  #zyGuideCopy:hover{background:#f1f7f3}
  .zyg-hint{font-size:12px;color:#8c8478}
</style>
<script>
(function(){
  var fab=document.getElementById('zyGuideFab');
  var mask=document.getElementById('zyGuideMask');
  var pre=document.getElementById('zyGuidePre');
  var closeBtn=document.getElementById('zyGuideClose');
  var copyBtn=document.getElementById('zyGuideCopy');
  var loaded=false;
  function open(){
    mask.hidden=false;
    if(loaded) return;
    loaded=true;
    fetch('/api/interview/guide',{headers:{'Accept':'application/json'}})
      .then(function(r){return r.ok?r.json():Promise.reject(r.status);})
      .then(function(d){pre.textContent=d.guide||'（空）';})
      .catch(function(){loaded=false;
        pre.textContent='加载失败。该内容不依赖外部模型，若持续失败请查看服务日志（GET /api/interview/guide）。';});
  }
  function close(){mask.hidden=true;}
  fab.addEventListener('click',open);
  closeBtn.addEventListener('click',close);
  mask.addEventListener('click',function(e){if(e.target===mask)close();});
  document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!mask.hidden)close();});
  copyBtn.addEventListener('click',function(){
    var t=pre.textContent||'';
    if(navigator.clipboard&&t){navigator.clipboard.writeText(t).then(function(){
      copyBtn.textContent='已复制';setTimeout(function(){copyBtn.textContent='复制全文';},1200);});}
  });
})();
</script>
</body></html>"""

def bind_safety_error(host: str, password: str) -> str:
    """非本机监听但没有口令时，返回拒绝启动的原因；安全则返回空串。"""
    if not C.is_loopback(host) and not password:
        return (f"[拒绝启动] HOST={host} 会允许同网络其他人访问，但未设置 "
                f"WEB_AUTH_PASSWORD。请设置口令，或把 HOST 改回 127.0.0.1。")
    return ""


def main() -> int:
    """启动工作台。

    安全约束：默认只监听 127.0.0.1；若要对外监听，必须设置 WEB_AUTH_PASSWORD，
    否则拒绝启动（2.1.0 之前默认 0.0.0.0 且无鉴权，等于把案例库暴露给整个内网）。
    """
    _prepare_runtime()
    try:
        from src.utils.logger import setup_logging_from_env
        setup_logging_from_env()
    except Exception as e:  # 日志初始化失败不得阻止启动
        print(f"[警告] 日志初始化失败：{e}")
    host = C.web_host()
    port = C.web_port()
    err = bind_safety_error(host, C.web_auth_password())
    if err:
        print(err)
        return 2
    print(f"内控专项检查工作台 v{C.APP_VERSION} → http://{host}:{port}")
    print(f"持久化后端：{C.persistence_backend()} ｜ 外部模型："
          f"{'开启' if C.llm_enabled() else '关闭（默认）'} ｜ 登录："
          f"{'开启' if _auth_enabled() else '关闭（仅本机）'}")
    wsgi = str(os.getenv("WSGI_SERVER", "waitress") or "waitress").lower()
    if wsgi in ("flask", "dev", "development"):
        print("开发模式：Flask 内置服务器（生产请设 WSGI_SERVER=waitress）")
    elif wsgi != "waitress":
        print(f"[警告] 未知 WSGI_SERVER={wsgi}，回退 Flask 开发服务器")
        wsgi = "flask"
    if wsgi == "waitress":
        try:
            from waitress import serve
            threads = max(1, C.env_int("WAITRESS_THREADS", 4) or 4)
            print(f"生产模式：waitress（threads={threads}）")
            serve(app, host=host, port=port, threads=threads)
            return 0
        except ImportError:
            print("[提示] 未安装 waitress（pip install waitress），回退 Flask 开发服务器。")
    app.run(host=host, port=port, debug=False)
    return 0


if __name__ == "__main__":
    sys.exit(main())
