"""
钉钉机器人模块 - 整合群机器人和企业自建应用

支持两种模式：
1. 群机器人（自定义机器人Webhook）
2. 企业自建应用（使用AgentId发送消息）
"""

import json
import time
import hmac
import hashlib
import base64
import urllib.parse
from typing import Dict, Any, Optional, List

import requests
from dotenv import load_dotenv

load_dotenv()

try:
    from dingtalkchatbot.chatbot import DingtalkChatbot, ActionCard, CardItem
    DINGTALK_CHATBOT_AVAILABLE = True
except ImportError:
    DINGTALK_CHATBOT_AVAILABLE = False

from .enterprise import DingTalkEnterpriseClient, get_enterprise_client, parse_callback_message


class DingtalkBot:
    """钉钉机器人（群机器人模式）"""
    
    def __init__(self, webhook: str = None, secret: str = None):
        """
        初始化钉钉群机器人
        
        Args:
            webhook: 机器人的webhook地址
            secret: 加签密钥（可选）
        """
        import os
        self.webhook = webhook or os.getenv("DINGTALK_WEBHOOK")
        self.secret = secret or os.getenv("DINGTALK_SECRET")
        
        if not self.webhook:
            raise ValueError("DINGTALK_WEBHOOK未配置")
        
        # 如果安装了DingtalkChatbot，使用它
        if DINGTALK_CHATBOT_AVAILABLE:
            self.bot = DingtalkChatbot(self.webhook, secret=self.secret)
        else:
            self.bot = None
        
        print(f"[INFO] 钉钉群机器人初始化完成")
    
    def send_text(self, msg: str, at_mobiles: list = None, is_at_all: bool = False) -> dict:
        """发送文本消息"""
        if self.bot:
            return self.bot.send_text(msg=msg, at_mobiles=at_mobiles, is_at_all=is_at_all)
        else:
            return self._send_text_by_requests(msg, at_mobiles, is_at_all)
    
    def send_markdown(self, title: str, text: str, at_mobiles: list = None) -> dict:
        """发送Markdown消息"""
        if self.bot:
            return self.bot.send_markdown(title=title, text=text, at_mobiles=at_mobiles)
        else:
            return self._send_markdown_by_requests(title, text, at_mobiles)
    
    def send_action_card(self, title: str, text: str, btn_orientation: str = "0", 
                        single_title: str = None, single_url: str = None,
                        btns: list = None) -> dict:
        """发送ActionCard消息"""
        if self.bot:
            if single_title and single_url:
                card = ActionCard(
                    title=title, text=text,
                    single_title=single_title, single_url=single_url,
                    btn_orientation=btn_orientation
                )
            else:
                card_items = [CardItem(title=b["title"], url=b["actionURL"]) for b in (btns or [])]
                card = ActionCard(title=title, text=text, btns=card_items, btn_orientation=btn_orientation)
            return self.bot.send_action_card(card)
        else:
            return self._send_action_card_by_requests(title, text, btn_orientation, single_title, single_url, btns)
    
    def _sign(self) -> tuple:
        """生成签名"""
        timestamp = str(round(time.time() * 1000))
        secret_enc = self.secret.encode('utf-8')
        string_to_sign = '{}\n{}'.format(timestamp, self.secret)
        hmac_code = hmac.new(secret_enc, string_to_sign.encode('utf-8'), digestmod=hashlib.sha256).digest()
        sign = urllib.parse.quote_plus(base64.b64encode(hmac_code))
        return timestamp, sign
    
    def _get_url(self) -> str:
        """获取完整的请求URL（含签名）"""
        if self.secret:
            timestamp, sign = self._sign()
            return f"{self.webhook}&timestamp={timestamp}&sign={sign}"
        return self.webhook
    
    def _send_text_by_requests(self, msg: str, at_mobiles: list = None, is_at_all: bool = False) -> dict:
        """使用requests发送文本消息"""
        url = self._get_url()
        data = {
            "msgtype": "text",
            "text": {"content": msg},
            "at": {"atMobiles": at_mobiles or [], "isAtAll": is_at_all}
        }
        try:
            response = requests.post(url, data=json.dumps(data), headers={'Content-Type': 'application/json'}, timeout=10)
            return response.json()
        except Exception as e:
            print(f"[ERROR] 发送消息失败: {e}")
            return {"errcode": -1, "errmsg": str(e)}
    
    def _send_markdown_by_requests(self, title: str, text: str, at_mobiles: list = None) -> dict:
        """使用requests发送Markdown消息"""
        url = self._get_url()
        data = {
            "msgtype": "markdown",
            "markdown": {"title": title, "text": text},
            "at": {"atMobiles": at_mobiles or []}
        }
        try:
            response = requests.post(url, data=json.dumps(data), headers={'Content-Type': 'application/json'}, timeout=10)
            return response.json()
        except Exception as e:
            print(f"[ERROR] 发送消息失败: {e}")
            return {"errcode": -1, "errmsg": str(e)}
    
    def _send_action_card_by_requests(self, title: str, text: str, btn_orientation: str = "0",
                                     single_title: str = None, single_url: str = None,
                                     btns: list = None) -> dict:
        """使用requests发送ActionCard消息"""
        url = self._get_url()
        action_card = {"title": title, "text": text, "hideAvatar": "0", "btnOrientation": btn_orientation}
        if single_title and single_url:
            action_card["singleTitle"] = single_title
            action_card["singleURL"] = single_url
        elif btns:
            action_card["btns"] = btns
        data = {"msgtype": "actionCard", "actionCard": action_card}
        try:
            response = requests.post(url, data=json.dumps(data), headers={'Content-Type': 'application/json'}, timeout=10)
            return response.json()
        except Exception as e:
            print(f"[ERROR] 发送消息失败: {e}")
            return {"errcode": -1, "errmsg": str(e)}


