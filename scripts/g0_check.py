"""
G0 自检脚本 —— 2.1.0 "安全止血" 的机器可验证清单

只回答一个问题：**这次 W1 声称修掉的东西，现在真的成立吗？**
每项打印 PASS/FAIL + 一行证据；任何一项 FAIL 退出码为 1，便于 CI / 发布前卡口。

设计约束：
- 只用标准库 + 仓库内模块，**不联网**（Supabase 探测指向 127.0.0.1 的关闭端口）。
- 用 Flask test_client，不需要真的起服务、不需要 key、不读仓库 .env（不触发真实 key）。
- 检查项对应 W1 验收口径（见 CHANGELOG.md 2.1.0）：
  1 版本号       2 .env 不覆盖已有环境变量   3 持久化默认 sqlite
  4 外部模型默认关  5 /healthz                6 首页渲染 + CSRF 占位替换
  7 模型关闭时接口必须拒绝  8 /api/check 产出真 HTML + llm_used 披露
  9 HITL 续跑/取消入口  10 页面关键修复痕迹（S5 面板 / CSRF / 打印样式）

用法::

    python scripts/g0_check.py
    # 任一 FAIL → exit 1

注意：脚本按"应然行为"断言。若失败项属于另一路尚未落地的改动
（例如 src/config.py 还没创建），FAIL 是**如实结果**，不是脚本 bug；
待 Lead 实现后原样复跑即可。
"""

from __future__ import annotations

import logging
import os
import re
import sys
import tempfile
from typing import Any, Callable, List, Tuple

# Windows 控制台可能是 GBK：统一按 UTF-8 输出，避免中文/符号打印就崩
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_WEB_PY = os.path.join(_ROOT, "src", "specialist_web.py")

_results: List[Tuple[int, str, bool, str]] = []


# ---------------------------------------------------------------------------
# 基础设施
# ---------------------------------------------------------------------------

class _Fail(Exception):
    """某项检查失败（携带一行证据）。"""


def _check(idx: int, title: str, fn: Callable[[], str]) -> None:
    print(f"[{idx:>2}/{TOTAL}] {title} ... ", end="", flush=True)
    try:
        evidence = fn()
    except _Fail as e:
        print("FAIL")
        print(f"       × {e}")
        _results.append((idx, title, False, str(e)))
        return
    except Exception as e:  # 未预期异常也必须打印清楚，不能静默
        print("FAIL")
        print(f"       × {type(e).__name__}: {e}")
        _results.append((idx, title, False, f"{type(e).__name__}: {e}"))
        return
    print("PASS")
    print(f"       证据: {evidence}")
    _results.append((idx, title, True, evidence))


def _env_snapshot() -> dict:
    return dict(os.environ)


def _env_restore(snap: dict) -> None:
    os.environ.clear()
    os.environ.update(snap)


def _ensure_offline_defaults() -> None:
    """强制默认配置：外部模型关、无登录、sqlite、不指向任何云端。

    不加载仓库 .env（那会把真实 key 注入进程并发起真实网络请求）。
    """
    os.environ["LLM_ENABLED"] = "0"
    os.environ.pop("WEB_AUTH_PASSWORD", None)
    os.environ.pop("WEB_SECRET_KEY", None)
    os.environ.pop("PERSISTENCE_BACKEND", None)
    for k in ("SUPABASE_URL", "SUPABASE_DB_URL",
              "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_ANON_KEY"):
        os.environ.pop(k, None)


# ---------------------------------------------------------------------------
# 延迟导入：缺失模块时要能"全部打印 FAIL"而不是直接崩掉
# ---------------------------------------------------------------------------

config = None
get_store = None
SQLiteStore = None
web_app = None
_import_errors: List[str] = []

try:
    from src import config  # noqa: F401
except Exception as e:
    _import_errors.append(f"from src import config 失败: {type(e).__name__}: {e}")

try:
    from src.persistence import get_store, SQLiteStore  # noqa: F401
