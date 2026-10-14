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

import os, sys, json, io
from typing import Dict, Any
from flask import Flask, request, jsonify, Response, send_file

_AGENT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _AGENT_ROOT not in sys.path:
    sys.path.insert(0, _AGENT_ROOT)

from src.ic_specialist.director import run_specialist_check, decide_effectiveness
from src.ic_specialist import templates as T
from src.ic_specialist.prefill_templates import get_prefill_template, normalize_answers
from src.policy_radar import format_alerts
from src.persistence import get_store
from src.parser import parse_file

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
app.config["MAX_CONTENT_LENGTH"] = 32 * 1024 * 1024  # 32MB

# 数据持久化单例
_store = get_store()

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
        '不会据此认定缺陷；未回答项越多，检查覆盖面越低。</p>',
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
            yes_label = "是（存在该风险迹象）" if b["positive"] else "是（已建立控制）"
            no_label = "否（不存在）" if b["positive"] else "否（未建立/无）"
            # value 用朴素的"是/否"：反向规则由"否"触发、正向规则由"是"触发，
            # 同一组取值对两类规则都成立，也便于预填模板复用。
            html.append(
                f'      <label title="{std}">{b["question"]}</label>'
                f'<select name="q_{key}" data-plugin="{b["plugin_id"]}">'
                f'<option value="">未回答</option>'
                f'<option value="是">{yes_label}</option>'
                f'<option value="否">{no_label}</option>'
                f'</select>'
            )
        html.append('      </details>')
    html.append('    </div>')
    return "\n".join(html)


@app.route("/")
def index():
    page = PAGE_HTML.replace("__QUESTIONNAIRE_SECTION__", _render_questionnaire_section())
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


@app.route("/api/check", methods=["POST"])
def api_check():
    form = request.form if request.form else request.get_json(force=True, silent=True) or {}

    # 处理上传文件
    uploaded_files = {}
    uploaded_interviews = []
    if _ensure_upload():
        raw_files = {}
        for key in request.files:
            f = request.files[key]
            raw_files[f.filename] = f.read()
        if raw_files:
            uploaded_files = _process_uploads(raw_files)
        interview_text = form.get("interview_text", "")
        if interview_text.strip():
            _, _, parse_fn = _get_interview_modules()
            if parse_fn:
                uploaded_interviews = parse_fn(interview_text)

    case = _build_case(form, uploaded_files, uploaded_interviews)

    if _GRAPH_AVAILABLE:
        try:
            from src.graph.specialist_workflow import run_specialist_graph
            out = run_specialist_graph(case, hitl=False)
            s = out["summary"]
            docs = out["docs"]
            summary = {
                "company": s["company"], "findings": s["findings"],
                "major": s["major"], "important": s["important"], "general": s["general"],
                "effectiveness": s.get("effectiveness", ""),
                "verification_closed": s["verification_closed"],
                "verification_total": s["verification_total"],
                "policy_count": s["policy_count"], "ic_built": s["ic_built"],
            }
            summary.update(_score_summary(out))
            # 持久化
            case_id = _store.save_case(case, {"summary": summary, **out}, docs)
            return jsonify({"summary": summary, "docs": docs, "case_id": case_id})
        except Exception as e:
            app.logger.warning("LangGraph fail, fallback: %s", e)

    result = run_specialist_check(case)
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
    }
    summary.update(_score_summary(result, docs))
    # 持久化
    case_id = _store.save_case(case, result, docs)
    return jsonify({"summary": summary, "docs": docs, "case_id": case_id})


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
    case = _build_case(form, {}, [])
    use_llm = str(form.get("use_llm", "")).lower() in ("1", "true", "yes", "on")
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
        try:
            _store.save_case({"company": (run["result"]["summary"] or {}).get("company"),
                              "thread_id": thread_id, "mode": "hitl"},
                             run["result"], run["result"]["docs"])
        except Exception as e:  # pragma: no cover
            app.logger.warning("HITL 结果持久化失败: %s", e)
    return jsonify(run)


