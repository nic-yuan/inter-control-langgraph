"""
政策雷达（主动模式 / Policy Radar）

维护跨境（Temu / TikTok / CE / FCC / VAT / GPSR 等）与物流领域的近期政策/平台规则变更，
按商家画像（行业 / 平台 / 市场）匹配，生成"待办"（动作 + 依据 + 截止日）并推送。

重要合规提示：
- 以下为"政策追踪知识"，由人工/接口定期维护，可能滞后或变化；
- 重大合规动作请以目的国主管机关与平台官方最新规则为准；
- 本模块只生成"待办提醒"，不构成法律/税务意见。
"""

from typing import Dict, List, Any
import os

# ── 数据新鲜度管理（2026-10-12 新增）─────────────────────────────
# LAST_REVIEWED：人工最后一次核对下方政策库的日期。
# 展示层会把它打在每份政策待办上——超过 POLICY_STALE_DAYS 天未核对，
# 输出会带「数据已过期」警示，避免拿旧政策当最新规则演示/交付。
# 维护方式：每次人工核对后更新这里，或设置环境变量 POLICY_RADAR_LAST_REVIEWED=YYYY-MM-DD。
LAST_REVIEWED: str = os.environ.get("POLICY_RADAR_LAST_REVIEWED", "2026-10-13")
POLICY_STALE_DAYS: int = int(os.environ.get("POLICY_RADAR_STALE_DAYS", "60"))


def _days_since_reviewed() -> int:
    """返回距最后核对日期的天数；解析失败返回 -1。"""
    from datetime import date
    try:
        y, m, d = (int(x) for x in LAST_REVIEWED.split("-"))
        return (date.today() - date(y, m, d)).days
    except Exception:
        return -1


def freshness_notice() -> str:
    """根据数据新鲜度返回警示语（供输出层拼接到政策待办末尾）。"""
    days = _days_since_reviewed()
    if days < 0:
        return "⚠️ 政策库核对日期无法解析，请先设置 POLICY_RADAR_LAST_REVIEWED。"
    if days > POLICY_STALE_DAYS:
        return (f"⚠️ 政策库已 {days} 天未人工核对（最后核对：{LAST_REVIEWED}），"
                f"内容可能过期，正式使用前请逐条核实官方最新规则。")
    return f"政策库最后人工核对：{LAST_REVIEWED}（{days} 天前）。"


