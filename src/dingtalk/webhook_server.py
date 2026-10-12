"""
钉钉企业自建应用 Webhook 服务

功能：
1. 接收钉钉回调消息
2. 解析用户命令
3. 触发合规检查流程（生成清单→发送访谈卡片→后台处理）
4. 发送响应消息
"""

import os
import sys
import json
import time
import uuid
import hmac
import hashlib
from datetime import datetime
from threading import Thread
from flask import Flask, request, jsonify
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

load_dotenv()

from src.dingtalk.enterprise import DingTalkEnterpriseClient
from src.database import init_db, get_session
from src.database.crud import CRUDOperations
from src.database.models import CheckReport as DBReport

app = Flask(__name__)

dingtalk_client = DingTalkEnterpriseClient()

AVAILABLE_BUSINESS_TYPES = [
    '采购管理', '供应商管理', '销售管理', '市场营销',
    '仓储管理', '物流管理', '客服管理', '费用管理',
    '资金管理', '税务合规', '资产管理', '招聘入职',
    '薪酬福利', '离职管理', '行政采购', '信息安全'
]

AVAILABLE_BUSINESS_MODES = ['物流', '社区驿站', '即时零售平台']


def verify_dingtalk_signature(token: str, timestamp: str, sign: str) -> bool:
    """验证钉钉签名"""
    import urllib.parse
    secret = os.getenv('DINGTALK_WEBHOOK_SECRET', '')
    if not secret:
        return True

    string_to_sign = f'{timestamp}\n{secret}'
    hmac_code = hmac.new(
        secret.encode('utf-8'),
        string_to_sign.encode('utf-8'),
        digestmod=hashlib.sha256
    ).digest()
    calculated_sign = urllib.parse.quote_plus(hashlib.b64encode(hmac_code).decode('utf-8'))

    return calculated_sign == sign


def parse_user_command(text: str) -> dict:
    """解析用户命令"""
    text = text.strip()

    result = {
        'action': 'unknown',
        'business_mode': None,
        'business_type': None
    }

    text_lower = text.lower()

    if any(kw in text for kw in ['检查', '合规', '审计', '核查']):
        result['action'] = 'start_check'

        for mode in AVAILABLE_BUSINESS_MODES:
            if mode in text:
                result['business_mode'] = mode
                break

        for biz_type in AVAILABLE_BUSINESS_TYPES:
            if biz_type in text:
                result['business_type'] = biz_type
                break

    elif any(kw in text_lower for kw in ['状态', '查询', '列表', '报告']):
        result['action'] = 'query_status'

    elif any(kw in text_lower for kw in ['帮助', 'help', '说明', '命令']):
        result['action'] = 'help'

    elif any(kw in text for kw in ['清单', '问卷', '问题']):
        result['action'] = 'query_checklist'

    return result


def send_dingtalk_message(user_id: str, content: str, msg_type: str = "text") -> bool:
    """发送钉钉消息"""
    try:
        if msg_type == "text":
            result = dingtalk_client.send_text_message(user_ids=[user_id], text=content)
        else:
            result = dingtalk_client.send_message(user_ids=[user_id], msg_type=msg_type, content=content)

        return result.get('errcode') == 0
    except Exception as e:
        print(f"[ERROR] 发送消息失败: {e}")
        return False


def send_interview_card(user_id: str, check_id: str, business_mode: str,
                        business_type: str, form_url: str) -> bool:
    """发送访谈卡片"""
    try:
        text = f"""## 📋 合规检查访谈

**业务模式**: {business_mode}
**业务类型**: {business_type}

访谈清单已生成，请点击下方按钮填写访谈内容。

> 填写完成后，系统将自动进行风险评估并生成报告。"""

        result = dingtalk_client.send_action_card(
            user_ids=[user_id],
            title="📋 访谈表单已就绪",
            text=text,
            single_title="📝 开始访谈",
            single_url=form_url
        )

        return result.get('errcode') == 0
    except Exception as e:
        print(f"[ERROR] 发送访谈卡片失败: {e}")
        return False


def send_report_card(user_id: str, check_id: str, business_mode: str,
                     business_type: str, risk_level: str, report_url: str) -> bool:
    """发送报告卡片"""
    try:
        risk_icon = "🔴" if risk_level == "高" else "🟡" if risk_level == "中" else "🟢"

        text = f"""## {risk_icon} 合规检查报告

**业务模式**: {business_mode}
**业务类型**: {business_type}

**检查ID**: `{check_id}`

**整体风险等级**: {risk_level}

点击下方按钮查看完整报告。"""

        result = dingtalk_client.send_action_card(
            user_ids=[user_id],
            title="✅ 合规检查完成",
            text=text,
            single_title="📄 查看报告",
            single_url=report_url
        )

        return result.get('errcode') == 0
    except Exception as e:
        print(f"[ERROR] 发送报告卡片失败: {e}")
        return False