@app.route("/api/check/hitl/pending", methods=["GET"])
def api_check_hitl_pending():
    """列出待人工确认的运行（重启工作台后可继续，不丢失中断现场）。"""
    try:
        from src.graph.specialist_workflow import list_pending_runs
    except Exception:
        return jsonify({"pending": []})
    return jsonify({"pending": list_pending_runs()})


@app.route("/api/interview/outline", methods=["POST"])
def api_interview_outline():
    if not _ensure_llm_web():
        return jsonify({"error": "LLM 模块不可用，请检查 DeepSeek API 配置。"}), 503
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
        return jsonify({"outline": outline})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


@app.route("/api/interview/analyze", methods=["POST"])
def api_interview_analyze():
    if not _ensure_llm_web():
        return jsonify({"error": "LLM 模块不可用"}), 503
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
    """获取保存的案例详情。"""
    case = _store.get_case(case_id)
    if not case:
        return jsonify({"error": "案例不存在"}), 404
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
    fmt = request.args.get("format", "word")
    if fmt == "word":
        docx_bytes = export_to_word(docs, summary, company)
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


def _build_print_html(docs, summary, company):
    """生成打印友好的 HTML 报告页面。"""
    from datetime import datetime
    parts = ['<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8">']
    parts.append('<title>内控专项检查报告</title>')
    parts.append('<style>')
    parts.append('body{font-family:"Microsoft YaHei",sans-serif;font-size:12pt;line-height:1.6;color:#1a1a1a;margin:40px;max-width:800px}')
    parts.append('h1{text-align:center;font-size:20pt;color:#0c447c;margin-bottom:4px}')
    parts.append('h2{font-size:14pt;color:#0c447c;border-bottom:2px solid #0c447c;padding-bottom:4px;margin-top:30px}')
    parts.append('h3{font-size:12pt;margin-top:16px}')
    parts.append('table{border-collapse:collapse;width:100%;font-size:10pt;margin:8px 0}')
    parts.append('td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}')
    parts.append('th{background:#0c447c;color:#fff}')
    parts.append('pre{white-space:pre-wrap;font-family:inherit}')
    parts.append('.summary{background:#f0f5ff;padding:12px;border-radius:8px;margin:16px 0}')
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
        parts.append(f'<pre>{content}</pre>')
    parts.append(f'<p style="text-align:center;margin-top:40px;color:#999;font-size:10pt">')
    parts.append(f'出具日期：{datetime.now().strftime("%Y年%m月%d日")}</p>')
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
<title>内控专项检查工作台 v2</title>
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
</style></head>
<body>
<header>
  <span>内控专项检查工作台 v3 · 专项检查（S0–S8）</span>
  <div style="display:flex;gap:8px;align-items:center">
    <button type="button" class="header-btn" onclick="loadHistory()" id="btnHistory">历史案例</button>
    <span id="statusBar" style="font-size:11px;opacity:.8"></span>
  </div>
