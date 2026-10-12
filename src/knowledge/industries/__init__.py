"""
L2 行业知识层统一路由

将各行业的"内容调制"能力聚合并对外暴露 get_industry_layer(business_type)。
- 跨境（crossborder）：电商平台合规、VAT/CE/FCC、平台新规
- 物流（logistics）：运输/仓储/关务/末端/逆向
- 制造业（manufacturing）：生产/质量/设备/成本/安全
- 零售业（retail）：门店/收银/库存/促销/会员数据
- 金融业（finance）：信贷/反洗钱/资本充足/投资者保护/IT风险

行业层只调制"清单/风险/整改内容"，不定义 Agent 人设。
"""

from ..crossborder import (
    is_crossborder,
    CROSSBORDER_TYPES,
    get_crossborder_knowledge,
    get_crossborder_risk_clauses,
    get_crossborder_regulations,
)
from .logistics import (
    is_logistics,
    LOGISTICS_TYPES,
    get_logistics_knowledge,
    get_logistics_risk_clauses,
    get_logistics_regulations,
)
from .manufacturing import (
    is_manufacturing,
    MANUFACTURING_TYPES,
    get_manufacturing_knowledge,
    get_manufacturing_risk_clauses,
    get_manufacturing_regulations,
)
from .retail import (
    is_retail,
    RETAIL_TYPES,
    get_retail_knowledge,
    get_retail_risk_clauses,
    get_retail_regulations,
)
from .finance import (
    is_finance,
    FINANCE_TYPES,
    get_finance_knowledge,
    get_finance_risk_clauses,
    get_finance_regulations,
)

__all__ = [
    "is_crossborder",
    "CROSSBORDER_TYPES",
    "is_logistics",
    "LOGISTICS_TYPES",
    "is_manufacturing",
    "MANUFACTURING_TYPES",
    "is_retail",
    "RETAIL_TYPES",
    "is_finance",
    "FINANCE_TYPES",
    "get_industry_layer",
]


def get_industry_layer(business_type: str):
    """返回 (行业名, 知识, 风险条款, 法规)。非行业匹配返回 (None, "", "", "")。

    注意：通用业务类型(如"通用")会被制造业匹配，因为通用制造企业是常见场景。
    如需纯通用（无行业层），传 business_type="" 或其他不匹配的值。
    """
    if is_crossborder(business_type):
        return (
            "跨境",
            get_crossborder_knowledge(business_type),
            get_crossborder_risk_clauses(business_type),
            get_crossborder_regulations(business_type),
        )
    if is_logistics(business_type):
        return (
            "物流",
            get_logistics_knowledge(business_type),
            get_logistics_risk_clauses(business_type),
            get_logistics_regulations(business_type),
        )
    if is_finance(business_type):
        return (
            "金融",
            get_finance_knowledge(business_type),
            get_finance_risk_clauses(business_type),
            get_finance_regulations(business_type),
        )
    if is_retail(business_type):
        return (
            "零售",
            get_retail_knowledge(business_type),
            get_retail_risk_clauses(business_type),
            get_retail_regulations(business_type),
        )
    if is_manufacturing(business_type):
        return (
            "制造业",
            get_manufacturing_knowledge(business_type),
            get_manufacturing_risk_clauses(business_type),
            get_manufacturing_regulations(business_type),
        )
    return (None, "", "", "")
