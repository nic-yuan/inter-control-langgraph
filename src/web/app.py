"""
Flask Web服务 - 钉钉合规检查助手

整合所有模块：
1. 钉钉Webhook接收
2. 自然语言理解
3. 三级审批流程
4. LangGraph工作流
"""

import os
import sys
import json
import asyncio
from datetime import datetime
from threading import Thread
from flask import Flask, request, jsonify

# 添加项目路径
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv
load_dotenv()

# 导入自定义模块
from src.dingtalk.bot import get_bot, parse_dingtalk_message, create_check_report_markdown
from src.nlu.nlu_engine import get_nlu_engine
from src.workflow.approval import get_approval_workflow
from src.graph.workflow import run_compliance_check
from src.utils.export import export_all_formats

# 创建Flask应用
app = Flask(__name__)
app.secret_key = os.getenv('SECRET_KEY', 'dev-secret-key')


class ComplianceAssistant:
    """合规检查助手"""
    
    def __init__(self):
        self.nlu = get_nlu_engine()
        self.workflow = get_approval_workflow()
        self.pending_checks = {}  # 存储正在进行的检查
    
    def process_message(self, message_data: dict, sender_id: str, sender_name: str) -> str:
        """
        处理用户消息
        
        Args:
            message_data: 解析后的消息数据
            sender_id: 发送者ID
            sender_name: 发送者名称
        
        Returns:
            响应消息
        """
        user_message = message_data.get('content', '')
        
        # NLU解析
        nlu_result = self.nlu.parse(user_message)
        intent = nlu_result['intent']
        
        print(f"[INFO] 用户消息: {user_message}")
        print(f"[INFO] 识别意图: {intent}")
        print(f"[INFO] NL U结果: {nlu_result}")
        
        # 根据意图处理
        if intent == "start_check":
            return self._handle_start_check(nlu_result, sender_id, sender_name)
        elif intent == "query_status":
            return self._handle_query_status(nlu_result, sender_id)
        elif intent == "query_report":
            return self._handle_query_report(nlu_result, sender_id)
        elif intent == "submit_approval":
            return self._handle_submit_approval(sender_id)
        elif intent == "approve":
            return self._handle_approve(sender_id)
        elif intent == "reject":
            return self._handle_reject(user_message, sender_id)
        elif intent == "help":
            return self._handle_help()
        else:
            return self._handle_unknown()
    
    def _handle_start_check(self, nlu_result: dict, sender_id: str, sender_name: str) -> str:
        """处理启动检查"""
        business_mode = nlu_result.get('business_mode')
        business_type = nlu_result.get('business_type')
        
        if not business_mode or not business_type:
            missing = nlu_result.get('missing_info', [])
            return f"⚠️ 信息不完整，请补充以下信息：\n" + "\n".join([f"- {info}" for info in missing])
        
        # 创建报告
        report_info = self.workflow.create_report(
            business_mode=business_mode,
            business_type=business_type,
            created_by=sender_id
        )
        report_id = report_info['report_id']
        
        # 保存检查任务
        self.pending_checks[report_id] = {
            'sender_id': sender_id,
            'sender_name': sender_name,
            'business_mode': business_mode,
            'business_type': business_type,
            'status': 'running'
        }
        
        # 在后台运行检查
        thread = Thread(target=self._run_check_async, args=(report_id, business_mode, business_type))
        thread.daemon = True
        thread.start()
        
        return f"""✅ 收到！正在启动合规检查...

📋 **检查信息**
- 业务模式：{business_mode}
- 业务类型：{business_type}
- 检查ID：`{report_id}`
- 执行人：{sender_name}

⏳ 正在执行检查，预计3-5分钟...
检查完成后会自动通知您。"""
    
    def _run_check_async(self, report_id: str, business_mode: str, business_type: str):
        """异步执行检查"""
        try:
            print(f"[INFO] 开始执行检查: {report_id}")
            
            # 运行LangGraph工作流
            result = run_compliance_check(
                business_type=f"{business_mode}-{business_type}",
                check_id=report_id
            )
            
            # 更新报告内容
            self.workflow.update_report_content(report_id, {
                'business_mode': business_mode,
                'business_type': business_type,
                'risk_assessment': result.get('risk_assessment'),
                'rectification_measures': result.get('rectification_measures', []),
                'interview_checklist': result.get('interview_checklist', []),
                'interview_records': result.get('interview_records', {}),
                'collected_documents': result.get('collected_documents', {}),
                'final_report': result.get('final_report')
            })
            
            # 导出数据
            export_all_formats(result, "data")
            
            # 更新状态
            self.pending_checks[report_id]['status'] = 'completed'
            
            print(f"[INFO] 检查完成: {report_id}")
            
        except Exception as e:
            print(f"[ERROR] 检查执行失败: {e}")
            self.pending_checks[report_id]['status'] = 'failed'
    
    def _handle_query_status(self, nlu_result: dict, sender_id: str) -> str:
        """处理查询状态"""
        # 获取用户创建的所有报告
        reports = self.workflow.get_user_reports(sender_id, role="A")
        
        if not reports:
            return "📋 您还没有发起过合规检查。\n\n回复\"帮我检查 + 业务模式 + 业务类型\"开始检查。"
        
        # 格式化报告列表
        msg = "📋 **您的检查报告列表**\n\n"
        for report in reports:
            status_emoji = {
                "草稿": "📝",
                "待B审核": "⏳",
                "B驳回": "❌",
                "待C审核": "⏳",
                "C驳回": "❌",
                "已生效": "✅"
            }
            emoji = status_emoji.get(report['status'], "❓")
            
            msg += f"{emoji} **报告ID**: `{report['report_id']}`\n"
            msg += f"   业务：{report['business_mode']} - {report['business_type']}\n"
            msg += f"   状态：{report['status']}\n\n"
        
        return msg
    
    def _handle_query_report(self, nlu_result: dict, sender_id: str) -> str:
        """处理查询报告"""
        check_id = nlu_result.get('check_id')
        
        if check_id:
            report = self.workflow.get_report(check_id)
        else:
            # 获取用户最新的报告
            reports = self.workflow.get_user_reports(sender_id, role="A")
            report = reports[-1] if reports else None
        
        if not report:
            return "⚠️ 未找到指定的报告"
        
        risk_assessment = report.get('risk_assessment', {})
        if risk_assessment:
            title, markdown = create_check_report_markdown(
                check_id=report['report_id'],
                business_mode=report['business_mode'],
                business_type=report['business_type'],
                risk_level=risk_assessment.get('risk_level', '未知'),
                risk_probability=risk_assessment.get('probability', 0),
                risk_exposure=risk_assessment.get('exposure', '未知'),
                risk_points=risk_assessment.get('details', []),
                rectification_measures=report.get('rectification_measures', []),
                status=report['status']
            )
            return markdown
        
        return f"📋 **报告ID**: `{report['report_id']}`\n状态：{report['status']}\n\n报告内容正在生成中，请稍后再试..."
    
    def _handle_submit_approval(self, sender_id: str) -> str:
        """处理提交审批"""
        # 获取用户最新的草稿报告
        reports = self.workflow.get_user_reports(sender_id, role="A")
        draft_reports = [r for r in reports if r['status'] == '草稿']
        
        if not draft_reports:
            return "⚠️ 您没有待提交的草稿报告"
        
        report = draft_reports[-1]
        result = self.workflow.submit_for_approval(report['report_id'], sender_id)
        
        if result['success']:
            return f"""✅ 报告已提交审批！

📤 **提交信息**
- 报告ID：`{report['report_id']}`
- 当前状态：{result['status']}
- 下一步：等待B审核

📩 B会收到通知，请耐心等待。"""
        else:
            return f"⚠️ 提交失败：{result.get('error')}"
    
    def _handle_approve(self, sender_id: str) -> str:
        """处理审核通过"""
        # 检查是否有待B或待C审核的报告
        pending_b = self.workflow.get_pending_reports('B')
        pending_c = self.workflow.get_pending_reports('C')
        
        if pending_b:
            report = pending_b[0]
            result = self.workflow.b_review(report['report_id'], sender_id, 'approve')
            if result['success']:
                return f"""✅ B审核已通过！

📋 **审核结果**
- 报告ID：`{report['report_id']}`
- 业务：{report['business_mode']} - {report['business_type']}
- 当前状态：{result['status']}
- 下一步：等待C最终审批

📩 C会收到通知。"""
        
        elif pending_c:
            report = pending_c[0]
            result = self.workflow.c_final_approval(report['report_id'], sender_id, 'approve')
            if result['success']:
                return f"""🎉 **报告已通过最终审批！**

✅ **最终审批结果**
- 报告ID：`{report['report_id']}`
- 业务：{report['business_mode']} - {report['business_type']}
- 状态：**已生效**

感谢您的审批！"""
        
        return "⚠️ 您没有待审核的报告"
    
    def _handle_reject(self, user_message: str, sender_id: str) -> str:
        """处理驳回"""
        # 提取驳回原因
        reason = user_message.replace("驳回", "").strip()
        if not reason:
            reason = "未说明原因"
        
        # 检查是否有待B或待C审核的报告
        pending_b = self.workflow.get_pending_reports('B')
        pending_c = self.workflow.get_pending_reports('C')
        
        if pending_b:
            report = pending_b[0]
            result = self.workflow.b_review(report['report_id'], sender_id, 'reject', reason)
            if result['success']:
                return f"""❌ B已驳回报告

📋 **驳回信息**
- 报告ID：`{report['report_id']}`
- 驳回原因：{reason}
- 当前状态：{result['status']}
- 下一步：报告退回A修改"""
        
        elif pending_c:
            report = pending_c[0]
            result = self.workflow.c_final_approval(report['report_id'], sender_id, 'reject', reason)
            if result['success']:
                return f"""❌ C已驳回报告

📋 **驳回信息**
- 报告ID：`{report['report_id']}`
- 驳回原因：{reason}
- 当前状态：{result['status']}
- 下一步：报告退回A修改"""
        
        return "⚠️ 您没有待审核的报告"
    
    def _handle_help(self) -> str:
        """处理帮助请求"""
        return self.nlu.format_help_message()
    
    def _handle_unknown(self) -> str:
        """处理未知意图"""
        return """⚠️ 我无法理解您的消息。

回复"帮我"查看支持的操作。

或者尝试：
- "帮我检查菜鸟采购管理"
- "提交审批"
- "审核报告"
"""