</header>
<div class="wrap">
  <!-- ====== 左栏：基础信息 + 上传 ====== -->
  <div class="col left">
    <h3>第一层：基础信息</h3>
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

    __QUESTIONNAIRE_SECTION__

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
      <div id="outlinePreview" style="margin-top:8px;font-size:11px;max-height:180px;overflow:auto;background:#f9fafb;border-radius:8px;padding:8px;display:none"></div>
      <label style="margin-top:8px">粘贴访谈记录（Q: / A: 格式）</label>
      <textarea id="interviewText" rows="4" placeholder="问：公司是否有书面的内控政策？&#10;答：没有，都是口头约定。&#10;&#10;问：采购下单前有独立审批吗？&#10;答：采购经理自己决定，没有第二人审核。"></textarea>
    </div>

    <label style="display:flex;align-items:center;gap:6px;margin-top:10px;font-size:12px">
      <input type="checkbox" id="hitlToggle" style="width:auto"> 启用人工确认（S2/S3 控制发现 · S4 缺陷分级 · S5 整改方案）
    </label>
    <button onclick="runCheck()" style="font-size:14px;padding:10px">开始专项检查</button>

    <div id="hitlPanel" style="display:none;margin-top:10px;border:1px solid #fcd34d;background:#fffbeb;border-radius:8px;padding:10px">
      <div style="font-size:12px;font-weight:600;color:#92400e">⚠️ 待人工确认</div>
      <div id="hitlContent" style="font-size:11px;margin-top:6px;max-height:260px;overflow:auto"></div>
      <textarea id="hitlComment" rows="2" placeholder="修改意见（可留空；填写后将作为决策一并提交）" style="margin-top:6px"></textarea>
      <div style="margin-top:6px;display:flex;gap:6px">
        <button onclick="confirmHitl()" style="font-size:12px;padding:6px 10px">确认并继续</button>
        <button class="secondary" onclick="abandonHitl()" style="font-size:12px;padding:6px 10px">放弃本次</button>
      </div>
    </div>
  </div>

  <!-- ====== 中栏：进度 ====== -->
  <div class="col mid">
    <h3>检查进度</h3>
    <div id="steps"></div>
    <div style="margin-top:10px;font-size:11px;color:#9ca3af" id="llmStatus"></div>
  </div>

  <!-- ====== 右栏：产出物 ====== -->
  <div class="col right">
    <h3>产出物</h3>
    <div id="exportBar" class="export-bar" style="display:none">
      <button class="word" onclick="exportWord()" id="btnWord">导出 Word 报告</button>
      <button class="print" onclick="exportPrint()">打印 / PDF</button>
      <span id="caseIdLabel" style="font-size:10px;color:#9ca3af;align-self:center;margin-left:auto"></span>
    </div>
    <div id="summary" class="sum" style="display:none"></div>
    <div class="tabs" id="tabs"></div>
    <div id="doc" class="doc">填写左侧基础信息和上传文件/访谈记录后，点击「开始专项检查」。</div>
    <div id="evidencePanel" style="display:none;margin-top:10px;border-top:1px solid #e5e7eb;padding-top:10px">
      <h3 style="display:flex;justify-content:space-between;align-items:center">证据管理 <button type="button" class="small" onclick="showEvidenceUpload()">+ 上传证据</button></h3>
      <div id="evidenceList" style="font-size:12px"></div>
    </div>
  </div>
</div>

<script>
const STEPS=[["S0","立项与范围"],["S1","了解与资料"],["S2","风险识别"],["S3","控制测试"],
  ["S4","缺陷认定"],["S5","整改建议"],["S6","整改验证"],["S7","检查报告"],["S8","从零建制度"]];
const DOCS=[["scope","检查方案"],["rcm","风险控制矩阵"],["walkthrough","穿行测试"],["sampling","抽样记录"],
  ["defect_table","缺陷认定表"],["remediation","整改建议书"],["verification","验证报告"],
  ["report","检查报告"],["mgmt_response","管理层回复"],["tracker","整改台账"],
  ["ic_system","内控制度"],["policy","政策雷达"],
  ["dashboard","量化看板"],["quality","质量评分"]];
let _current="scope",_uploadedFiles=[],_currentCaseId=null;

// 加载状态
fetch("/api/status").then(r=>r.json()).then(s=>{
  let b=document.getElementById("statusBar");
  b.innerHTML=(s.langgraph?'<span class="badge ok">LangGraph</span> ':'<span class="badge warn">No Graph</span> ')+
    (s.llm?'<span class="badge ok">LLM</span> ':'<span class="badge warn">No LLM</span> ')+
    (s.upload?'<span class="badge ok">Upload</span>':'');
});