# 近期政策/平台规则变更知识库（持续维护，需以官方最新为准）
# 生效中的政策标注"生效中"，新政策标注预计截止日期
#
# ── 逐条核实状态（2026-10-13 人工核对，W0-R3）────────────────────────
# 已核实并修订：EU-DPP-2026（原截止日错误）、EU-DATA-ACT-2026（原适用日错误）
# 已核实无误：EU-GPSR-2024、US-DEMINIMIS-2025、EU-CBAM-2026、CN-EXPRESS-2024
# 无法独立核实（平台内部规则/行政程序进展），使用时必须二次确认：
#   US-301-TARIFF-2026（USTR 复审进展与税率以 USTR 公告为准）
#   TEMU-SEMIOUT-2026（Temu 半托管规则以商家后台规则中心为准）
#   TIKTOK-LIVE-COMPLIANCE-2026（TikTok Shop 政策中心为准）
#   US-CPSC-ECOM-2026（CPSC eFiling 与平台责任以 CPSC 公告为准）
# ────────────────────────────────────────────────────────────────
POLICY_UPDATES: List[Dict[str, Any]] = [
    # ── 重大 · 持续生效中的历史政策 ──
    {
        "id": "EU-GPSR-2024",
        "title": "欧盟《通用产品安全法规》(GPSR) 持续生效",
        "date": "2024-12-13",
        "markets": ["欧盟", "欧洲"],
        "platforms": ["Temu", "TikTok Shop", "Amazon"],
        "industries": ["跨境"],
        "summary": "在欧盟销售的非食品消费品须有欧盟授权代表、合规技术文件、可追溯标签与在线安全信息。已全面执行。",
        "action": "持续维护授权代表关系；定期核查技术文件有效性；新 SKU 上架前确认 GPSR 合规。",
        "deadline": "持续生效",
        "severity": "重大",
        "basis": "EU 2023/988 (GPSR)",
        "verify_source": "欧盟委员会 / 各成员国市场监督机构",
    },
    {
        "id": "US-DEMINIMIS-2025",
        "title": "美国对华小额包裹免税（de minimis）已取消",
        "date": "2025-05-02",
        "markets": ["美国"],
        "platforms": ["Temu", "TikTok Shop"],
        "industries": ["跨境"],
        "summary": "原 800 美元以下入境免税待遇终止，跨境小包需正式报关并缴纳关税。已全面执行。",
        "action": "维护海外仓备货节奏；持续监测关税税率变动；优化到岸成本核算。",
        "deadline": "持续生效",
        "severity": "重大",
        "basis": "美国 CBP 行政令",
        "verify_source": "U.S. Customs and Border Protection",
    },
    # ── 2026 新增/更新政策 ──
    {
        # 2026-10-13 核实修订：原条目称"2026-07-01 电池/电子/纺织全面生效"与事实不符。
        # 实际：DPP 中央登记系统 2026-07-19 上线（Reg.(EU) 2026/1778）；电池护照自
        # 2027-02-18 强制（电池法规 (EU) 2023/1542）；首批 ESPR 授权法案 2026–2027
        # 陆续出台，纺织/钢铁等实际合规约在 2028–2030。
        "id": "EU-DPP-2026",
        "title": "欧盟数字产品护照（DPP）分批落地：登记系统已上线，电池 2027 起强制",
        "date": "2026-07-19",
        "markets": ["欧盟", "欧洲"],
        "platforms": ["Temu", "TikTok Shop", "Amazon"],
        "industries": ["跨境"],
        "summary": "ESPR（(EU) 2024/1781）框架下 DPP 中央登记系统已于 2026-07-19 上线；电池（EV/LMT/>2kWh 工业电池）护照自 2027-02-18 强制，玩具 2030-08-01、洗涤剂 2029-09-23；纺织/钢铁/铝等为优先品类，授权法案 2026–2027 陆续出台，实际合规约 2028–2030。",
        "action": "按品类对表：电池类立即启动 DPP 数据采集与登记；纺织/电子/家具等关注授权法案出台节奏，先做 BOM 与供应链数据结构化；提前对接欧盟 DPP 登记系统。",
        "deadline": "电池 2027-02-18；其余品类按授权法案 2028-2030",
        "severity": "重大",
        "basis": "EU ESPR (EU) 2024/1781 + 电池法规 (EU) 2023/1542 + DPP 登记实施条例 (EU) 2026/1778",
        "verify_source": "欧盟委员会 ESPR 工作计划 / 各国市场监督机构",
        "verified": "2026-10-13",
    },
    {
        "id": "US-301-TARIFF-2026",
        "title": "美国 301 关税新清单调整（2026 年复审）",
        "date": "2026-03-01",
        "markets": ["美国"],
        "platforms": ["Temu", "TikTok Shop", "Amazon"],
        "industries": ["跨境"],
        "summary": "USTR 2026 年复审可能上调部分品类 301 关税（家居、电子配件等），关税成本推高。",
        "action": "监测复审进展；评估受影响 SKU 占比；测算加税后到岸成本与售价调整方案。",
        "deadline": "待定（关注 USTR 公告）",
        "severity": "重大",
        "basis": "美国 USTR 301 条款复审",
        "verify_source": "U.S. Trade Representative (USTR)",
    },
    {
        "id": "TEMU-SEMIOUT-2026",
        "title": "Temu 半托管本地备货率与 SLA 考核升级",
        "date": "2026-02-01",
        "markets": ["美国", "欧洲"],
        "platforms": ["Temu"],
        "industries": ["跨境"],
        "summary": "半托管商家本地仓履约占比门槛从 60% 提至 80%，发货时效从 48h 缩至 24h；设罚款红线。",
        "action": "扩大本地仓 SKU 覆盖；接入仓内出库 SLA 监控；建立时效预警 → 赔付预案 → 罚款申诉流程。",
        "deadline": "2026-09-30",
        "severity": "重要",
        "basis": "Temu 半托管 2026 Q1 规则更新",
        "verify_source": "Temu 商家后台规则中心",
    },
    {
        "id": "TIKTOK-LIVE-COMPLIANCE-2026",
        "title": "TikTok Shop 直播合规强化（欧美区）",
        "date": "2026-04-01",
        "markets": ["美国", "欧盟"],
        "platforms": ["TikTok Shop"],
        "industries": ["跨境"],
        "summary": "欧美区加强对直播话术、功效宣称、价格对比的合规审核，引入 AI 实时审核 + 违规计分清退。",
        "action": "建立直播话术合规清单与前置审核；培训主播；禁售品自动拦截；留存直播回放备查。",
        "deadline": "2026-08-01",
        "severity": "重要",
        "basis": "TikTok Shop 内容政策 2026 更新",
        "verify_source": "TikTok Shop 政策中心",
    },
    {
        "id": "EU-CBAM-2026",
        "title": "欧盟碳边境调节机制（CBAM）过渡期报告义务",
        "date": "2026-01-01",
        "markets": ["欧盟"],
        "platforms": [],
        "industries": ["跨境"],
        "summary": "高碳产品（钢铁、铝、水泥等）进口须提交季度 CBAM 报告，披露隐含碳排放数据。",
        "action": "排查受 CBAM 品类 SKU；向供应商索取碳数据；建立季度报告模板。",
        "deadline": "2026-12-31",
        "severity": "一般",
        "basis": "EU CBAM Regulation 2023/956",
        "verify_source": "欧盟委员会 CBAM 过渡注册系统",
    },
    {
        # 2026-10-13 核实修订：原条目把适用日写成 2026-09-12，实际为 2025-09-12 起适用
        # （2024-01-11 生效），即本条已处于"已生效"状态，不再是未来待办。
        "id": "EU-DATA-ACT-2026",
        "title": "欧盟《数据法案》（Data Act）已适用",
        "date": "2025-09-12",
        "markets": ["欧盟"],
        "platforms": ["Temu", "TikTok Shop", "Amazon"],
        "industries": ["跨境"],
        "summary": "联网产品用户数据访问与共享新规，自 2025-09-12 起适用：要求就收集的用户数据提供便携与共享机制，并限制不公平的数据共享合同条款。",
        "action": "复核联网产品（含智能硬件/家电）数据收集范围与用户访问通道；更新隐私政策与数据共享条款；建立用户数据导出与云服务商切换流程。",
        "deadline": "已生效（2025-09-12 起适用）",
        "severity": "一般",
        "basis": "EU Data Act (EU) 2023/2854",
        "verify_source": "欧盟委员会 Data Act 专页 / 各成员国主管机关",
        "verified": "2026-10-13",
    },
    {
        "id": "US-CPSC-ECOM-2026",
        "title": "美国 CPSC 强化电商平台消费品安全责任",
        "date": "2026-01-01",
        "markets": ["美国"],
        "platforms": ["Temu", "TikTok Shop", "Amazon"],
        "industries": ["跨境"],
        "summary": "CPSC 要求平台承担第三方卖家产品安全连带责任，强化儿童/家居/电子类产品合规。",
        "action": "排查高风险品类（儿童、家居、电子）；确认 CPSC 认证与测试报告在有效期；建立产品召回预案。",
        "deadline": "2026-06-30",
        "severity": "重要",
        "basis": "CPSC eFiling & 平台责任政策",
        "verify_source": "U.S. CPSC",
    },
    # ── 物流专项 ──
    {
        "id": "CN-EXPRESS-2024",
        "title": "《快递暂行条例》配套：跨境物流清关与数据安全",
        "date": "2024-09-01",
        "markets": ["中国"],
        "platforms": [],
        "industries": ["物流", "跨境"],
        "summary": "强化快件实名制、清关单证与跨境物流数据出境合规要求。",
        "action": "核对清关单证完整性；评估物流数据出境合规；承运商资质年审。",
        "deadline": "持续生效",
        "severity": "一般",
        "basis": "快递暂行条例及配套规定",
        "verify_source": "国家邮政局 / 海关总署",
    },
]