def run_compliance_check_background(check_id: str, user_id: str):
    """后台运行合规检查"""
    try:
        print(f"[INFO] 开始后台合规检查 (ID: {check_id})")

        from src.graph.workflow import run_compliance_check

        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)
            if not db_report:
                print(f"[ERROR] 报告不存在: {check_id}")
                return

            business_mode = db_report.business_mode
            business_type = db_report.business_type

        result = run_compliance_check(
            business_type=business_type,
            check_id=check_id,
            use_conditional=True,
            collector_name='web',
            save_to_db=True,
            business_mode=business_mode
        )

        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)
            if db_report:
                db_report.status = 'completed'

        print(f"[INFO] 合规检查完成 (ID: {check_id})")

        report_url = f"http://{os.getenv('SERVER_HOST', 'localhost:5000')}/report/{check_id}"
        risk_assessment = result.get('risk_assessment', {})
        risk_level = risk_assessment.get('risk_level', '未知')

        send_report_card(user_id, check_id, business_mode, business_type, risk_level, report_url)

    except Exception as e:
        print(f"[ERROR] 后台检查失败: {e}")
        import traceback
        traceback.print_exc()

        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)
            if db_report:
                db_report.status = 'failed'


def start_compliance_check(user_id: str, business_mode: str, business_type: str) -> str:
    """启动合规检查流程"""
    check_id = str(uuid.uuid4())

    try:
        with get_session() as session:
            db_report = DBReport(
                id=check_id,
                business_mode=business_mode,
                business_type=business_type,
                created_at=datetime.utcnow(),
                created_by=user_id,
                status='checklist_generating'
            )
            session.add(db_report)
            session.commit()

        from src.agents.checklist_agent import checklist_node
        from src.state import ComplianceCheckState

        initial_state = ComplianceCheckState(
            business_type=business_type,
            check_id=check_id,
            business_mode=business_mode
        )

        checklist_result = checklist_node(initial_state)

        interview_checklist = checklist_result.get('interview_checklist', [])
        document_checklist = checklist_result.get('document_checklist', [])

        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)
            if db_report:
                db_report.interview_questions = interview_checklist
                db_report.document_list = document_checklist
                db_report.status = 'waiting_for_interview'

        server_host = os.getenv('SERVER_HOST', 'localhost:5000')
        form_url = f"http://{server_host}/interview/{check_id}"

        send_interview_card(user_id, check_id, business_mode, business_type, form_url)

        Thread(
            target=run_compliance_check_background,
            args=(check_id, user_id),
            daemon=True
        ).start()

        return check_id

    except Exception as e:
        print(f"[ERROR] 启动检查失败: {e}")
        import traceback
        traceback.print_exc()
        raise


def query_user_reports(user_id: str) -> str:
    """查询用户最近的检查报告"""
    try:
        with get_session() as session:
            reports = CRUDOperations.list_check_reports(session, user_id=user_id, limit=5)

        if not reports:
            return "📋 您还没有发起过合规检查。\n\n回复\"帮我检查 + 业务模式 + 业务类型\"开始检查。\n\n例如：帮我检查物流采购管理"

        msg = "📋 **您的检查报告列表**\n\n"
        for report in reports:
            status_emoji = "✅" if report.status == "completed" else "⏳" if report.status == "waiting_for_interview" else "📝"
            msg += f"{status_emoji} `{report.id[:8]}...`\n"
            msg += f"   {report.business_mode} | {report.business_type} | {report.risk_level or '待评估'}\n\n"

        return msg

    except Exception as e:
        print(f"[ERROR] 查询失败: {e}")
        return f"❌ 查询失败: {str(e)}"


def get_help_text() -> str:
    """获取帮助文本"""
    help_text = """📖 **合规检查助手使用说明**

**发起检查**
请回复：帮我检查 + 业务模式 + 业务类型

业务模式：
• 物流
• 社区驿站
• 即时零售平台

示例：
• "帮我检查物流采购管理"
• "合规检查供应商管理"
• "启动社区驿站仓储管理检查"

**查询报告**
• "查询状态"
• "查看我的报告"
• "报告列表"

**获取帮助**
• "帮助"
• "使用说明"
"""
    return help_text


def get_checklist_info(user_id: str) -> str:
    """获取检查清单信息"""
    try:
        with get_session() as session:
            reports = CRUDOperations.list_check_reports(session, user_id=user_id, limit=3)

        if not reports:
            return "📋 您当前没有正在进行的检查。"

        waiting_reports = [r for r in reports if r.status == 'waiting_for_interview']

        if not waiting_reports:
            return "📋 您当前没有待填写的访谈表单。"

        msg = "📋 **待填写访谈的检查**\n\n"
        for report in waiting_reports[:3]:
            server_host = os.getenv('SERVER_HOST', 'localhost:5000')
            form_url = f"http://{server_host}/interview/{report.id}"
            msg += f"**{report.business_mode} - {report.business_type}**\n"
            msg += f"[点击填写访谈]({form_url})\n\n"

        return msg

    except Exception as e:
        print(f"[ERROR] 获取清单失败: {e}")
        return f"❌ 获取失败: {str(e)}"


