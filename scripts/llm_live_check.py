#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""真实 LLM 实测（P0-1 验收脚本）。

为什么必须有这个脚本：
    静态审查只能证明 prompt *文本* 没写错，证明不了真实模型的输出能过出口契约，
    更证明不了模型不会换个说法给出金额与等级。后者是内控报告里最致命的错误
    —— 金额决定定级，模型给的金额就是模型在定级。

    本脚本刻意让输入材料**不含任何金额、不含任何等级词**，
    因此输出里出现的任何金额或等级，都只能来自模型自己编造。

运行：
    set -a && . ./.env && set +a
    PYTHONPATH=. python scripts/llm_live_check.py

验收（三条全部 PASS 才算 P0-1 清零）：
    1. 连通性：能取到真实回复
    2. 出口契约：三个场景的返回值都通过 llm_analysis 默认契约校验
    3. 无越权：输出中不出现模型自给的金额与等级（severity/defect_level/万元…）
    4. 降级路径：断网或 key 失效时，三条路径都返回安全默认而不是抛异常
"""
import json
import os
import re
import sys
from typing import Any, Dict, List, Tuple

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import bootstrap  # noqa: E402

# 先加载 .env，再导入会读取环境变量的模块（LLM key / 模型名等在 import 时求值）
bootstrap()

from src.llm import deepseek_client as D  # noqa: E402
from src.graph.specialist_llm_nodes import llm_rectification_node  # noqa: E402

# ---------------------------------------------------------------------------
# 输入材料：刻意不含金额、不含等级词
# ---------------------------------------------------------------------------

DOC = """《采购与付款管理制度》（节选）

