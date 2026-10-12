"""
自然语言理解模块（NLU）

功能：
1. 意图识别 - 识别用户想做什么
2. 实体提取 - 提取业务模式、业务类型等关键信息
3. 槽位填充 - 补充缺失信息
"""

import json
from typing import Dict, Any, Optional, List
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import JsonOutputParser

from src.utils.llm import get_default_llm
from src.utils.logger import get_logger

logger = get_logger(__name__)


class IntentParser:
    """意图识别器"""
    
    # 支持的意图类型
    INTENTS = [
        "start_check",      # 启动检查
        "query_status",     # 查询进度
        "query_report",     # 查询报告
        "query_risk",       # 查询风险
        "query_rectification",  # 查询整改
        "submit_approval",  # 提交审批
        "approve",          # 审核通过
        "reject",           # 驳回
        "help",             # 帮助
        "unknown"           # 未知
    ]
    
    def __init__(self):
        self.llm = get_default_llm()
        self.prompt = self._build_prompt()
        self.chain = self.prompt | self.llm | JsonOutputParser()
    
    def _build_prompt(self) -> ChatPromptTemplate:
        """构建意图识别Prompt"""
        return ChatPromptTemplate.from_messages([
            ("system", """你是一个合规检查系统的意图识别专家。

用户会通过钉钉机器人发送消息，你需要识别用户的意图。

支持的意图类型：
1. start_check - 启动合规检查（如"帮我检查采购管理"）
2. query_status - 查询检查进度（如"检查进度怎么样了"）
3. query_report - 查询报告（如"查看采购管理的报告"）
4. query_risk - 查询风险（如"有哪些风险"）
5. query_rectification - 查询整改措施（如"整改措施是什么"）
6. submit_approval - 提交审批（如"提交审批"）
7. approve - 审核通过（如"通过"、"批准"）
8. reject - 驳回（如"驳回 + 原因"）
9. help - 帮助（如"帮我"、"你能做什么"）
10. unknown - 无法识别

请分析用户消息，返回JSON格式：
{
    "intent": "意图类型",
    "confidence": 0.95,  // 置信度 0-1
    "reason": "识别理由"
}

注意事项：
- 如果消息中同时包含多个意图，选择最主要的
- 注意区分"通过"是在审核阶段还是在其他上下文
- 置信度低于0.5时，意图设为unknown"""),
            ("user", "用户消息：{user_message}\n\n请识别意图：")
        ])
    
    def parse(self, user_message: str) -> Dict[str, Any]:
        """
        解析用户消息的意图
        
        Args:
            user_message: 用户发送的消息
        
        Returns:
            意图解析结果
        """
        try:
            result = self.chain.invoke({"user_message": user_message})
            
            # 验证意图类型
            if result.get("intent") not in self.INTENTS:
                result["intent"] = "unknown"
                result["confidence"] = 0.0
            
            return result
            
        except Exception as e:
            logger.error("意图识别失败: %s", e)
            return {
                "intent": "unknown",
                "confidence": 0.0,
                "reason": f"识别失败: {str(e)}"
            }


class EntityExtractor:
    """实体提取器"""
    
    # 业务模式
    BUSINESS_MODES = ["物流", "社区驿站", "即时零售平台"]
    
    # MECE业务类型分类
    BUSINESS_TYPES = {
        "业务运营": [
            "采购管理",
            "供应商管理",
            "销售管理",
            "市场营销",
            "仓储管理",
            "物流管理",
            "客服管理"
        ],
        "财务与资金": [
            "费用管理",
            "资金管理",
            "税务合规",
            "资产管理"
        ],
        "人力与行政": [
            "招聘入职",
            "薪酬福利",
            "离职管理",
            "行政采购"
        ],
        "安全与合规": [
            "信息安全",
            "反腐合规",
            "出口管制",
            "隐私保护"
        ],
        "IT与系统": [
            "访问权限",
            "数据质量",
            "变更管理",
            "业务连续性"
        ],
        "跨境商家": [
            "跨境-Temu半托管合规",
            "跨境-TikTok Shop合规",
            "跨境选品合规",
            "跨境平台新规应对",
            "跨境产品认证(CE/FCC)",
            "跨境税务(VAT/关税)"
        ]
    }
    
    def __init__(self):
        self.llm = get_default_llm()
        self.prompt = self._build_prompt()
        self.chain = self.prompt | self.llm | JsonOutputParser()
    
    def _build_prompt(self) -> ChatPromptTemplate:
        """构建实体提取Prompt"""
        business_modes_str = "、".join(self.BUSINESS_MODES)
        all_types = []
        for category, types in self.BUSINESS_TYPES.items():
            all_types.extend(types)
        business_types_str = "、".join(all_types)
        
        return ChatPromptTemplate.from_messages([
            ("system", f"""你是一个合规检查系统的实体提取专家。

你需要从用户消息中提取以下关键信息：

1. business_mode（业务模式）：从以下列表中选择或匹配：
   {business_modes_str}
   如果没有提到，设为null

2. business_type（业务类型）：从以下列表中选择或匹配：
   {business_types_str}
   如果没有提到，设为null

3. check_id（检查ID）：从消息中提取检查ID（如果有）

4. missing_info（缺失信息）：列出用户消息中缺失的关键信息

请返回JSON格式：
{{
    "business_mode": "业务模式或null",
    "business_type": "业务类型或null",
    "check_id": "检查ID或null",
    "missing_info": ["缺失的信息列表"]
}}

注意：
- business_mode和business_type必须从给定列表中选择，不要自己创造
- 如果用户提到的名称是列表中名称的变体（如"采购"对应"采购管理"），请映射到标准名称
- check_id格式通常是CHECK_xxx或类似的"""),
            ("user", "用户消息：{user_message}\n\n请提取实体：")
        ])
    
    def extract(self, user_message: str) -> Dict[str, Any]:
        """
        提取消息中的实体
        
        Args:
            user_message: 用户发送的消息
        
        Returns:
            实体提取结果
        """
        try:
            result = self.chain.invoke({"user_message": user_message})
            return result
        except Exception as e:
            logger.error("实体提取失败: %s", e)
            return {
                "business_mode": None,
                "business_type": None,
                "check_id": None,
                "missing_info": ["无法提取实体"]
            }