except Exception as e:
    _import_errors.append(f"from src.persistence import get_store 失败: {type(e).__name__}: {e}")

try:
    from src.specialist_web import app as web_app  # noqa: F401
except Exception as e:
    _import_errors.append(f"from src.specialist_web import app 失败: {type(e).__name__}: {e}")


def _need(obj: Any, what: str) -> Any:
    if obj is None:
        raise _Fail(f"模块不可用（{what}）；导入错误见脚本末尾")
    return obj


# ---------------------------------------------------------------------------
# 1) 版本号
# ---------------------------------------------------------------------------

def check_version() -> str:
    C = _need(config, "src.config")
    ver = getattr(C, "APP_VERSION", None)
    if not ver:
        raise _Fail("config.APP_VERSION 不存在或为空")

    def _t(v: str) -> tuple:
        try:
            return tuple(int(x) for x in str(v).split("."))
        except Exception:
            raise _Fail(f"APP_VERSION 不是 x.y.z 形式: {ver!r}")

    if _t(ver) < _t("2.1.0"):
        raise _Fail(f"APP_VERSION={ver} 低于 2.1.0")
    return f"APP_VERSION={ver}（>= 2.1.0）"


# ---------------------------------------------------------------------------
# 2) bootstrap 不覆盖已存在环境变量
# ---------------------------------------------------------------------------

def check_bootstrap_no_override() -> str:
    C = _need(config, "src.config")
    if not hasattr(C, "bootstrap"):
        raise _Fail("config.bootstrap 不存在")
    keep_key, add_key = "G0_KEEP_ME", "G0_ADD_FROM_FILE"
    snap = _env_snapshot()
    tmpdir = tempfile.mkdtemp(prefix="g0_env_")
    try:
        reset = getattr(C, "reset_for_tests", None)
        if callable(reset):
            reset()
        os.environ[keep_key] = "from_env"
        os.environ.pop(add_key, None)
        env_path = os.path.join(tmpdir, ".env")
        with open(env_path, "w", encoding="utf-8") as f:
            f.write("# G0 自检临时 .env\n")
            f.write(f"{keep_key}=from_file\n")
            f.write(f'{add_key}="from_file"\n')
        # 必须先关闭文件再 bootstrap：Windows 上文件未 flush 时读到的是半截内容
        loaded = C.bootstrap(path=env_path)
        got_keep = os.environ.get(keep_key)
        got_add = os.environ.get(add_key)
        if got_keep != "from_env":
            raise _Fail(f"{keep_key} 被 .env 覆盖了（{got_keep!r}，应为 'from_env'）")
        if got_add != "from_file":
            raise _Fail(f"{add_key} 未从 .env 加载（得到 {got_add!r}；"
                        f"bootstrap 返回 {loaded!r}）")
        return (f"已存在 {keep_key}=from_env 未被覆盖；新键 {add_key}=from_file 已加载；"
                f"bootstrap 本次写入 {sorted(loaded)}")
    finally:
        reset = getattr(C, "reset_for_tests", None)
        if callable(reset):
            try:
                reset()
            except Exception:
                pass
        _env_restore(snap)
        try:
            for name in os.listdir(tmpdir):
                os.remove(os.path.join(tmpdir, name))
            os.rmdir(tmpdir)
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 3) 持久化默认 sqlite（即使 SUPABASE_* 存在）
# ---------------------------------------------------------------------------

