"""
插件协议（W4）

设计目标：新增一个内控检查域 = 新增一个文件，**不改动基座任何代码**。

一个插件声明一批"检查规则"（Rule）。规则是纯数据，由基座统一求值，因此
插件不可能引入新的执行路径，也不可能影响确定性（use_llm=False 可离线复现）。

规则语义
--------
问卷回答有两种措辞方向：

* 反向措辞（默认，positive=False）：问"是否建立了XX控制"，回答里出现
  "未/无/没有/否" 等否定词 = 控制缺失 → 触发缺陷。
* 正向措辞（positive=True）：问"是否存在XX风险迹象"，回答里出现
  "是/存在/有/发生过" → 触发缺陷。

匹配方式统一为子串匹配（兼容"未建立"、"无"、"否"、"未分离"等口语回答）。
空白回答视为"未回答"，不触发任何规则 —— 未回答不是缺陷证据，不能据此定性。

重要：规则里的 loss_hint 只是行业参考量级，**不参与缺陷分级**。分级由
signals 定性判定；只有被检查单位提供量化金额（case["loss_estimates"]）时才
走金额阈值。此约束继承自 2026-10-14 的 P0 修复，插件不得绕过。
"""

import re
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Sequence, Tuple


# 反向措辞规则常用的否定触发词
NEG = ("未", "无", "没", "没有", "否", "缺失", "未建立", "尚未", "缺少")
# 正向措辞规则常用的肯定触发词
POS = ("是", "存在", "有", "发生过", "曾发生", "出现过")


@dataclass(frozen=True)
class Rule:
    """一条检查规则（纯数据）。"""

    key: str                      # 问卷键，同时也是证据编号 Q:<key>
    area: str                     # 风险领域（用于 RCM / 整改手册归类）
    description: str              # 缺陷描述（进报告的原文）
    question: str = ""            # 问卷题干（用于动态出题；留空则不出题，仅做解析）
    coso_element: str = "控制活动"  # COSO 五要素
    signals: Dict[str, Any] = field(default_factory=dict)
    trigger: Sequence[str] = ()   # 命中任一即触发；留空则用默认词表
    positive: bool = False        # True=正向措辞（答"是"触发）
    loss_hint: Optional[float] = None   # 行业参考量级，仅提示，不参与分级
    basis_hint: str = ""          # 适用制度（进"依据"列）
    # 整改：(措施, 责任部门, 天数, 控制目标)
    remediation: Optional[Tuple[str, str, int, str]] = None
    frequency: str = "日常"        # 控制频率（RCM）
    responsible: str = "业务部门"   # 责任部门（RCM）
    standard_ref: str = ""         # 所依据的应用指引编号等，便于按域统计


@dataclass(frozen=True)
class Plugin:
    """一个检查域插件。"""

    id: str
    name: str
    version: str = "1.0.0"
    description: str = ""
    rules: Tuple[Rule, ...] = ()
    # 需要外部数据/API 才能判定（如证照核验）。默认不加载，须显式开启，
    # 避免"没有外部数据源却装作查过"。
    requires_external: bool = False
    enabled: bool = True
    # 适用画像关键词；为空表示通用。命中则优先推荐（用于问卷动态出题）
    scope_keywords: Tuple[str, ...] = ()

    def question_keys(self) -> Tuple[str, ...]:
        return tuple(r.key for r in self.rules)


# 前置否定词。用于正向规则：回答"不存在"不应被"存在"命中
_NEG_PREFIX = ("不", "未", "无", "没", "非")


# ---------------------------------------------------------------------------
# 自由文本语义归一化（W12）
#
# 子串匹配的实测漏判率 50%：真实使用者写的是"财务就一个人，采购付款记账都是她做"，
# 不是下拉框里的"否"。八个真实缺陷里只认出四个 —— 一台稳定输出假阴性的机器，
# 比直接报错更危险，因为它让人以为查过了。
#
# 解决办法不是往词表里堆词（永远堆不完），而是先把回答归一化成"控制存在性判定"，
# 再由规则按判定结果匹配。四类判定：
#   absent  —— 明确没有这项控制
#   weak    —— 有，但不足以构成有效控制（过期/口头/兼岗/部分/凭经验）
#   present —— 明确有且有效
#   unknown —— 无法判定（不触发规则，但必须披露，不得静默丢弃）
# ---------------------------------------------------------------------------

# 否定的是"被描述对象"而非"控制本身"的常见说法，不得当作控制缺失
_NEUTRALIZE = ("无异议", "无异常", "无问题", "无重大差异", "没有异常",
               "没有差异", "无保留", "无差错", "无差异",
               # "复核无异常，无需整改" 是在报告控制良好，不是在承认控制缺失
               "无需整改", "无需改进", "无需调整", "无需修补")