class NLUEngine:
    """自然语言理解引擎"""
    
    def __init__(self):
        self.intent_parser = IntentParser()
        self.entity_extractor = EntityExtractor()
    
    def parse(self, user_message: str) -> Dict[str, Any]:
        """
        完整的NLU解析
        
        Args:
            user_message: 用户发送的消息
        
        Returns:
            包含意图和实体的完整解析结果
        """
        # 并行执行意图识别和实体提取
        intent_result = self.intent_parser.parse(user_message)
        entity_result = self.entity_extractor.extract(user_message)
        
        # 合并结果
        result = {
            "intent": intent_result.get("intent"),
            "confidence": intent_result.get("confidence"),
            "intent_reason": intent_result.get("reason"),
            "business_mode": entity_result.get("business_mode"),
            "business_type": entity_result.get("business_type"),
            "check_id": entity_result.get("check_id"),
            "missing_info": entity_result.get("missing_info", [])
        }
        
        return result
    
    def get_all_business_modes(self) -> List[str]:
        """获取所有业务模式"""
        return self.entity_extractor.BUSINESS_MODES
    
    def get_all_business_types(self) -> Dict[str, List[str]]:
        """获取所有业务类型（按分类）"""
        return self.entity_extractor.BUSINESS_TYPES
    
    def format_help_message(self) -> str:
        """格式化帮助信息"""
        help_text = """## 合规检查助手使用说明

### 支持的指令

**1. 启动检查**
- "帮我检查物流采购管理"
- "检查一下即时零售平台的销售管理"

**2. 查询进度**
- "检查进度怎么样了"
- "现在检查到哪一步了"

**3. 查询报告**
- "查看采购管理报告"
- "查看物流供应商管理的报告"

**4. 风险咨询**
- "有哪些风险"
- "采购管理的风险点是什么"

**5. 整改建议**
- "整改措施是什么"
- "应该怎么整改"

**6. 提交审批**
- "提交审批"

**7. 审核报告**
- "通过" - 审核通过
- "驳回 + 原因" - 驳回报告

**8. 最终审批**
- "批准" - 最终审批通过

### 支持的业务模式
- 物流
- 社区驿站
- 即时零售平台

### 支持的业务类型
**业务运营**：采购管理、供应商管理、销售管理、市场营销、仓储管理、物流管理、客服管理
**财务与资金**：费用管理、资金管理、税务合规、资产管理
**人力与行政**：招聘入职、薪酬福利、离职管理、行政采购
**安全与合规**：信息安全、反腐合规、出口管制、隐私保护
**IT与系统**：访问权限、数据质量、变更管理、业务连续性
**跨境商家**：跨境-Temu半托管合规、跨境-TikTok Shop合规、跨境选品合规、跨境平台新规应对、跨境产品认证(CE/FCC)、跨境税务(VAT/关税)

---
回复"帮我检查 + 业务类型"开始合规检查（跨境商家无需业务模式，直接说业务类型即可）
"""
        return help_text


# 全局NLU引擎实例
_nlu_engine = None


def get_nlu_engine() -> NLUEngine:
    """获取NLU引擎实例"""
    global _nlu_engine
    if _nlu_engine is None:
        _nlu_engine = NLUEngine()
    return _nlu_engine