class DingTalkMessageSender:
    """
    钉钉消息发送器 - 统一的消息发送接口
    
    自动选择发送方式：
    - 如果配置了企业自建应用（AgentId），使用企业应用发送
    - 否则使用群机器人发送
    """
    
    def __init__(self):
        import os
        
        self.mode = None
        self.group_bot = None
        self.enterprise_client = None
        
        # 检查配置，决定使用哪种模式
        agent_id = os.getenv("DINGTALK_AGENT_ID")
        webhook = os.getenv("DINGTALK_WEBHOOK")
        
        if agent_id and agent_id != "YOUR_AGENT_ID":
            # 使用企业自建应用
            self.mode = "enterprise"
            self.enterprise_client = get_enterprise_client()
            print("[INFO] 使用企业自建应用发送消息")
        elif webhook and webhook != "https://oapi.dingtalk.com/robot/send?access_token=YOUR_TOKEN_HERE":
            # 使用群机器人
            self.mode = "group_bot"
            self.group_bot = DingtalkBot()
            print("[INFO] 使用群机器人发送消息")
        else:
            # 没有配置
            self.mode = None
            print("[WARNING] 未配置钉钉消息发送")
    
    def send_text(self, msg: str, user_ids: List[str] = None, **kwargs) -> dict:
        """发送文本消息"""
        if self.mode == "enterprise":
            return self.enterprise_client.send_text_message(user_ids=user_ids, text=msg)
        elif self.mode == "group_bot":
            return self.group_bot.send_text(msg, **kwargs)
        else:
            print("[WARNING] 钉钉消息发送未配置")
            return {"errcode": -1, "errmsg": "钉钉未配置"}
    
    def send_markdown(self, title: str, text: str, user_ids: List[str] = None, **kwargs) -> dict:
        """发送Markdown消息"""
        if self.mode == "enterprise":
            return self.enterprise_client.send_markdown_message(user_ids=user_ids, title=title, markdown_text=text)
        elif self.mode == "group_bot":
            return self.group_bot.send_markdown(title, text, **kwargs)
        else:
            print("[WARNING] 钉钉消息发送未配置")
            return {"errcode": -1, "errmsg": "钉钉未配置"}
    
    def send_action_card(self, title: str, text: str, **kwargs) -> dict:
        """发送ActionCard消息"""
        if self.mode == "enterprise":
            # 企业应用不支持ActionCard，降级为Markdown
            return self.send_markdown(title, text)
        elif self.mode == "group_bot":
            return self.group_bot.send_action_card(title, text, **kwargs)
        else:
            print("[WARNING] 钉钉消息发送未配置")
            return {"errcode": -1, "errmsg": "钉钉未配置"}
    
    def is_configured(self) -> bool:
        """检查是否已配置"""
        return self.mode is not None


def parse_dingtalk_message(data: dict) -> Optional[Dict[str, Any]]:
    """解析钉钉消息（统一接口）"""
    return parse_callback_message(data)


def create_check_report_markdown(check_id: str, business_mode: str, business_type: str,
                                risk_level: str, risk_probability: float, risk_exposure: str,
                                risk_points: list, rectification_measures: list,
                                status: str = "草稿") -> tuple:
    """创建合规检查报告的Markdown格式"""
    risk_emoji = {"高": "🔴", "中": "🟡", "低": "🟢"}
    emoji = risk_emoji.get(risk_level, "⚪")
    
    title = f"{business_mode}{business_type}合规检查报告"
    
    markdown = f"""## {emoji} {business_mode}{business_type}合规检查报告

**报告ID**: `{check_id}`
**报告状态**: {status}
**检查时间**: {time.strftime('%Y-%m-%d %H:%M:%S')}

---

### 风险评估

| 指标 | 值 |
|------|-----|
| **风险等级** | {emoji} {risk_level} |
| **风险概率** | {risk_probability:.0%} |
| **风险敞口** | {risk_exposure} |

---

### 主要风险点

"""
    
    if risk_points:
        for i, point in enumerate(risk_points[:5], 1):
            markdown += f"{i}. {point}\n"
        if len(risk_points) > 5:
            markdown += f"\n_...还有{len(risk_points) - 5}个风险点_\n"
    else:
        markdown += "_未发现明显风险点_\n"
    
    markdown += "\n---\n\n### 整改措施\n\n"
    
    if rectification_measures:
        for i, measure in enumerate(rectification_measures[:5], 1):
            markdown += f"{i}. {measure}\n"
        if len(rectification_measures) > 5:
            markdown += f"\n_...还有{len(rectification_measures) - 5}项整改措施_\n"
    else:
        markdown += "_暂无整改建议_\n"
    
    markdown += "\n---\n\n"
    markdown += f"*报告ID: `{check_id}`*"
    
    return title, markdown


# 全局消息发送器实例
_message_sender = None


def get_message_sender() -> DingTalkMessageSender:
    """获取消息发送器实例"""
    global _message_sender
    if _message_sender is None:
        _message_sender = DingTalkMessageSender()
    return _message_sender


def get_bot() -> DingtalkBot:
    """获取群机器人实例（兼容旧代码）"""
    import os
    webhook = os.getenv("DINGTALK_WEBHOOK")
    if webhook and webhook != "https://oapi.dingtalk.com/robot/send?access_token=YOUR_TOKEN_HERE":
        return DingtalkBot()
    return None


def get_enterprise_bot() -> DingTalkEnterpriseClient:
    """获取企业自建应用客户端"""
    import os
    agent_id = os.getenv("DINGTALK_AGENT_ID")
    if agent_id and agent_id != "YOUR_AGENT_ID":
        return get_enterprise_client()
    return None
