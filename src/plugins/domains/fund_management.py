"""
资金活动与费用报销域 —— 《企业内部控制应用指引第6号——资金活动》

资金是舞弊与资产侵占的首要目标。本域覆盖"收付款审批—银行对账—印鉴票据—库存现金—
费用报销—备用金—账户开立"七个高频检查点。

注：core_controls 中的"不相容职务分离"是通用要求，本域是资金专项的落地检查点。
"""

from ..spec import Plugin, Rule

_P_PAY = (
    "建立付款分级审批制度：按金额设定审批层级，付款申请须附合同/发票/"
    "验收单（三单匹配），网银制单与复核授权由不同人持有",
    "财务部", 15,
    "确保付款真实、经授权且与合同一致",
)
_P_RECON = (
    "银行对账由出纳之外的岗位执行：每月取得对账单并编制余额调节表，"
    "调节项须列明原因并经财务负责人复核签字，长期未达账项逐笔追踪",
    "财务部", 15,
    "确保账面资金与银行实际一致，及时发现未达与异常收支",
)
_P_SEAL = (
    "印鉴与票据分管：财务章、法人章、U盾由不同人保管，"
    "空白支票与发票领用登记作废追踪，禁止一人携带全部支付工具",
    "财务部 / 行政", 10,
    "防止单人完成支付全流程，控制资金侵占风险",
)
_P_CASH = (
    "库存现金与备用金实行限额管理并定期盘点：盘点由非出纳人员执行并编制盘点表，"
    "长短款当日查明原因并报批处理",
    "财务部", 10,
    "确保库存现金账实相符",
)
_P_EXPENSE = (
    "建立费用报销标准与审核制度：报销须附合规票据并经部门负责人与财务双审，"
    "超标准支出须专项审批，禁止拆分票据规避审批层级",
    "财务部 / 各部门", 20,
    "确保费用真实、合规且授权充分",
)
_P_ACCOUNT = (
    "银行账户的开立、变更、撤销须经财务负责人与总经理审批并备案；"
    "禁止以个人卡收付公司款项，定期清理久悬账户",
    "财务部", 20,
    "确保账户受控，防止账外资金与体外循环",
)
_P_FUND_PLAN = (
    "建立资金计划与融资管理制度：按周/月编制资金收支计划，"
    "融资与理财事项须经审批并评估期限错配与利率风险",
    "财务部", 25,
    "确保资金链安全，防止流动性断裂",
)

PLUGIN = Plugin(
    id="fund_management",
    name="资金活动与费用报销（应用指引第6号）",
    version="1.0.0",
    description="付款审批与三单匹配、银行对账、印鉴票据分管、库存现金盘点、"
                "费用报销、账户管理、资金计划。",
    scope_keywords=("资金", "出纳", "报销", "付款", "账户", "现金", "集团", "所有"),
    rules=(
        Rule(
            key="payment_approval_three_match", area="资金管理",
            question="付款是否按金额分级审批，并核对合同/发票/验收三单？",
            description="付款缺乏分级审批与三单匹配，存在重复付款、虚假付款与资金侵占风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=300, basis_hint="应用指引第6号——资金活动",
            remediation=_P_PAY, frequency="每笔付款", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="bank_reconciliation_independent", area="资金管理",
            question="银行余额调节表是否由出纳之外的岗位编制并复核？",
            description="银行对账由出纳自行完成且无独立复核，无法发现资金挪用与未达账项",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True,
                     "control_designed_not_run": True},
            loss_hint=250, basis_hint="应用指引第6号——资金活动",
            remediation=_P_RECON, frequency="月度", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="seal_token_segregation", area="资金管理",
            question="财务章、法人章、网银U盾是否由不同人分别保管？",
            description="支付印鉴与网银工具由一人掌握，单人即可完成付款全流程，资金侵占风险极高",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True,
                     "major_violation": True},
            loss_hint=400, basis_hint="应用指引第6号——资金活动",
            remediation=_P_SEAL, frequency="日常", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="cash_count_independent", area="资金管理",
            question="库存现金是否由非出纳人员定期盘点并编制盘点表？",
            description="库存现金无独立盘点，长短款无法及时发现，存在挪用风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=80, basis_hint="应用指引第6号——资金活动",
            remediation=_P_CASH, frequency="月度", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="expense_reimbursement_control", area="费用管理",
            question="费用报销是否有标准、需双审且禁止拆分票据规避审批？",
            description="费用报销无标准与分级审核，存在虚假报销、超标准支出与拆分规避审批风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=120, basis_hint="应用指引第6号——资金活动",
            remediation=_P_EXPENSE, frequency="日常", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="bank_account_oversight", area="资金管理",
            question="银行账户开立/撤销是否经审批备案，是否存在个人卡收付公款？",
            description="银行账户管理失控或存在个人卡收付公司款项，形成账外资金与税务、反腐合规风险",
            coso_element="控制环境",
            signals={"absence_of_control": True, "major_violation": True},
            loss_hint=350, basis_hint="应用指引第6号——资金活动",
            remediation=_P_ACCOUNT, frequency="每次变动", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
        Rule(
            key="fund_plan_and_financing", area="资金管理",
            question="是否编制资金收支计划，融资与理财事项是否经审批？",
            description="无资金计划且融资理财未经审批，存在流动性断裂与期限/利率错配风险",
            coso_element="控制活动",
            signals={"absence_of_control": True, "is_key_control": True},
            loss_hint=200, basis_hint="应用指引第6号——资金活动",
            remediation=_P_FUND_PLAN, frequency="月度", responsible="财务部",
            standard_ref="应用指引第6号——资金活动",
        ),
    ),
)
