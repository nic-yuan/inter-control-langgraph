"""
钉钉企业自建应用SDK封装

功能：
1. 获取access_token
2. 发送消息（文本、Markdown、卡片）
3. 处理回调事件
"""

import json
import time
import requests
from typing import Dict, Any, Optional, List
from dotenv import load_dotenv

load_dotenv()

try:
    from dingtalk.api.rest import DingTalkClient
    DINGTALK_SDK_AVAILABLE = True
except ImportError:
    DINGTALK_SDK_AVAILABLE = False
    print("[WARNING] dingtalk-sdk未安装，将使用requests替代")


class DingTalkEnterpriseClient:
    """钉钉企业自建应用客户端"""
    
    def __init__(self):
        """
        初始化钉钉企业客户端
        
        配置从环境变量读取：
        - DINGTALK_APP_ID
        - DINGTALK_CLIENT_ID
        - DINGTALK_CLIENT_SECRET
        - DINGTALK_AGENT_ID
        """
        import os
        
        self.app_id = os.getenv("DINGTALK_APP_ID")
        self.client_id = os.getenv("DINGTALK_CLIENT_ID")
        self.client_secret = os.getenv("DINGTALK_CLIENT_SECRET")
        self.agent_id = os.getenv("DINGTALK_AGENT_ID")
        
        if not all([self.client_id, self.client_secret, self.agent_id]):
            raise ValueError("钉钉企业应用配置不完整，请检查环境变量")
        
        self.access_token = None
        self.token_expires_at = 0
        
        print(f"[INFO] 钉钉企业应用初始化完成")
        print(f"[INFO] AgentId: {self.agent_id}")
    
    def get_access_token(self) -> str:
        """
        获取access_token
        
        Returns:
            access_token字符串
        
        Raises:
            Exception: 获取失败时抛出异常
        """
        # 如果token还未过期，直接返回
        if self.access_token and time.time() < self.token_expires_at:
            return self.access_token
        
        url = "https://api.dingtalk.com/v1.0/oauth2/accessToken"
        headers = {"Content-Type": "application/json"}
        data = {
            "appKey": self.client_id,
            "appSecret": self.client_secret
        }
        
        try:
            response = requests.post(url, headers=headers, json=data, timeout=10)
            result = response.json()
            
            print(f"[DEBUG] API响应: {result}")
            
            # 检查是否包含accessToken
            if "accessToken" in result:
                self.access_token = result["accessToken"]
                # token有效期2小时，提前5分钟刷新
                self.token_expires_at = time.time() + (result.get("expireIn", 7200) - 300)
                print(f"[INFO] 获取access_token成功")
                return self.access_token
            else:
                error_msg = result.get("errmsg", str(result))
                raise Exception(f"获取access_token失败: {error_msg}")
                
        except Exception as e:
            print(f"[ERROR] 获取access_token失败: {e}")
            raise
    
    def send_message(self, user_ids: List[str] = None, dept_ids: List[int] = None,
                    msg_type: str = "text", content: Any = None,
                    msg_content: Dict = None) -> Dict[str, Any]:
        """
        发送消息
        
        Args:
            user_ids: 用户ID列表（企业内成员ID）
            dept_ids: 部门ID列表
            msg_type: 消息类型（text/markdown/actionCard）
            content: 消息内容字符串
            msg_content: 消息内容字典（用于Markdown等）
        
        Returns:
            API响应结果
        """
        access_token = self.get_access_token()
        url = f"https://oapi.dingtalk.com/topapi/message/corpconversation/asyncsend_v2?access_token={access_token}"
        
        headers = {"Content-Type": "application/json"}
        
        # 构建消息内容（注意：钉钉API需要嵌套在msg字段中）
        if msg_type == "text":
            msg_body = {
                "msgtype": "text",
                "text": {
                    "content": content
                }
            }
        elif msg_type == "markdown":
            msg_body = {
                "msgtype": "markdown",
                "markdown": {
                    "title": msg_content.get("title", "消息"),
                    "text": content
                }
            }
        else:
            msg_body = {
                "msgtype": msg_type,
                "text": {
                    "content": content
                }
            }
        
        # 构建完整的消息结构
        data = {
            "agent_id": self.agent_id,
            "msg": msg_body  # 注意：消息内容要嵌套在msg字段中
        }
        
        # 设置接收者
        if user_ids:
            data["userid_list"] = ",".join(user_ids)
        if dept_ids:
            data["dept_id_list"] = ",".join(map(str, dept_ids))
        
        # 如果两者都没有，则发送给所有人
        if not user_ids and not dept_ids:
            data["to_all_user"] = True
        
        print(f"[DEBUG] 发送消息数据: {json.dumps(data, ensure_ascii=False)}")
        
        try:
            response = requests.post(url, headers=headers, json=data, timeout=10)
            result = response.json()
            
            if result.get("errcode") == 0:
                print(f"[INFO] 消息发送成功")
                return result
            else:
                print(f"[ERROR] 消息发送失败: {result}")
                return result
                
        except Exception as e:
            print(f"[ERROR] 发送消息失败: {e}")
            return {"errcode": -1, "errmsg": str(e)}
    
    def send_text_message(self, user_ids: List[str] = None, text: str = None) -> Dict[str, Any]:
        """发送文本消息"""
        if text is None:
            text = ""
        return self.send_message(
            user_ids=user_ids,
            msg_type="text",
            content=text,
            msg_content={"content": text}
        )
    
    def send_markdown_message(self, user_ids: List[str] = None, title: str = None, 
                            markdown_text: str = None) -> Dict[str, Any]:
        """发送Markdown消息"""
        return self.send_message(
            user_ids=user_ids,
            msg_type="markdown",
            content=markdown_text,
            msg_content={"title": title or "消息", "text": markdown_text}
        )
    
    def get_user_info(self, user_id: str) -> Optional[Dict[str, Any]]:
        """
        获取用户信息
        
        Args:
            user_id: 用户ID
        
        Returns:
            用户信息字典
        """
        access_token = self.get_access_token()
        url = f"https://oapi.dingtalk.com/topapi/v2/user/get?access_token={access_token}"
        
        headers = {"Content-Type": "application/json"}
        data = {
            "userid": user_id,
            "language": "zh_CN"
        }
        
        try:
            response = requests.post(url, headers=headers, json=data, timeout=10)
            result = response.json()
            
            if result.get("errcode") == 0:
                return result.get("result", {})
            else:
                print(f"[ERROR] 获取用户信息失败: {result}")
                return None
                
        except Exception as e:
            print(f"[ERROR] 获取用户信息失败: {e}")
            return None
    
    def send_action_card(self, user_ids: List[str] = None, title: str = None, 
                       text: str = None, single_title: str = None, 
                       single_url: str = None) -> Dict[str, Any]:
        """
        发送 ActionCard 卡片消息（可跳转的卡片）
        
        Args:
            user_ids: 用户ID列表
            title: 卡片标题
            text: 卡片内容
            single_title: 按钮文字
            single_url: 按钮跳转链接
        
        Returns:
            API响应结果
        """
        access_token = self.get_access_token()
        url = f"https://oapi.dingtalk.com/topapi/message/corpconversation/asyncsend_v2?access_token={access_token}"
        
        headers = {"Content-Type": "application/json"}
        
        # 构建 ActionCard 消息
        msg_body = {
            "msgtype": "action_card",
            "action_card": {
                "title": title or "合规检查助手",
                "text": text,
                "single_title": single_title or "点击查看",
                "single_url": single_url
            }
        }
        
        data = {
            "agent_id": self.agent_id,
            "msg": msg_body
        }
        
        if user_ids:
            data["userid_list"] = ",".join(user_ids)
        
        print(f"[DEBUG] 发送卡片消息: {title}")
        
        try:
            response = requests.post(url, headers=headers, json=data, timeout=10)
            result = response.json()
            
            if result.get("errcode") == 0:
                print(f"[INFO] 卡片消息发送成功")
                return result
            else:
                print(f"[ERROR] 卡片消息发送失败: {result}")
                return result
                
        except Exception as e:
            print(f"[ERROR] 发送卡片消息失败: {e}")
            return {"errcode": -1, "errmsg": str(e)}
    
    def send_interview_card(self, user_id: str, form_url: str, 
                          business_mode: str, business_type: str) -> bool:
        """
        发送访谈表单卡片
        
        Args:
            user_id: 目标用户ID
            form_url: 表单链接
            business_mode: 业务模式
            business_type: 业务类型
        
        Returns:
            是否发送成功
        """
        text = f"""## 📋 合规检查访谈

**业务模式**: {business_mode}  
**业务类型**: {business_type}  

访谈清单已生成，请点击下方按钮填写访谈内容。"""
        
        result = self.send_action_card(
            user_ids=[user_id] if user_id else None,
            title="📋 访谈表单已就绪",
            text=text,
            single_title="📝 开始访谈",
            single_url=form_url
        )
        
        return result.get("errcode") == 0
    
    def send_report_card(self, user_id: str, report, report_url: str) -> bool:
        """
        发送合规检查报告卡片
        
        Args:
            user_id: 目标用户ID
            report: 报告对象
            report_url: 报告链接
        
        Returns:
            是否发送成功
        """
        risk_level = report.risk_assessment.overall_risk_level
        risk_icon = "🔴" if risk_level == "高" else "🟡" if risk_level == "中" else "🟢"
        
        text = f"""## {risk_icon} 合规检查报告

**业务模式**: {report.business_info.business_mode.value}  
**业务类型**: {report.business_info.business_type.value}  

**整体风险等级**: {risk_level}  
**风险得分**: {report.risk_assessment.overall_risk_score}

点击下方按钮查看完整报告。"""
        
        result = self.send_action_card(
            user_ids=[user_id] if user_id else None,
            title="✅ 合规检查完成",
            text=text,
            single_title="📄 查看报告",
            single_url=report_url
        )
        
        return result.get("errcode") == 0
    
    def send_single_text_message(self, user_id: str, content: str) -> bool:
        """
        发送文本消息给单个用户
        
        Args:
            user_id: 用户ID
            content: 消息内容
        
        Returns:
            是否发送成功
        """
        result = self.send_text_message(user_ids=[user_id] if user_id else None, text=content)
        return result.get("errcode") == 0
    
    def create_robot_client(self):
        """创建使用SDK的机器人客户端（可选）"""
        if DINGTALK_SDK_AVAILABLE:
            return DingTalkClient("api", "entry")
        return None