# 「否定的是结果，不是控制」——"检查未发现异常" / "内控评价未发现重大缺陷"
# 都是在报告控制有效，而 "未" 本身又是控制缺失的强信号（"未建立""未分离"）。
# 只靠词表挡不住组合，必须用模式：否定词 + 结果动词 + 异常类名词。
# 实测（W14，72 条语料）：不加这条，5 条"控制良好"的回答被凭空判成缺陷。
_RESULT_NEG_RE = re.compile(
    r"(未|没有|无|不曾|从未|尚未)"
    r"(发现|出现|发生|产生|造成|存在|见|见过)"
    r"[^，。；、]{0,10}"
    r"(异常|差异|问题|差错|错误|缺陷|损失|偏差|不符|漏洞)"
)

# 答非所问 / 态度含糊：判不得"有"也判不得"没有"，一律 unknown 交人工
# （优先级高于缺失判定——"退款有没有复核？一般没问题"既不是有也不是没有）
_AMBIGUOUS_MARKS = (
    "没问题", "没有问题", "还行", "差不多", "一般没", "视情况", "看情况",
    "不确定", "不清楚", "不知道", "待确认", "说不好", "看领导", "应该是",
)

# 控制缺失：最强信号，优先于其他一切判定
_ABSENT_MARKS = (
    # 下拉框的标准否定取值必须在这里：光靠 NEG 词表会在语义分支上漏掉"否"
    "否", "不是", "不正确", "无", "未", "没",
    "没有", "未有", "尚未", "缺少", "缺失", "未建立", "未设置",
    "不设", "从未", "不曾", "没查", "没做", "没设", "还没", "来不及", "不经",
    "未经", "无需", "未执行", "未开展", "未进行", "未履行", "未分离",
    "做不到", "无法提供", "不清楚有没有",
    # W16 实测补录：新域上线后跑出的漏判——"拿不到报表" 语义是"根本拿不到"，
    # 但因不含"没有/未/无"落到 unknown，等于把缺陷当成了无法判定。
    "拿不到", "得不到", "收不到", "无法获取", "无法取得", "给不出",
    # W14 实测补录（72 条真实语料）：以下措辞此前一律漏判为 unknown
    "一人保管", "一人负责", "一人经手", "一人包办", "一人操作", "一手包办",
    "兼做", "兼管", "补签", "倒签",
)

# 控制存在但明显不足：这类回答按"有"处理会漏掉真实缺陷
_WEAK_MARKS = (
    "口头", "凭经验", "经验判断", "一个人", "只有一人", "兼岗", "兼任", "一身兼",
    "自己就", "自己就", "直接改", "直接定", "直接上线", "去年", "之前做过",
    "偶尔", "有时", "部分", "还没来得及", "尚未更新", "已过期", "过期",
    "很久没", "但仅", "仅限", "流于形式", "走过场", "未及时", "不及时",
    "手工台账", "熟人", "老板一人", "一人决定", "无人复核", "无人审批",
    "没有第二", "无第二", "未复核", "无复核", "未审批", "无审批",
)

# 控制存在且有效：只有明确表述才判 present，避免把含糊回答洗白
_PRESENT_MARKS = (
    "有独立", "已建立", "已注册", "已设置", "已执行", "已完成", "已开展",
    "定期", "每季度", "每月", "每周", "每年", "每日", "均经", "均须", "均已",
    "严格执行", "独立评审", "二次复核", "独立复核", "分级审批", "设置了",
    "建立了", "设立了", "有专人", "有明确", "有书面", "有记录",
    # W14 实测补录：这些标准正面表述此前落到 unknown（被当作"无法判定"上报）
    "已分离", "已设立", "已分工", "分级授权", "分级执行", "双人复核", "双人到场",
)


# ---------------------------------------------------------------------------
# 四态标准取值（W19 / R1）
#
# 界面此前只有「是 / 否 / 未回答」，而真实控制状态有四种。最要命的是
# "有制度但不执行"——实务中最常见的情况——在两个格子之间无处安放：
# 选"是"缺陷凭空消失，选"否"被判成设计缺陷（可制度明明存在）。
# 底层 classify_answer 早就能返回 weak，但界面给不出这个选项，等于白有：
# 116 条规则里只有 2 条带运行缺陷信号，运行缺陷几乎永远出不来。
#
# 反向规则问"控制是否存在"、正向规则问"风险迹象是否存在"，措辞必须分开，
# 否则"已建立且有效执行"出现在风险类题目上语义完全反了。
# ---------------------------------------------------------------------------

NA_ANSWER = "不适用"