def check_persistence_default_sqlite() -> str:
    if get_store is None or SQLiteStore is None:
        raise _Fail("src.persistence.get_store 不可用")
    C = _need(config, "src.config")  # 默认后端的判断在 config 里，没有它就无从验证
    if not hasattr(C, "persistence_backend"):
        raise _Fail("config.persistence_backend 不存在")
    snap = _env_snapshot()
    try:
        # 指向 127.0.0.1 的关闭端口：即便回落到旧行为也只会被立刻拒绝，不会联网
        os.environ["SUPABASE_URL"] = "http://127.0.0.1:9"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "g0-dummy-key"
        os.environ.pop("PERSISTENCE_BACKEND", None)
        reset = getattr(C, "reset_for_tests", None)
        if callable(reset):
            reset()
        backend = str(C.persistence_backend())
        if backend != "sqlite":
            raise _Fail(f"未设置 PERSISTENCE_BACKEND 时默认后端为 {backend!r}（应为 'sqlite'）")
        store = get_store()
        cls = type(store).__name__
        if not isinstance(store, SQLiteStore):
            raise _Fail(
                f"设置了 SUPABASE_URL/SERVICE_ROLE_KEY 后 get_store() 返回 {cls}，"
                "默认应为 SQLiteStore（仅显式 PERSISTENCE_BACKEND=supabase 才上云）"
            )
        return (f"默认 PERSISTENCE_BACKEND={backend}；即使存在 SUPABASE_*，"
                f"get_store() -> {cls}")
    finally:
        _env_restore(snap)
        reset = getattr(config, "reset_for_tests", None)
        if callable(reset):
            try:
                reset()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 4) 外部模型默认关
# ---------------------------------------------------------------------------

def check_llm_default_off() -> str:
    C = _need(config, "src.config")
    snap = _env_snapshot()
    try:
        os.environ.pop("LLM_ENABLED", None)
        if C.llm_enabled():
            raise _Fail("config.llm_enabled() 默认返回 True（应为 False）")
        os.environ["LLM_ENABLED"] = "0"
        if C.llm_enabled():
            raise _Fail("LLM_ENABLED=0 时 llm_enabled() 仍返回 True")
        return "未设置 LLM_ENABLED 与 LLM_ENABLED=0 时 llm_enabled() 均为 False"
    finally:
        _env_restore(snap)


# ---------------------------------------------------------------------------
# 5) /healthz
# ---------------------------------------------------------------------------

def check_healthz() -> str:
    app = _need(web_app, "src.specialist_web.app")
    r = app.test_client().get("/healthz")
    if r.status_code != 200:
        raise _Fail(f"GET /healthz 返回 {r.status_code}（期望 200）")
    try:
        data = r.get_json()
    except Exception:
        raise _Fail("GET /healthz 返回不是 JSON")
    if not isinstance(data, dict) or data.get("ok") is not True:
        raise _Fail(f"GET /healthz JSON ok 不为 true: {str(data)[:120]}")
    return (f"GET /healthz 200；ok=true，version={data.get('version')}，"
            f"persistence={data.get('persistence')}，llm_enabled={data.get('llm_enabled')}")


# ---------------------------------------------------------------------------
# 6) 首页渲染 + CSRF 占位替换
# ---------------------------------------------------------------------------

def check_index_render() -> str:
    app = _need(web_app, "src.specialist_web.app")
    r = app.test_client().get("/")
    if r.status_code != 200:
        raise _Fail(f"GET / 返回 {r.status_code}（期望 200）")
    html = r.get_data(as_text=True)
    if "csrf-token" not in html:
        raise _Fail("首页缺少 csrf-token meta（登录启用后所有写操作依赖它）")
    placeholders = [p for p in re.findall(r"__[A-Z][A-Z0-9_]*__", html)]
    if placeholders:
        raise _Fail(f"首页仍有未替换的占位符: {sorted(set(placeholders))[:6]}")
    hooks = [h for h in ("window._docs", "docs_html", "_docs=j.docs") if h in html]
    if not hooks:
        raise _Fail("首页缺少 docs_html 渲染钩子（JS 未接渲染后的 HTML）")
    ver = "未知"
    if config is not None and hasattr(config, "APP_VERSION"):
        ver = str(config.APP_VERSION)
        if ver and ver in html:
            ver = f"{ver}（已渲染）"
    return (f"GET / 200；含 csrf-token meta；__ 占位符已全部替换；"
            f"渲染钩子={hooks[0]}；版本={ver}")