def parse_callback_message(data: dict) -> Optional[Dict[str, Any]]:
    """
    解析钉钉回调消息
    
    Args:
        data: 钉钉推送的消息数据
    
    Returns:
        解析后的消息字典
    """
    if not data:
        return None
    
    # 消息类型
    msg_type = data.get('msgtype', '')
    
    # 发送者信息
    sender = data.get('sender', {})
    user_id = sender.get('userId', '')
    user_name = sender.get('nick', '')
    
    result = {
        'msg_type': msg_type,
        'user_id': user_id,
        'user_name': user_name,
        'is_mention': False,
        'raw_data': data
    }
    
    # 解析不同类型的消息
    if msg_type == 'text':
        result['content'] = data.get('text', {}).get('content', '').strip()
    elif msg_type == 'markdown':
        result['title'] = data.get('markdown', {}).get('title', '')
        result['content'] = data.get('markdown', {}).get('text', '').strip()
    elif msg_type == 'image':
        result['content'] = '[图片]'
    elif msg_type == 'voice':
        result['content'] = '[语音]'
    elif msg_type == 'actionCard':
        result['content'] = data.get('actionCard', {}).get('text', '')
    else:
        result['content'] = ''
    
    return result


# 全局客户端实例
_enterprise_client = None


def get_enterprise_client() -> DingTalkEnterpriseClient:
    """获取钉钉企业客户端实例"""
    global _enterprise_client
    if _enterprise_client is None:
        _enterprise_client = DingTalkEnterpriseClient()
    return _enterprise_client