def match_policy_alerts(profile: Dict[str, Any]) -> List[Dict[str, Any]]:
    """按商家画像匹配相关政策待办。

    profile 可包含：industry(跨境/物流/...), platforms([...]), markets([...]),
    business_type(跨境-xxx)。
    返回按 severity 排序的待办列表。
    """
    industry = (profile.get("industry") or "")
    platforms = set(profile.get("platforms") or [])
    markets = set(profile.get("markets") or [])
    business_type = (profile.get("business_type") or "")

    alerts = []
    for u in POLICY_UPDATES:
        # 行业匹配：跨境或物流
        ind_match = (industry in u["industries"]) or \
                    (industry == "" and "跨境" in business_type) or \
                    (industry == "跨境" and "跨境" in u["industries"]) or \
                    (industry == "物流" and "物流" in u["industries"])
        if not ind_match:
            continue
        # 平台匹配（空平台表示不限定平台，如物流法规）
        plat_match = (not u["platforms"]) or (set(u["platforms"]) & platforms) or \
                     (any(p in business_type for p in u["platforms"]))
        # 市场匹配（空市场表示通用）
        market_match = (not markets) or (set(u["markets"]) & markets)
        if plat_match and market_match:
            alerts.append({
                "id": u["id"],
                "title": u["title"],
                "date": u["date"],
                "action": u["action"],
                "deadline": u["deadline"],
                "severity": u["severity"],
                "basis": u["basis"],
                "summary": u["summary"],
                "verify_source": u["verify_source"],
                "verified": u.get("verified"),
            })

    # 重大 > 重要 > 一般
    order = {"重大": 0, "重要": 1, "一般": 2}
    alerts.sort(key=lambda a: order.get(a["severity"], 9))
    return alerts


def format_alerts(alerts: List[Dict[str, Any]]) -> str:
    """将待办渲染为可读文本。"""
    if not alerts:
        return "（当前画像暂无匹配的政策待办）"
    lines = ["【政策雷达 · 主动待办】", ""]
    for a in alerts:
        lines.append(f"- [{a['severity']}] {a['title']}（生效/截止：{a['deadline']}）")
        lines.append(f"  动作：{a['action']}")
        verified = a.get("verified")
        flag = f"（{verified} 已核实）" if verified else "（未独立核实，须二次确认）"
        lines.append(f"  依据：{a['basis']} ｜ 核实：{a['verify_source']} {flag}")
        lines.append("")
    lines.append("注：以上为政策追踪提醒，重大合规动作请以官方最新规则为准。")
    lines.append(freshness_notice())
    return "\n".join(lines)
