"""
资产管理域 —— 《企业内部控制应用指引第8号——资产管理》

覆盖存货与固定资产两条线。核心风险：账实不符（无盘点）、
保管与记账不分离（监守自盗）、减值未计提（财报失真）、
处置无审批（资产流失）。
"""

from ..spec import Plugin, Rule

# ── 存货 ──
_P_COUNT = (
    "建立定期盘点制度：月度抽盘、季度全盘、年末全面盘点；盘点由非保管人员参与，"
    "盘点结果与账面差异须查明原因并经审批后处理",
    "仓储部 / 财务部", 20,
    "确保存货账实相符，差异及时查明并处理",
)
_P_CUSTODY = (
    "存货保管、实物收发与账务记录分离；出入库单据连续编号并定期与账务核对；"
    "仓库门禁与监控覆盖",
    "仓储部 / 财务部", 30,
    "防止存货被挪用或监守自盗",
)
_P_IMPAIR = (
    "建立存货跌价与呆滞认定机制：按库龄与可变现净值定期测算跌价准备，"
    "呆滞品清单经财务与业务共同确认后计提",
    "财务部 / 仓储部", 30,
    "确保存货按可变现净值计量，避免资产与利润虚增",
)
_P_DOC = (
    "出入库单据连续编号、作废须留存；每月编制存货收发存汇总并与财务账面核对，"
    "差异出具调节表",
    "仓储部 / 财务部", 20,
    "确保存货流转可追溯、账账相符",
)
# ── 固定资产 ──
_P_LEDGER = (
    "建立固定资产卡片与台账：一物一卡，记录原值、使用部门、存放地点、责任人、折旧信息；"
    "新增/转移/处置同步更新",
    "财务部 / 行政部", 30,
    "确保固定资产可识别、可追溯",
)
_P_FA_COUNT = (
    "每年至少一次固定资产全面盘点，盘盈盘亏查明原因并经审批后处理，形成盘点报告",
    "财务部 / 行政部", 45,
    "确保固定资产账实相符",
)
_P_DISPOSAL = (
    "固定资产处置（报废/出售/调拨）须经技术鉴定与分级审批，残值回收须入账，"
    "处置单据与收款凭证一并归档",
    "财务部 / 行政部", 30,
    "防止资产处置流失与残体外循环",
)
_P_DEPREC = (
    "折旧政策（方法、年限、残值率）经财务负责人审批并一贯执行；变更须审批并披露影响",
    "财务部", 30,
    "确保折旧计提口径一致、变更可追溯",
)

PLUGIN = Plugin(
    id="assets",
    name="资产管理-存货与固定资产（应用指引第8号）",
    version="1.0.0",
    description="存货盘点/保管分离/跌价认定/单据控制，固定资产台账/盘点/处置/折旧。",
    scope_keywords=("制造", "生产", "仓储", "物流", "贸易", "零售", "电商", "工厂"),
    rules=(
        Rule(
            key="inventory_periodic_count", area="存货管理",
            question="是否定期（月度抽盘/年末全盘）对存货进行盘点并由非保管人参与？",
            description="未建立定期盘点机制，存货账实差异不能及时发现，存在资产流失风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第8号——资产管理",
            remediation=_P_COUNT, frequency="月度抽盘/年度全盘", responsible="仓储部/财务部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="inventory_custody_separation", area="存货管理",
            question="存货保管、收发与账务记录是否由不同人员承担？",
            description="存货保管与账务记录未分离，缺乏相互牵制，存在监守自盗风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第8号——资产管理",
            remediation=_P_CUSTODY, frequency="日常", responsible="仓储部/财务部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="inventory_impairment_review", area="存货管理",
            question="是否定期按库龄与可变现净值认定呆滞存货并计提跌价准备？",
            description="未定期认定呆滞与跌价，存货可能未按可变现净值计量，影响财务报表真实性",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=180, basis_hint="应用指引第8号——资产管理",
            remediation=_P_IMPAIR, frequency="季度/年度", responsible="财务部/仓储部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="inventory_doc_control", area="存货管理",
            question="出入库单据是否连续编号并定期与财务账面核对？",
            description="出入库单据未连续编号与定期核对，存货流转不可追溯",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=80, basis_hint="应用指引第8号——资产管理",
            remediation=_P_DOC, frequency="月度核对", responsible="仓储部/财务部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="fixed_asset_ledger", area="固定资产",
            question="是否建立固定资产卡片/台账（一物一卡，含使用部门与责任人）？",
            description="未建立固定资产台账，资产不可识别与追溯，存在账外资产风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第8号——资产管理",
            remediation=_P_LEDGER, frequency="持续维护", responsible="财务部/行政部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="fixed_asset_count", area="固定资产",
            question="是否至少每年一次对固定资产进行全面盘点并形成盘点报告？",
            description="未定期盘点固定资产，账实不符与闲置资产不能及时发现",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=100, basis_hint="应用指引第8号——资产管理",
            remediation=_P_FA_COUNT, frequency="年度", responsible="财务部/行政部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="asset_disposal_approval", area="固定资产",
            question="固定资产报废/出售/调拨是否经技术鉴定与分级审批？",
            description="资产处置未经审批与鉴定，存在资产流失与残值体外循环风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=150, basis_hint="应用指引第8号——资产管理",
            remediation=_P_DISPOSAL, frequency="每次处置", responsible="财务部/行政部",
            standard_ref="应用指引第8号——资产管理",
        ),
        Rule(
            key="asset_depreciation_policy", area="固定资产",
            question="折旧政策（方法/年限/残值率）是否经审批并一贯执行？",
            description="折旧政策未经审批或执行不一致，折旧计提口径不可比、变更不可追溯",
            coso_element="控制活动",
            signals={"absence_of_control": True},
            loss_hint=60, basis_hint="应用指引第8号——资产管理",
            remediation=_P_DEPREC, frequency="年度复核", responsible="财务部",
            standard_ref="应用指引第8号——资产管理",
        ),
    ),
)