function renderSteps(){
  document.getElementById("steps").innerHTML=STEPS.map(([k,v])=>
    `<div class="step"><span class="dot" id="dot-${k}"></span>${k} ${v}</div>`).join("");
}
function light(on){STEPS.forEach(([k],i)=>{if(i<=on)document.getElementById("dot-"+k).classList.add("done")})}
function renderTabs(){
  document.getElementById("tabs").innerHTML=DOCS.map(([k,v])=>
    `<span class="tab ${k===_current?'active':''}" onclick="showDoc('${k}')">${v}</span>`).join("");
}
function showDoc(k){_current=k;renderTabs();
  document.getElementById("doc").textContent=(window._docs&&window._docs[k])?window._docs[k]:"（未生成）";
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
  return fd;
}

function _toggleDomain(pid,on){
  let d=document.getElementById("dom-"+pid);
  if(!d)return;
  d.setAttribute("data-on",on?"1":"0");
  d.style.display=on?"":"none";
  d.querySelectorAll("select[name^='q_']").forEach(e=>{if(!on)e.value=""});
}

function _renderHitl(interrupts){
  let box=document.getElementById("hitlPanel"),c=document.getElementById("hitlContent");
  box.style.display="block";
  c.innerHTML=(interrupts||[]).map(it=>{
    let p=it&&it.value!==undefined?it.value:it;
    let d=p&&p.decision_point?p.decision_point:"决策点";
    let note=p&&p.note?`<div style="color:#92400e;margin-top:4px">${p.note}</div>`:"";
    let body="";
    if(p&&p.findings)body=`<pre style="white-space:pre-wrap">${JSON.stringify(p.findings,null,1)}</pre>`;
    if(p&&p.defect_table)body=`<pre style="white-space:pre-wrap">${JSON.stringify(p.defect_table,null,1)}</pre>`;
    return `<div style="margin-bottom:10px"><b>${d}</b>${note}${body}</div>`;
  }).join("")||"（无内容）";
}

async function runCheckHitl(){
  _hitlThread=null;
  let fd=buildFormData();
  document.getElementById("doc").textContent="检查中（人工确认模式）…";
  try{
    let r=await fetch("/api/check/hitl",{method:"POST",body:fd});
    let j=await r.json();
    if(j.error){document.getElementById("doc").textContent=j.error;return}
    if(j.status==="completed"){_finishHitl(j);return}
    _hitlThread=j.thread_id;_renderHitl(j.interrupts);
  }catch(e){document.getElementById("doc").textContent="启动失败: "+e}
}

async function confirmHitl(){
  if(!_hitlThread)return;
  let comment=document.getElementById("hitlComment").value.trim();
  let decision=comment?{action:"approved",comment:comment}:{action:"approved"};
  document.getElementById("doc").textContent="提交决策，继续推进…";
  try{
    let r=await fetch("/api/check/hitl/resume",{method:"POST",headers:{"Content-Type":"application/json"},
      body:JSON.stringify({thread_id:_hitlThread,decision:decision})});
    let j=await r.json();
    if(j.error){document.getElementById("doc").textContent=j.error;return}
    if(j.status==="completed"){_finishHitl(j);return}
    _renderHitl(j.interrupts);document.getElementById("hitlComment").value="";
  }catch(e){document.getElementById("doc").textContent="恢复失败: "+e}
}

function abandonHitl(){
  _hitlThread=null;
  document.getElementById("hitlPanel").style.display="none";
  document.getElementById("doc").textContent="已放弃本次人工确认流程。";
}

function _finishHitl(j){
  document.getElementById("hitlPanel").style.display="none";
  window._docs=j.result.docs;
  let s=j.result.summary;
  document.getElementById("summary").style.display="block";
  document.getElementById("summary").innerHTML=
    `发现 ${s.findings} 项 ｜ 重大 ${s.major} ｜ 重要 ${s.important} ｜ 一般 ${s.general} ｜ 结论：${s.effectiveness||"-"}`;
  renderTabs();showDoc("report");
  document.getElementById("exportBar").style.display="flex";
}