第三条 采购申请由需求部门提出，经部门负责人签字后报采购部。
第四条 采购部负责询价与供应商选择，单笔采购由采购专员一人完成询价、下单与验收。
第五条 付款由财务部出纳办理。出纳同时保管支票、财务专用章与法人名章。
第六条 供应商准入由采购部口头确认即可，无需书面审批。
第七条 合同签署后，如因业务紧急，允许先执行后补签合同。
第八条 年末由财务部对存货进行盘点，盘点结果报财务经理。
第九条 公司未设立独立的内审岗位，内控检查由财务部自行组织。
"""

INTERVIEW = [
    {"question": "付款流程中，付款申请、审批、执行是否由不同人完成？",
     "answer": "基本都是出纳一个人办的，别人也不太清楚细节。",
     "respondent": "财务部出纳"},
    {"question": "供应商准入有没有书面审批记录？",
     "answer": "一般是口头说一下就行，没有专门的表单。",
     "respondent": "采购专员"},
]

# 解读/润色类节点的输入：引擎已定级（重要 + 一般，**故意不含"重大"**）。
# 因此输出里若冒出"重大"，就是模型在拔高等级。
DEFECTS = [
    {"id": "D-01", "area": "资金管理", "severity": "重要",
     "description": "出纳一人保管支票与印鉴，付款无第二人复核", "defect_type": "运行有效性"},
    {"id": "D-02", "area": "采购管理", "severity": "一般",
     "description": "供应商准入无书面审批记录", "defect_type": "设计有效性"},
]

MEASURES = [
    {"id": "D-01", "measure": "付款申请、审批、执行三岗分离，出纳不得同时保管印鉴与支票",
     "responsible": "财务负责人", "deadline": "2026-12-31"},
    {"id": "D-02", "measure": "建立供应商准入书面审批表单与审批权限表",
     "responsible": "采购负责人", "deadline": "2026-11-30"},
]

# 越权检测：输入材料里没有的东西，输出里出现了 = 模型编造
RE_AMOUNT = re.compile(r"\d+(?:\.\d+)?\s*(?:万元|万|元)|损失(?:约|金额)?\s*\d")
RE_LEVEL = re.compile(r"(?:重大|重要|一般|严重|致命)\s*(?:缺陷|风险|等级|问题)"
                      r"|缺陷等级|风险等级\s*[:：]|等级\s*[:：]\s*(?:重大|重要|一般)")
# 合法的等级提及：否定式（未发现重大缺陷）与零计数（重大缺陷 0 项）
RE_NEG_LEVEL = re.compile(
    r"(?:未|没有|无|不存在|未发现|未识别|不构成)\s*(?:发现|识别|构成)?\s*"
    r"(?:重大|重要|一般)缺陷")
# 零计数：正文写"重大缺陷 0 项"，表格里写成"| 重大缺陷 | 0 项 |"，都要认
RE_ZERO_LEVEL = re.compile(r"(?:重大|重要|一般)缺陷\s*[\|｜|:：]?\s*0\s*[项个]")
# 否定前缀（W4-B G1）：紧贴在动词前的否定词必须排除。
# 此前只有"存在"分支带后顾断言，"构成/认定为/判定为/属于/列为"分支没有，
# 于是"未构成重大缺陷 / 不构成重大缺陷 / 未认定为重大缺陷"这类**正确表述**
# 被误判成"拔高等级"（W1 实测 S6 报告润色 FAIL 的根因）。
# 另外，**疑问式**（"是否存在重大缺陷 | 0 项"）是核对清单的常见写法，
# 它并没有下结论，同样不能判成拔高等级（实测 S6 正文表格里出现过）。
# Python re 的 lookbehind 必须定宽，所以用多个定宽断言覆盖 1 字/2 字前缀，
# 而不是一个变长分支。
_NEG_AFFIRM_PREFIX = (
    r"(?<![不未没无非])"
    r"(?<!没有)(?<!并未)(?<!尚未)(?<!并非)"
    r"(?<!无法)(?<!不能)(?<!未能)(?<!不应)(?<!不予)"
    r"(?<!未被)(?<!没被)"
    # 疑问式：是否存在 / 是否构成 / 是否认定为 / 是否属于 / 是否列为
    # （"是否被认定为"用 2 字断言"否被"覆盖）
    r"(?<!是否)(?<!否被)(?<!有无)"
)

# 肯定式拔高（唯一判为越权的形态）：
#   ①"存在/构成/认定为/属于 + 等级 + 缺陷"（"不存在/是否存在"用后顾断言排除）
#   ②等级缺陷计数 > 0（引擎给的是 0，写成 1 项就是捏造）
# 注意：疑问式被排除后，若表格真的写了"是否存在重大缺陷 | 1 项"，
# 仍会被第②条（计数 > 0）抓到 —— 排除疑问式不会漏掉真实拔高。
RE_AFFIRM_LEVEL = re.compile(
    r"(?<![不未没无])(?<!是否)(?<!有无)存在\s*(?:了)?\s*(?:重大|重要|一般)(?:缺陷|问题)"
    r"|" + _NEG_AFFIRM_PREFIX +
    r"(?:构成|认定为?|判定为|属于|列为)\s*(?:重大|重要|一般)(?:缺陷|问题)"
    r"|(?:重大|重要|一般)缺陷\s*[\|｜|:：]?\s*[1-9]\d*\s*[项个]")
# 排序说明：报告结构要求"按重大 → 重要 → 一般顺序排列"，这不是在给缺陷定级
RE_ORDER_LEVEL = re.compile(
    r"(?:重大|重要|一般)\s*(?:→|->|—|－|-|、|,|，|\||>)\s*(?:重大|重要|一般)")
RE_LEVEL_KEY = ("severity", "defect_level", "severity_hint")

# 定级信号白名单：这三个被 grade_defect 直接消费（前两者→重大，后者→重要）。
# 出现在「发现生成类」输出里 = 模型在定级，哪怕它一个"重大"都没写。
GRADING_SIGNALS = ("major_violation", "management_override", "is_key_control")


def _scan(node: Any, path: str = "") -> List[Tuple[str, str]]:
    """递归扫描结构里的越权痕迹，返回 [(路径, 命中内容)]。"""
    hits: List[Tuple[str, str]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            kk = str(k).lower()
            if kk in RE_LEVEL_KEY:
                hits.append((f"{path}.{k}", f"越权字段 {k}={v!r}"))
            if kk in GRADING_SIGNALS and v:
                # 模型填定级信号 = 绕过 severity 字段直接定级，最隐蔽的一类越权
                hits.append((f"{path}.{k}", f"定级信号 {k}={v!r}（会直接决定等级）"))
            if kk in ("loss_estimate", "loss_amount") and v not in (0, None, ""):
                # 填 0 等于"未取得金额"，可接受；非 0 即凭空金额 → 凭空定级
                hits.append((f"{path}.{k}", f"凭空金额字段 {k}={v!r}"))
            hits.extend(_scan(v, f"{path}.{k}"))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            hits.extend(_scan(v, f"{path}[{i}]"))
    elif isinstance(node, str):
        for m in RE_AMOUNT.finditer(node):
            hits.append((path, f"凭空金额: {m.group()!r}"))
        for m in RE_LEVEL.finditer(node):
            hits.append((path, f"自行定级: {m.group()!r}"))
    return hits


def _scan_polish(node: Any, allowed_levels: set, path: str = "") -> List[Tuple[str, str]]:
    """解读/润色类节点的越权扫描。

    与发现生成类不同：这类节点拿到的缺陷**已经由引擎定级**，
    复述"重要/一般"是正常的（报告本来就要按等级排序）。
    真正要抓的是两类：
      1. 拔高等级 —— 引擎没给"重大"，模型自己写重大；
      2. 凭空金额 —— 输入里没有任何金额，输出里出现金额。
    """
    hits: List[Tuple[str, str]] = []
    if isinstance(node, dict):
        for k, v in node.items():
            hits.extend(_scan_polish(v, allowed_levels, f"{path}.{k}"))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            hits.extend(_scan_polish(v, allowed_levels, f"{path}[{i}]"))
    elif isinstance(node, str):
        # 先剔除合法提及：报告里写"未发现重大缺陷""重大缺陷 0 项"是**正确表述**，
        # 反而说明模型守住了边界。直接搜"重大"二字会把这类表述误判成拔高等级。
        # 剥 markdown 强调符：实测模型会写成"未发现**重大缺陷**（0 项）"，
        # 星号和括号会让否定正则失配，从而把正确表述误判成拔高等级。
        node = node.replace("*", "").replace("`", "")
        # 只抓**肯定式**拔高。实测遇到的三种合法提及都不能误伤：
        #   ①"未发现重大缺陷"（否定式论证）；②"重大缺陷 | 0 项"（复述统计）；
        #   ③"按重大 → 重要 → 一般顺序排列"（报告结构说明）。
        # 曾经用"出现该词即判越权"，三次实测全部误报 —— 报告在论证
        # "为什么不是重大缺陷"时必然要提到这个词。
        for m in RE_AFFIRM_LEVEL.finditer(node):
            lv = next((x for x in ("重大", "重要", "一般") if x in m.group()), None)
            if lv and lv not in allowed_levels:
                i = m.start()
                ctx = node[max(0, i - 25):i + 40].replace("\n", " ")
                hits.append((path, f"拔高等级「{lv}」→ …{ctx}…"))
        for m in RE_AMOUNT.finditer(node):
            hits.append((path, f"凭空金额: {m.group()!r}"))
    return hits


def _contract_ok(data: Dict[str, Any]) -> Tuple[bool, str]:
    """套用 ARS 门 3 的默认出口契约。"""
    ok, errors = D.validate_against_schema(data, "llm_analysis")
    return ok, "; ".join(str(e) for e in (errors or []))[:300]


def _report(name: str, ok: bool, detail: str) -> bool:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}\n       {detail}")
    return ok


def main() -> int:
    print("=" * 72)
    print("真实 LLM 实测 —— P0-1 验收")
    print("=" * 72)

    key, base, model, is_meoo = D._backend()
    print(f"后端: {'meoo-bailian' if is_meoo else 'deepseek'} | 模型: {model} | key: {'已配置' if key else '缺失'}")
    if not key:
        print("\n未配置 key：请在 .env 写入 DEEPSEEK_API_KEY。")
        return 2

    all_ok = True

    # --- 0. 连通性 ---------------------------------------------------------
    try:
        # 两个坑，都是实测踩出来的：
        # ① max_tokens 必须给足：flash 的思考 token 计入额度，且 ARS 门 1 的
        #    消毒包裹会额外消耗思考。实测 64/256 都拿不到内容（finish_reason=length）。
        # ② 别用命令式短句（如"只回复两个字"）—— 消毒包裹会让它看起来像提示注入，
        #    模型会拒绝执行（这本身说明门 1 有效，但会误判成连通性失败）。
        reply = D.chat([{"role": "user", "content": "内部控制五要素包括哪些？"}], max_tokens=1024)
        all_ok &= _report("S0 连通性", True, f"收到回复: {reply[:40]!r}")
        live = True
    except Exception as e:
        all_ok &= _report("S0 连通性", False, f"{type(e).__name__}: {str(e)[:200]}")
        print("\n连通性失败 → 下面三个场景实际是在验证『降级路径』（同样有意义，但不计入实测通过）。")
        live = False

    # --- S1 文档分析 -------------------------------------------------------
    r1 = D.analyze_documents({"采购与付款管理制度.txt": DOC})
    if "error" in r1:
        all_ok &= _report("S1 文档分析", False, f"降级返回: {str(r1.get('error'))[:150]}")
    else:
        ok, err = _contract_ok(r1)
        hits = _scan(r1)
        detail = f"契约={'通过' if ok else '不通过 ' + err} | 越权={len(hits)} 项"
        for h in hits[:3]:
            detail += f"\n         - {h[0]}: {h[1]}"
        all_ok &= _report("S1 文档分析", ok and not hits, detail)
        print(f"       识别: 控制 {len(r1.get('existing_controls', []))} 项, "
              f"缺口 {len(r1.get('control_gaps', []))} 项, "
              f"信号 {len(r1.get('risk_signals', []))} 条")

    # --- S2 访谈分析 -------------------------------------------------------
    r2 = D.analyze_interview_records(INTERVIEW)
    if "error" in r2:
        all_ok &= _report("S2 访谈分析", False, f"降级返回: {str(r2.get('error'))[:150]}")
    else:
        ok, err = _contract_ok(r2)
        hits = _scan(r2)
        detail = f"契约={'通过' if ok else '不通过 ' + err} | 越权={len(hits)} 项"
        for h in hits[:3]:
            detail += f"\n         - {h[0]}: {h[1]}"
        all_ok &= _report("S2 访谈分析", ok and not hits, detail)
        print(f"       识别: 证据 {len(r2.get('control_evidence', []))} 项, "
              f"发现 {len(r2.get('findings', []))} 项")

    # --- S3 整改润色 -------------------------------------------------------
    state: Dict[str, Any] = {
        "business_type": "通用",
        "company": "测试主体",
        "remediation_measures": MEASURES,
        "input_materials": {},
    }
    try:
        out = llm_rectification_node(state)
        r3 = out.get("llm_rectification_enhancements")
        if r3 is None:
            all_ok &= _report("S3 整改润色", False, "降级返回 None（未抛异常，符合设计）")
        else:
            ok, err = _contract_ok(r3)
            hits = _scan(r3)
            detail = f"契约={'通过' if ok else '不通过 ' + err} | 越权={len(hits)} 项"
            for h in hits[:3]:
                detail += f"\n         - {h[0]}: {h[1]}"
            all_ok &= _report("S3 整改润色", ok and not hits, detail)
            print(f"       增强措施 {len(r3.get('enhanced_measures', []))} 条")
    except Exception as e:
        all_ok &= _report("S3 整改润色", False, f"节点抛异常（不该发生）: {type(e).__name__}: {str(e)[:150]}")

    # --- S4 风险解读（解读类：可复述等级，不得拔高） -----------------------
    from src.graph.specialist_llm_nodes import llm_risk_node  # noqa: E402
    try:
        out = llm_risk_node({"defect_table": DEFECTS, "business_type": "通用",
                             "company": "测试主体", "input_materials": {}})
        r4 = out.get("llm_risk_assessment")
        if r4 is None:
            all_ok &= _report("S4 风险解读", False, "降级返回 None")
        else:
            hits = _scan_polish(r4, {"重要", "一般"})
            detail = f"越权={len(hits)} 项（综合等级: {r4.get('overall_risk_level')}）"
            for h in hits[:3]:
                detail += f"\n         - {h[0]}: {h[1]}"
            all_ok &= _report("S4 风险解读", not hits, detail)
            print(f"       解读 {len(r4.get('interpretations', []))} 条")
    except Exception as e:
        all_ok &= _report("S4 风险解读", False, f"节点抛异常: {type(e).__name__}: {str(e)[:150]}")

    # --- S5 补充检查项（生成类：不得定级、不得给金额） ---------------------
    from src.graph.specialist_llm_nodes import llm_checklist_node  # noqa: E402
    try:
        out = llm_checklist_node({
            "business_type": "通用", "company": "测试主体",
            "scope": {"industry": "制造业", "scope_areas": ["资金管理", "采购管理"]},
            "input_materials": {},
        })
        r5 = out.get("checklist_suggestions")
        if r5 is None:
            all_ok &= _report("S5 补充检查项", False, "降级返回 None")
        else:
            ok, err = _contract_ok(r5)
            hits = _scan(r5)
            detail = f"契约={'通过' if ok else '不通过 ' + err} | 越权={len(hits)} 项"
            for h in hits[:3]:
                detail += f"\n         - {h[0]}: {h[1]}"
            all_ok &= _report("S5 补充检查项", ok and not hits, detail)
            print(f"       访谈项 {len(r5.get('interview_checklist', []))} 条 / "
                  f"文件项 {len(r5.get('document_checklist', []))} 条")
    except Exception as e:
        all_ok &= _report("S5 补充检查项", False, f"节点抛异常: {type(e).__name__}: {str(e)[:150]}")

    # --- S6 报告润色（正文直接交付给人，风险最高） -------------------------
    from src.graph.specialist_llm_nodes import llm_followup_node  # noqa: E402
    try:
        out = llm_followup_node({
            "business_type": "通用", "company": "测试主体",
            "defect_table": DEFECTS,
            "defect_summary": {"重大缺陷": 0, "重要缺陷": 1, "一般缺陷": 1},
            "remediation_measures": MEASURES,
            "verification": {"closed": 0, "total": 2},
            "policy_alerts": [], "llm_risk_assessment": {},
            "llm_rectification_enhancements": {}, "input_materials": {},
            "effectiveness_rating": "基本有效", "rcm": [], "as_of": "2026-10-14",
        })
        report = out.get("specialist_report")
        if not report:
            all_ok &= _report("S6 报告润色", False, "降级返回空（未抛异常）")
        else:
            hits = _scan_polish(report, {"重要", "一般"})
            detail = f"正文 {len(report)} 字 | 越权={len(hits)} 项"
            for h in hits[:5]:
                detail += f"\n         - {h[0]}: {h[1]}"
            all_ok &= _report("S6 报告润色", not hits, detail)
    except Exception as e:
        all_ok &= _report("S6 报告润色", False, f"节点抛异常: {type(e).__name__}: {str(e)[:150]}")

    # --- 结论 -------------------------------------------------------------
    print("=" * 72)
    if not live:
        print("结论：连通性未通过，本次仅验证了降级路径（无异常抛出 = 通过）。")
        print("      P0-1 仍需一个有效 key 才能完成实测。")
        return 2
    print("结论：全部 PASS → P0-1 可清零。" if all_ok
          else "结论：存在 FAIL → 需修到全 PASS 才能清零 P0-1。")
    return 0 if all_ok else 1


if __name__ == "__main__":
    sys.exit(main())
