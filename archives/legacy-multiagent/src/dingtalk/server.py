#!/usr/bin/env python3
"""
钉钉合规检查服务 - 统一服务器

整合以下功能：
1. 钉钉 Webhook 消息接收和处理
2. H5 访谈表单展示
3. 访谈数据提交和草稿保存
4. 报告查看
5. 钉钉消息发送

启动方式：
    python src/dingtalk/server.py

或使用统一的启动器：
    python 启动器.py
"""

import os
import sys
import json
import uuid
from datetime import datetime
from threading import Thread
from flask import Flask, render_template, request, jsonify, send_file
from dotenv import load_dotenv

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
load_dotenv()

from src.dingtalk.enterprise import DingTalkEnterpriseClient
from src.dingtalk.stream_handler import start_stream_listener
from src.feishu.event_handler import handle_feishu_event
from src.database import init_db, get_session
from src.database.crud import CRUDOperations
from src.database.models import CheckReport

app = Flask(__name__)

AVAILABLE_BUSINESS_TYPES = [
    '采购管理', '供应商管理', '销售管理', '市场营销',
    '仓储管理', '物流管理', '客服管理', '费用管理',
    '资金管理', '税务合规', '资产管理', '招聘入职',
    '薪酬福利', '离职管理', '行政采购', '信息安全'
]

AVAILABLE_BUSINESS_MODES = ['物流', '社区驿站', '即时零售平台']


def send_dingtalk_message(user_id: str, content: str) -> bool:
    """发送钉钉文本消息"""
    try:
        client = DingTalkEnterpriseClient()
        result = client.send_text_message(user_ids=[user_id], text=content)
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