async function runCheck(){
  let hitlOn=document.getElementById("hitlToggle")&&document.getElementById("hitlToggle").checked;
  if(hitlOn){return runCheckHitl()}

  let doc=document.getElementById("doc");
  doc.textContent="检查中…";document.getElementById("llmStatus").innerHTML='<span class="loading"></span> LLM 分析中…';
  let fd=buildFormData();

  try{
    let r=await fetch("/api/check",{method:"POST",body:fd});
    let j=await r.json();
    window._docs=j.docs;
    let s=j.summary;
    _currentCaseId=j.case_id;
    document.getElementById("llmStatus").textContent="分析完成";
    document.getElementById("summary").style.display="block";
    document.getElementById("summary").innerHTML=
      `公司：<b>${s.company}</b> ｜ 有效性：<b style="color:${s.effectiveness==='有效'?'#0f6e56':s.effectiveness==='一般'?'#92400e':'#dc2626'}">${s.effectiveness||'未评级'}</b><br>`+
      `发现 <b>${s.findings}</b> 项 → 重大 <b>${s.major}</b>/重要 <b>${s.important}</b>/一般 <b>${s.general}</b> ｜ `+
      `整改闭环 <b>${s.verification_closed}/${s.verification_total}</b> ｜ 政策待办 <b>${s.policy_count}</b> ｜ 内控制度：<b>${s.ic_built?"已生成":"不适用"}</b>`+
      `<div style="margin-top:6px;font-size:12px;color:#4b5563;border-top:1px dashed #d1d5db;padding-top:6px">`+
      `产出质量 <b style="color:${(s.quality_score||0)>=80?'#0f6e56':(s.quality_score||0)>=60?'#92400e':'#dc2626'}">${s.quality_score!=null?s.quality_score+' 分':'—'}</b>`+
      `（${s.quality_verdict}） ｜ 内控健全度 <b>${s.health_score!=null?s.health_score:'未出分'}</b>`+
      ` ｜ 风险指数 <b>${s.risk_index!=null?s.risk_index:'未出分'}</b>`+
      `<br><span style="color:#6b7280">分数仅反映本次检查的可核验程度，不代表被检查方内控的实际水平。</span></div>`;
    // 显示导出按钮
    let eb=document.getElementById("exportBar");eb.style.display="flex";
    document.getElementById("caseIdLabel").textContent="案例ID: "+(j.case_id||"").substring(0,8);
    // 显示证据面板
    document.getElementById("evidencePanel").style.display="block";
    loadEvidence(j.case_id);
    light(8);_current="defect_table";renderTabs();showDoc("defect_table");
  }catch(e){doc.textContent="检查失败: "+e;document.getElementById("llmStatus").textContent="失败"}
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
          <button class="small" onclick="event.stopPropagation();deleteCase('${c.id}',this)">删除</button>
        </div>`;
      });
    }
    html+='</div>';
    modal.innerHTML=html;
    document.body.appendChild(modal);
  }catch(e){alert("加载失败: "+e)}
}
function openCase(caseId){
  window.open("/api/export/"+caseId+"?format=html","_blank");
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
function showEvidenceUpload(){
  if(!_currentCaseId){alert("请先运行检查");return}
  let modal=document.createElement("div");
  modal.className="modal-bg";
  modal.onclick=e=>{if(e.target===modal)modal.remove()};
  modal.innerHTML=`<div class="modal">
    <h3 style="margin-top:0">上传证据文件</h3>
    <p style="font-size:12px;color:#6b7280">支持截图、签字件、系统导出等。可关联到特定缺陷编号。</p>
    <input type="file" id="evFile" style="margin:8px 0">
    <label>关联缺陷编号（可选）</label>
    <input id="evFindingRef" placeholder="例：F-001 或 留空">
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

renderSteps();renderTabs();
</script>
</body></html>"""

if __name__ == "__main__":
    port = int(os.getenv("PORT", "8501"))
    host = os.getenv("HOST", "0.0.0.0")
    app.run(host=host, port=port, debug=False)
