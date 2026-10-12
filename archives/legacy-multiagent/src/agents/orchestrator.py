"""
协调Agent - Orchestrator

功能：
1. 初始化整个检查流程
2. 根据业务类型和模式预分析关键风险领域
3. 选择检查策略（标准/快速/全面）
4. 记录检查元数据
"""

from datetime import datetime
from src.config import HIGH_RISK_MODES, MEDIUM_RISK_MODES
from src.knowledge import is_crossborder
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _detect_business_type_categories(business_type: str) -> list:
    """根据业务类型推断关键风险领域"""
    category_map = {
        "采购管理": ["供应商管理", "合同管理", "价格管理", "验收管理"],
        "供应商管理": ["准入管理", "绩效评估", "合同管理", "退出管理"],
        "销售管理": ["客户管理", "价格管理", "合同管理", "应收账款"],
        "市场营销": ["预算管理", "费用控制", "渠道管理", "合规审查"],
        "仓储管理": ["出入库管理", "库存管理", "安全管理", "盘点管理"],
        "物流管理": ["运输管理", "外包管理", "成本控制", "时效管理"],
        "客服管理": ["服务标准", "投诉处理", "质量监控", "数据管理"],
        "费用管理": ["预算控制", "报销审批", "费用标准", "审计监督"],
        "资金管理": ["资金安全", "审批权限", "银行对账", "流动性管理"],
        "税务合规": ["纳税申报", "发票管理", "税务筹划", "风险预警"],
        "资产管理": ["资产登记", "资产盘点", "处置管理", "折旧管理"],
        "招聘入职": ["招聘流程", "背景调查", "合同签订", "信息管理"],
        "薪酬福利": ["薪酬核算", "社保缴纳", "福利管理", "数据安全"],
        "离职管理": ["离职审批", "工作交接", "竞业限制", "数据清理"],
        "行政采购": ["采购流程", "供应商管理", "预算控制", "验收管理"],
        "信息安全": ["权限管理", "数据保护", "安全审计", "应急响应"],
        "跨境-Temu半托管合规": ["产品合规", "履约时效", "知识产权", "价盘管控", "售后召回"],
        "跨境-TikTok Shop合规": ["内容合规", "产品安全", "知识产权", "VAT", "标签语种"],
        "跨境选品合规": ["禁限售", "认证前置", "知识产权", "类目准入", "运输受限"],
        "跨境平台新规应对": ["政策雷达", "影响判断", "待办拆解", "到期提醒"],
        "跨境产品认证(CE/FCC)": ["CE指令", "FCC", "技术文件", "UKCA"],
        "跨境税务(VAT/关税)": ["VAT注册", "关税申报", "HS编码", "平台代扣"],
    }
    return category_map.get(business_type, ["通用管理"])


def _select_strategy(business_mode: str, risk_context: list) -> str:
    if business_mode in HIGH_RISK_MODES:
        return "comprehensive"
    elif business_mode in MEDIUM_RISK_MODES:
        return "standard"
    else:
        return "standard"


def orchestrator_node(state: dict) -> dict:
    print("\n" + "=" * 50)
    print("协调Agent - 初始化检查流程")
    print("=" * 50)

    business_type = state.get("business_type", "未知")
    business_mode = state.get("business_mode", "default")
    check_id = state.get("check_id", "UNKNOWN")

    key_areas = _detect_business_type_categories(business_type)
    if is_crossborder(business_type):
        # 跨境商家：封店/扣货/罚款风险高，统一走全面检查策略
        strategy = "comprehensive"
    else:
        strategy = _select_strategy(business_mode, key_areas)

    logger.info("检查ID: %s, 业务模式: %s, 业务类型: %s", check_id, business_mode, business_type)
    logger.info("关键风险领域: %s, 检查策略: %s", ", ".join(key_areas), strategy)

    return {
        **state,
        "business_mode": business_mode,
        "check_strategy": strategy,
        "key_areas": key_areas,
    }