# (界面文案, verdict)：control=控制存在性题，risk=风险迹象题
FOUR_STATE_OPTIONS: Dict[str, Tuple[Tuple[str, str], ...]] = {
    "control": (
        ("已建立且有效执行", "present"),
        ("有制度但执行不到位", "weak"),
        ("未建立", "absent"),
        (NA_ANSWER, "unknown"),
    ),
    "risk": (
        ("存在风险迹象", "present"),
        ("偶有发生", "weak"),
        ("不存在", "absent"),
        (NA_ANSWER, "unknown"),
    ),
}

# 精确取值映射：下拉框取值不许靠词表猜，必须显式命中（"不适用"尤其不能被
# 词表里的"不""未"之类反推成 absent，那是把回避当成缺陷）
_EXPLICIT_VERDICTS: Dict[str, str] = {
    label: verdict
    for opts in FOUR_STATE_OPTIONS.values()
    for label, verdict in opts
}


def is_not_applicable(answer: Any) -> bool:
    """回答是否为「不适用」。选它 = 本公司无此业务，须从覆盖率分母中扣除。"""
    return str(answer or "").strip() in (NA_ANSWER,)


def classify_answer(answer: Any) -> str:
    """把任意措辞的回答归一化为控制存在性判定（absent/weak/present/unknown）。"""
    a = str(answer or "").strip()
    if not a:
        return "unknown"
    # 下拉框的标准取值优先：显式映射，不走词表
    if a in _EXPLICIT_VERDICTS:
        return _EXPLICIT_VERDICTS[a]
    for n in _NEUTRALIZE:
        a = a.replace(n, "")
    a = _RESULT_NEG_RE.sub("", a)
    if any(m in a for m in _AMBIGUOUS_MARKS):
        return "unknown"
    if any(m in a for m in _ABSENT_MARKS):
        return "absent"
    if any(m in a for m in _WEAK_MARKS):
        return "weak"
    if any(m in a for m in _PRESENT_MARKS):
        return "present"
    # 兜底：单独的"有/是"也算存在，"否/无"已在上一步处理
    if a in ("有", "是", "yes", "Y", "y"):
        return "present"
    return "unknown"


# 通用否定词：单独出现只能说明"措辞是否定"，不能说明"控制缺失"。
# 归一化判 present / unknown 时把它们从 trigger 里剔除，避免绕过语义判定。
# 注意只收**单词**，组合词（"未分离""未建立"）是领域专词，必须保留。
_GENERIC_NEG = frozenset((
    "无", "没有", "没", "未", "否", "不是", "尚未", "缺少", "缺失",
    "未曾", "从不", "无需", "不需", "不会", "不能",
))


def rule_matches(rule: Rule, answer: Any) -> bool:
    """判断一条规则是否被回答触发。空回答永不触发。

    主判据是语义归一化结果；插件显式声明的 `trigger` 词表作为**附加**判据
    （取并集），保证既有语料零回归的同时提升自由文本召回。
    """
    a = str(answer or "").strip()
    if not a:
        return False
    verdict = classify_answer(a)

    if not rule.positive:
        # 控制缺失或不足 → 构成缺陷
        if verdict in ("absent", "weak"):
            return True
        # 归一化已认定为「控制存在」或「无法判定」时，不得再用通用否定词反推缺陷。
        # W14 实测：归一化修好后，"账实相符，无差异"（含"无"）、"复核无异常，无需整改"
        # （含"无需"）、"不确定有没有"（含"没有"）仍被 trigger 子串命中，等于
        # 把良好控制与含糊回答都判成缺陷 —— 归一化被 trigger 旁路，白修。
        # 领域专词（"未分离""未建立"这类组合词）不在过滤表内，不会被误伤。
        words = tuple(rule.trigger) or ()
        if verdict in ("present", "unknown"):
            words = tuple(w for w in words if w not in _GENERIC_NEG)
        return bool(words) and any(w in a for w in words)

    # 正向规则：答"存在风险迹象"才触发
    if verdict == "present":
        return True
    words = tuple(rule.trigger) or POS
    return _positive_hit(a, words)


def _positive_hit(a: str, words) -> bool:
    """正向规则匹配：命中词前面紧跟否定词时不算命中。

    "不存在管理层凌驾迹象" 若按子串匹配会被 "存在" 命中，从而把"没有风险"
    误判成"存在重大缺陷" —— 这属于凭空定级，必须挡住。
    """
    for w in words:
        start = 0
        while True:
            i = a.find(w, start)
            if i < 0:
                break
            if i > 0 and a[i - 1] in _NEG_PREFIX:
                start = i + 1
                continue
            return True
    return False