> 💡 填写完成后，系统将自动进行风险评估并生成报告。"""

        client = DingTalkEnterpriseClient()
        result = client.send_action_card(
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

**检查ID**: `{check_id[:8]}...`

**整体风险等级**: {risk_level}

点击下方按钮查看完整报告。"""

        client = DingTalkEnterpriseClient()
        result = client.send_action_card(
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


def send_risk_summary_card(user_id: str, check_id: str, risk_level: str,
                            risk_points_count: int, measures_count: int) -> bool:
    """发送风险摘要卡片"""
    try:
        risk_icon = "🔴" if risk_level == "高" else "🟡" if risk_level == "中" else "🟢"

        text = f"""## {risk_icon} 风险评估摘要

**检查ID**: `{check_id[:8]}...`

**风险等级**: {risk_level}

**风险点数量**: {risk_points_count}个

**整改措施数量**: {measures_count}项

系统正在生成完整报告，请稍候..."""

        client = DingTalkEnterpriseClient()
        result = client.send_text_message(user_ids=[user_id], text=text)
        return result.get('errcode') == 0
    except Exception as e:
        print(f"[ERROR] 发送风险摘要失败: {e}")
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

        server_host = os.getenv('SERVER_HOST', 'localhost:5000')
        report_url = f"http://{server_host}/report/{check_id}"
        risk_assessment = result.get('risk_assessment', {})
        risk_level = risk_assessment.get('risk_level', '未知')
        risk_details = risk_assessment.get('details', [])
        rectification_measures = result.get('rectification_measures', [])

        send_report_card(
            user_id, check_id, business_mode, business_type,
            risk_level, report_url
        )

        send_risk_summary_card(
            user_id, check_id, risk_level,
            len(risk_details), len(rectification_measures)
        )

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
            db_report = CheckReport(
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
                db_report.interview_checklist = interview_checklist
                db_report.document_checklist = document_checklist
                db_report.status = 'waiting_for_interview'
                session.commit()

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


def parse_user_command(text: str) -> dict:
    """解析用户命令"""
    text = text.strip()

    result = {
        'action': 'unknown',
        'business_mode': None,
        'business_type': None
    }

    if any(kw in text for kw in ['检查', '合规', '审计', '核查', '启动']):
        result['action'] = 'start_check'

        for mode in AVAILABLE_BUSINESS_MODES:
            if mode in text:
                result['business_mode'] = mode
                break

        for biz_type in AVAILABLE_BUSINESS_TYPES:
            if biz_type in text:
                result['business_type'] = biz_type
                break

    elif any(kw in text for kw in ['状态', '查询', '列表', '报告']):
        result['action'] = 'query_status'

    elif any(kw in text for kw in ['帮助', 'help', '说明', '命令']):
        result['action'] = 'help'

    return result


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
    return """📖 **合规检查助手使用说明**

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


@app.route('/webhook', methods=['GET', 'POST'])
def handle_webhook():
    """处理钉钉 Webhook 回调（GET用于URL验证，POST用于消息处理）"""
    if request.method == 'GET':
        echostr = request.args.get('echostr', '')
        print(f"[INFO] 钉钉URL验证: echostr={echostr}")
        return echostr

    try:
        data = request.json
        print(f"[INFO] 收到钉钉消息: {json.dumps(data, ensure_ascii=False)}")

        content = data.get('text', {}).get('content', '')

        if not content:
            return jsonify({"errcode": 0, "errmsg": "success"})

        user_id = data.get('senderStaffId', data.get('sender', {}).get('staffId', ''))
        if not user_id:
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


@app.route('/interview/<check_id>', methods=['GET'])
def show_interview_form(check_id):
    """显示访谈表单"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)

        if not db_report:
            return "检查记录不存在", 404

        interview_checklist = db_report.interview_checklist or []
        document_checklist = db_report.document_checklist or []

        return render_template(
            'interview_form.html',
            check_id=check_id,
            business_mode=db_report.business_mode,
            business_type=db_report.business_type,
            interview_checklist=interview_checklist,
            document_checklist=document_checklist
        )


@app.route('/report/<check_id>', methods=['GET'])
def view_report(check_id):
    """查看报告"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)

        if not db_report:
            return "报告不存在", 404

        if db_report.final_report:
            return f"<html><head><meta charset='utf-8'><title>合规检查报告</title></head><body><pre>{db_report.final_report}</pre></body></html>"

        return "<html><head><title>报告生成中</title></head><body><h1>报告生成中...</h1></body></html>"


@app.route('/report/<check_id>/download', methods=['GET'])
def download_report(check_id):
    """下载报告文件"""
    try:
        import io
        from src.exporters.markdown import export_to_markdown

        with get_session() as session:
            db_report = CRUDOperations.get_report(session, check_id)

            if not db_report:
                return "报告不存在", 404

            data = db_report.to_dict()
            data['interview_records'] = db_report.interview_records or []
            data['document_summaries'] = db_report.document_summaries or []
            data['rectification_measures'] = db_report.rectification_measures or []

            md_content = export_to_markdown(data)

            return send_file(
                io.BytesIO(md_content.encode('utf-8')),
                mimetype='text/markdown',
                as_attachment=True,
                download_name=f'report_{check_id[:8]}.md'
            )

    except Exception as e:
        print(f"[ERROR] 下载报告失败: {e}")
        return f"下载失败: {str(e)}", 500


@app.route('/api/check/<check_id>', methods=['GET'])
def get_check_info(check_id):
    """获取检查信息"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)

        if not db_report:
            return jsonify({'success': False, 'message': '记录不存在'}), 404

        return jsonify({
            'success': True,
            'check_id': db_report.id,
            'business_mode': db_report.business_mode,
            'business_type': db_report.business_type,
            'status': db_report.status,
            'checklist': {
                'interview_checklist': db_report.interview_checklist or [],
                'document_checklist': db_report.document_checklist or []
            },
            'interview_records': db_report.interview_records or [],
            'document_summaries': db_report.document_summaries or [],
            'risk_level': db_report.risk_level,
            'risk_probability': db_report.risk_probability,
            'risk_exposure': db_report.risk_exposure,
            'risk_details': db_report.risk_details or [],
            'rectification_measures': db_report.rectification_measures or [],
            'rectification_status': db_report.rectification_status
        })


@app.route('/api/check/<check_id>/submit', methods=['POST'])
def submit_interview(check_id):
    """提交访谈数据"""
    data = request.json

    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)

        if not db_report:
            return jsonify({'success': False, 'message': '记录不存在'}), 404

        interview_answers = data.get('interview_answers', [])
        document_answers = data.get('document_answers', [])

        interview_checklist = db_report.interview_checklist or []
        document_checklist = db_report.document_checklist or []

        interview_records = []
        for i, answer in enumerate(interview_answers):
            if i < len(interview_checklist):
                if isinstance(interview_checklist[i], dict):
                    question = interview_checklist[i].get('question', interview_checklist[i].get('question', ''))
                else:
                    question = str(interview_checklist[i])
                interview_records.append({
                    'question': question,
                    'answer': answer,
                    'respondent': '用户'
                })

        document_summaries = []
        for i, summary in enumerate(document_answers):
            if i < len(document_checklist):
                if isinstance(document_checklist[i], dict):
                    doc_name = document_checklist[i].get('document_name', document_checklist[i].get('document', ''))
                else:
                    doc_name = str(document_checklist[i])
                document_summaries.append({
                    'document': doc_name,
                    'summary': summary
                })

        db_report.interview_records = interview_records
        db_report.document_summaries = document_summaries
        db_report.status = 'checking'

        session.commit()

        return jsonify({'success': True, 'message': '提交成功'})


@app.route('/api/check/<check_id>/status', methods=['GET'])
def get_check_status(check_id):
    """获取检查状态"""
    with get_session() as session:
        db_report = CRUDOperations.get_report(session, check_id)

        if not db_report:
            return jsonify({'success': False, 'message': '记录不存在'}), 404

        return jsonify({
            'success': True,
            'status': db_report.status,
            'risk_level': db_report.risk_level,
            'rectification_status': db_report.rectification_status
        })


@app.route('/feishu/webhook', methods=['POST'])
def feishu_webhook():
    """处理飞书事件回调"""
    try:
        data = request.json
        if not data:
            return jsonify({"code": -1, "msg": "empty body"}), 400

        challenge = data.get('challenge')
        if challenge:
            return jsonify({"challenge": challenge})

        result = handle_feishu_event(data)
        return jsonify(result)

    except Exception as e:
        print(f"[ERROR] 飞书回调处理失败: {e}")
        import traceback
        traceback.print_exc()
        return jsonify({"code": -1, "msg": str(e)}), 500


@app.route('/health', methods=['GET'])
def health_check():
    """健康检查"""
    return jsonify({
        "status": "healthy",
        "service": "dingtalk-compliance-server",
        "timestamp": datetime.now().isoformat()
    })


@app.route('/', methods=['GET'])
def index():
    """首页"""
    return f"""
    <html>
    <head><meta charset='utf-8'><title>钉钉合规检查服务</title></head>
    <body>
        <h1>✅ 合规检查服务</h1>
        <p>服务状态: 运行中</p>
        <p>时间: {datetime.now().isoformat()}</p>
        <hr>
        <h2>消息渠道</h2>
        <ul>
            <li>💬 钉钉 - 已集成</li>
            <li>💬 飞书 - 已集成</li>
        </ul>
        <hr>
        <h2>可用端点</h2>
        <ul>
            <li><code>/webhook</code> - 钉钉消息回调</li>
            <li><code>/feishu/webhook</code> - 飞书事件回调</li>
            <li><code>/interview/&lt;check_id&gt;</code> - 访谈表单</li>
            <li><code>/report/&lt;check_id&gt;</code> - 查看报告</li>
            <li><code>/report/&lt;check_id&gt;/download</code> - 下载报告</li>
            <li><code>/api/check/&lt;check_id&gt;</code> - API接口</li>
            <li><code>/health</code> - 健康检查</li>
        </ul>
    </body>
    </html>
    """


if __name__ == '__main__':
    print("=" * 60)
    print("合规检查服务 (钉钉 + 飞书)")
    print("=" * 60)
    print(f"钉钉Webhook: http://your-server:5000/webhook")
    print(f"飞书Webhook: http://your-server:5000/feishu/webhook")
    print(f"访谈表单:   http://your-server:5000/interview/<check_id>")
    print("=" * 60)

    init_db()
    print("✅ 数据库初始化完成")

    start_stream_listener()

    server_host = os.getenv('SERVER_HOST', '0.0.0.0:5000')
    host, port = server_host.split(':') if ':' in server_host else ('0.0.0.0', 5000)

    app.run(host=host, port=int(port), debug=False)