# 全局助手实例
assistant = None


def get_assistant() -> ComplianceAssistant:
    """获取助手实例"""
    global assistant
    if assistant is None:
        assistant = ComplianceAssistant()
    return assistant


@app.route('/webhook', methods=['POST'])
def handle_webhook():
    """处理钉钉Webhook请求"""
    try:
        data = request.json
        print(f"[INFO] 收到钉钉消息: {data}")
        
        # 解析消息
        message_data = parse_dingtalk_message(data)
        if not message_data:
            return jsonify({"errcode": 0, "errmsg": "success"})
        
        # 过滤非@机器人的消息
        if not message_data.get('is_mention') and message_data.get('content'):
            # 如果消息内容是空的或者是其他类型的消息，跳过
            if not message_data['content']:
                return jsonify({"errcode": 0, "errmsg": "success"})
        
        # 获取发送者信息
        sender_id = message_data.get('user_id', 'unknown')
        sender_name = message_data.get('user_name', '用户')
        
        # 处理消息
        assistant = get_assistant()
        response = assistant.process_message(message_data, sender_id, sender_name)
        
        # 发送响应到钉钉
        try:
            bot = get_bot()
            result = bot.send_markdown(
                title="合规检查助手",
                text=response
            )
            print(f"[INFO] 消息发送结果: {result}")
        except Exception as e:
            print(f"[ERROR] 发送钉钉消息失败: {e}")
            # 即使发送失败，也返回成功，避免钉钉重试
            return jsonify({"errcode": 0, "errmsg": "success"})
        
        return jsonify({"errcode": 0, "errmsg": "success"})
        
    except Exception as e:
        print(f"[ERROR] 处理Webhook请求失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"errcode": -1, "errmsg": str(e)}), 500


@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        "status": "healthy",
        "timestamp": datetime.now().isoformat()
    })


@app.route('/test', methods=['GET'])
def test_page():
    """测试页面"""
    return """
    <html>
    <head><title>合规检查助手</title></head>
    <body>
        <h1>✅ 合规检查助手服务运行正常</h1>
        <p>时间: """ + datetime.now().isoformat() + """</p>
        <p>Webhook地址: /webhook</p>
    </body>
    </html>
    """


if __name__ == '__main__':
    print("=" * 60)
    print("阿里巴巴内部控制 - 合规检查助手")
    print("=" * 60)
    print("服务地址: http://0.0.0.0:5000")
    print("Webhook地址: http://your-server:5000/webhook")
    print("测试页面: http://your-server:5000/test")
    print("=" * 60)
    
    # 启动服务
    app.run(host='0.0.0.0', port=5000, debug=True)