@app.route('/webhook', methods=['POST'])
def handle_webhook():
    """处理钉钉 Webhook 回调"""
    try:
        data = request.json
        print(f"[INFO] 收到钉钉消息: {json.dumps(data, ensure_ascii=False)}")

        msg_type = data.get('msgType', data.get('msgtype', ''))
        content = data.get('text', {}).get('content', '')
        conversation_type = data.get('conversationType', '')

        if not content:
            return jsonify({"errcode": 0, "errmsg": "success"})

        sender_info = data.get('senderStaffId', data.get('sender', {}))
        user_id = data.get('senderStaffId', data.get('sender', {}).get('staffId', ''))

        if not user_id:
            corp_id = data.get('corpId', '')
            user_id = data.get('sender', {}).get('userId', '')

        print(f"[INFO] 用户ID: {user_id}, 消息内容: {content}")

        command = parse_user_command(content)

        if command['action'] == 'start_check':
            business_mode = command['business_mode'] or '物流'
            business_type = command['business_type'] or '采购管理'

            response_text = f"""✅ 收到！正在启动合规检查...

📋 **检查信息**
• 业务模式：{business_mode}
• 业务类型：{business_type}

⏳ 正在生成访谈清单...

检查启动后会发送访谈表单链接给您，请注意查收。"""

            send_dingtalk_message(user_id, response_text)

            try:
                check_id = start_compliance_check(user_id, business_mode, business_type)
                print(f"[INFO] 检查已启动: {check_id}")
            except Exception as e:
                error_msg = f"❌ 启动检查失败: {str(e)}"
                print(f"[ERROR] {error_msg}")
                send_dingtalk_message(user_id, error_msg)

        elif command['action'] == 'query_status':
            response_text = query_user_reports(user_id)
            send_dingtalk_message(user_id, response_text)

        elif command['action'] == 'help':
            response_text = get_help_text()
            send_dingtalk_message(user_id, response_text)

        elif command['action'] == 'query_checklist':
            response_text = get_checklist_info(user_id)
            send_dingtalk_message(user_id, response_text)

        else:
            response_text = """⚠️ 无法理解您的消息。

试试：
• "帮我检查物流采购管理"
• "查询状态"
• "帮助"
"""
            send_dingtalk_message(user_id, response_text)

        return jsonify({"errcode": 0, "errmsg": "success"})

    except Exception as e:
        print(f"[ERROR] 处理请求失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"errcode": -1, "errmsg": str(e)}), 500


@app.route('/event', methods=['POST'])
def handle_event():
    """处理钉钉事件回调"""
    try:
        data = request.json
        print(f"[INFO] 收到钉钉事件: {json.dumps(data, ensure_ascii=False)}")

        event_type = data.get('EventType', '')

        if event_type == 'im.message.receive_v1':
            message = data.get('message', {})
            msg_type = message.get('msgType', '')
            content = message.get('content', '')

            sender = data.get('sender', {})
            user_id = sender.get('senderStaffId', sender.get('staffId', ''))

            if msg_type == 'text' and content:
                command = parse_user_command(content)

                if command['action'] == 'start_check':
                    business_mode = command['business_mode'] or '物流'
                    business_type = command['business_type'] or '采购管理'

                    try:
                        start_compliance_check(user_id, business_mode, business_type)
                        response_text = f"✅ 检查已启动！\n\n业务模式：{business_mode}\n业务类型：{business_type}\n\n访谈表单链接将发送给您。"
                    except Exception as e:
                        response_text = f"❌ 启动失败: {str(e)}"

                    send_dingtalk_message(user_id, response_text)

        return jsonify({"errcode": 0, "errmsg": "success"})

    except Exception as e:
        print(f"[ERROR] 处理事件失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"errcode": -1, "errmsg": str(e)}), 500


@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        "status": "healthy",
        "service": "dingtalk-webhook-server",
        "timestamp": datetime.now().isoformat()
    })


@app.route('/', methods=['GET'])
def index():
    """首页"""
    return f"""
    <html>
    <head><title>钉钉合规检查 Webhook 服务</title></head>
    <body>
        <h1>✅ 钉钉合规检查 Webhook 服务</h1>
        <p>服务状态: 运行中</p>
        <p>时间: {datetime.now().isoformat()}</p>
        <hr>
        <h2>可用端点</h2>
        <ul>
            <li><code>/webhook</code> - 钉钉消息回调</li>
            <li><code>/event</code> - 钉钉事件回调</li>
            <li><code>/health</code> - 健康检查</li>
        </ul>
    </body>
    </html>
    """


if __name__ == '__main__':
    print("=" * 60)
    print("钉钉合规检查 Webhook 服务")
    print("=" * 60)
    print(f"Webhook地址: http://your-server:5000/webhook")
    print(f"事件地址: http://your-server:5000/event")
    print("=" * 60)

    init_db()
    print("✅ 数据库初始化完成")

    app.run(host='0.0.0.0', port=5000, debug=True)