# ---------------------------------------------------------------------------
# 7) 模型关闭时 /api/interview/outline 必须拒绝
# ---------------------------------------------------------------------------

def check_interview_blocked() -> str:
    app = _need(web_app, "src.specialist_web.app")
    r = app.test_client().post("/api/interview/outline",
                               json={"company": "G0 自检样例"})
    data = r.get_json(silent=True) or {}
    if r.status_code == 403:
        return f"POST /api/interview/outline 403；error={str(data.get('error'))[:40]}"
    # 也接受"明确 JSON error"的拒绝方式，但不接受静默 200
    if isinstance(data, dict) and data.get("error") and r.status_code >= 400:
        return f"POST /api/interview/outline {r.status_code}；明确报错: {str(data.get('error'))[:60]}"
    raise _Fail(f"LLM_ENABLED=0 时 POST /api/interview/outline 返回 {r.status_code}"
                f"（期望 403 或明确 JSON error），body={str(data)[:120]}")


# ---------------------------------------------------------------------------
# 8) /api/check 产出真 HTML + llm_used 披露
# ---------------------------------------------------------------------------

def check_api_check_renders_html() -> str:
    app = _need(web_app, "src.specialist_web.app")
    case_id = None
    try:
        r = app.test_client().post("/api/check", data={
            "company": "G0 自检样例公司",
            "business_type": "通用",
            "check_domains": "core_controls",
            "q_segregation_of_duties": "否",
            "q_vat_registration": "未注册",
            "q_supplier_qualification": "无准入评审",
        })
        if r.status_code != 200:
            raise _Fail(f"POST /api/check 返回 {r.status_code}: {r.get_data(as_text=True)[:200]}")
        data = r.get_json(silent=True) or {}
        case_id = data.get("case_id")
        docs_html = data.get("docs_html")
        if not isinstance(docs_html, dict):
            raise _Fail("响应缺少 docs_html（工作台只能退回原始 Markdown）")
        report = str(docs_html.get("report") or "")
        if not ("<h" in report or "<table" in report):
            raise _Fail(f"docs_html['report'] 不含 <h / <table>（未真渲染）: {report[:120]!r}")
        summary = data.get("summary") or {}
        if "llm_used" not in summary:
            raise _Fail("响应 summary 缺少 llm_used 字段")
        if summary.get("llm_used") is not False:
            raise _Fail(f"默认配置下 llm_used 应为 False，实际 {summary.get('llm_used')!r}")
        return (f"POST /api/check 200；docs_html.report 含 HTML 标签（{report[:12]!r}…）；"
                f"summary.llm_used=False；case_id={str(case_id)[:8]}…")
    finally:
        # 自检产生的样例案例必须清掉，不能污染真实案例库
        if case_id:
            try:
                _need(get_store, "get_store").delete_case(case_id)
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 9) HITL 续跑 / 取消入口
# ---------------------------------------------------------------------------

def check_hitl_endpoints() -> str:
    app = _need(web_app, "src.specialist_web.app")
    c = app.test_client()
    r = c.get("/api/check/hitl/pending")
    if r.status_code != 200:
        raise _Fail(f"GET /api/check/hitl/pending 返回 {r.status_code}（期望 200）")
    pending = (r.get_json(silent=True) or {}).get("pending")
    if not isinstance(pending, list):
        raise _Fail("GET /api/check/hitl/pending 响应缺少 pending 列表")
    r2 = c.post("/api/check/hitl/cancel", json={})
    if r2.status_code == 404 and not r2.get_json(silent=True):
        raise _Fail("POST /api/check/hitl/cancel 路由不存在（404）")
    if r2.status_code != 400:
        raise _Fail(f"POST /api/check/hitl/cancel 缺 thread_id 应返回 400，实际 {r2.status_code}")
    return (f"GET /api/check/hitl/pending 200（{len(pending)} 条待确认）；"
            "POST /api/check/hitl/cancel 缺 thread_id 返回 400")


