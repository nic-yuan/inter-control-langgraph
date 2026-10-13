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


def rule_matches(rule: Rule, answer: Any) -> bool:
    """判断一条规则是否被回答触发。空回答永不触发。"""
    a = str(answer or "").strip()
    if not a:
        return False
    words = tuple(rule.trigger) or (POS if rule.positive else NEG)
    if not rule.positive:
        return any(w in a for w in words)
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