# ---------------------------------------------------------------------------
# 10) 页面关键修复痕迹（PAGE_HTML 源码断言）
# ---------------------------------------------------------------------------

def check_page_fix_markers() -> str:
    if not os.path.isfile(_WEB_PY):
        raise _Fail(f"找不到 {_WEB_PY}")
    src = open(_WEB_PY, encoding="utf-8", errors="replace").read()
    m = re.search(r'PAGE_HTML\s*=\s*r?"""(.*?)"""', src, re.S)
    if not m:
        raise _Fail("未在 specialist_web.py 中定位到 PAGE_HTML 常量")
    page = m.group(1)
    markers = {
        "measures": "HITL S5 面板（整改措施列表）",
        "csrf-token": "CSRF meta（登录启用后写操作携带）",
        "@media print": "打印样式（打印/导出不再吐原始 Markdown）",
    }
    missing = [f"{k}（{v}）" for k, v in markers.items() if k not in page]
    if missing:
        raise _Fail("PAGE_HTML 缺少: " + "；".join(missing))
    return "PAGE_HTML 含 measures / csrf-token / @media print 三处修复痕迹"


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

CHECKS: List[Tuple[str, Callable[[], str]]] = [
    ("APP_VERSION 存在且 >= 2.1.0", check_version),
    ("bootstrap 不覆盖已存在环境变量", check_bootstrap_no_override),
    ("持久化默认 SQLite（即使存在 SUPABASE_*）", check_persistence_default_sqlite),
    ("外部模型默认关闭（llm_enabled()=False）", check_llm_default_off),
    ("GET /healthz 返回 200 且 ok=true", check_healthz),
    ("GET / 渲染：CSRF 占位替换 + docs_html 钩子", check_index_render),
    ("LLM 关闭时 /api/interview/outline 被拒绝", check_interview_blocked),
    ("POST /api/check 产出真 HTML 且披露 llm_used", check_api_check_renders_html),
    ("HITL pending 可读 / cancel 可调用", check_hitl_endpoints),
    ("PAGE_HTML 含 S5 修复 / CSRF / 打印样式痕迹", check_page_fix_markers),
]

TOTAL = len(CHECKS)


def main() -> int:
    # 各检查会触发引擎的 INFO 日志；这里只保留 WARNING 以上，让 PASS/FAIL 清单可读
    logging.getLogger().setLevel(logging.WARNING)
    print("=" * 78)
    print("G0 自检 · 内控专项检查 Agent 2.1.0")
    print(f"仓库: {_ROOT}")
    print(f"解释器: {sys.version.split()[0]}")
    print(f"环境: LLM_ENABLED=0 / 无登录 / 不加载仓库 .env / 不联网")
    print("=" * 78)
    _ensure_offline_defaults()
    for i, (title, fn) in enumerate(CHECKS, 1):
        _check(i, title, fn)
    # 导入错误放到末尾，避免淹没逐项结果
    if _import_errors:
        print("\n导入诊断（失败项多于导入错误时，先修这里）：")
        for line in _import_errors:
            print(f"  • {line}")
    passed = sum(1 for _, _, ok, _ in _results if ok)
    failed = [(i, t, e) for i, t, ok, e in _results if not ok]
    print("\n" + "=" * 78)
    print(f"结果: {passed}/{TOTAL} PASS" + (f"，{len(failed)} FAIL" if failed else "，全部通过"))
    if failed:
        print("-" * 78)
        for i, title, evidence in failed:
            print(f"  [FAIL {i:>2}] {title}")
            print(f"           {evidence}")
        print("-" * 78)
        if _import_errors:
            print("提示: 存在导入失败，先确认 src/config.py 等模块是否已创建。")
        print("提示: 若失败项属于另一路尚未落地的改动，这是如实结果；"
              "待 Lead 实现后原样复跑：python scripts/g0_check.py")
        print("=" * 78)
        return 1
    print("=" * 78)
    return 0


if __name__ == "__main__":
    sys.exit(main())
