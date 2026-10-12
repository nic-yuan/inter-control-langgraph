import os
import json
import sys
import logging
from datetime import datetime

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))))

from src.feishu.bot import FeishuClient
from src.database import get_session
from src.database.crud import CRUDOperations

logger = logging.getLogger(__name__)


def handle_feishu_event(data: dict) -> dict:
    """处理飞书事件回调"""
    try:
        event_type = data.get('header', {}).get('event_type', '')
        logger.info(f"收到飞书事件: {event_type}")

        if event_type == 'im.message.receive_v1':
            return handle_message_receive(data)
        else:
            return {"code": 0, "msg": "ignored"}

    except Exception as e:
        logger.error(f"处理飞书事件失败: {e}")
        import traceback
        traceback.print_exc()
        return {"code": -1, "msg": str(e)}


def handle_message_receive(data: dict) -> dict:
    """处理飞书消息接收事件"""
    event = data.get('event', {})
    message = event.get('message', {})
    sender = message.get('sender', {})

    message_type = message.get('message_type', '')
    chat_type = message.get('chat_type', '')
    open_id = sender.get('sender_id', {}).get('open_id', '')

    if message_type != 'text':
        logger.info(f"忽略非文本消息: {message_type}")
        return {"code": 0, "msg": "ignored"}

    try:
        content = json.loads(message.get('content', '{}'))
    except (json.JSONDecodeError, TypeError):
        content = {}

    text = content.get('text', '').strip()
    if not text:
        return {"code": 0, "msg": "empty"}

    logger.info(f"飞书消息: open_id={open_id}, text={text}")

    client = FeishuClient()

    command = _parse_command(text)

    if command['action'] == 'start_check':
        _handle_start_check(client, open_id, command, text)
    elif command['action'] == 'query_status':
        _handle_query_status(client, open_id)
    elif command['action'] == 'help':
        _handle_help(client, open_id)
    else:
        client.send_text(open_id,
            "⚠️ 无法理解您的消息。\n\n试试：\n"
            '• "帮我检查采购管理"\n'
            '• "查询状态"\n'
            '• "帮助"')

    return {"code": 0, "msg": "success"}


def _parse_command(text: str) -> dict:
    result = {'action': 'unknown'}
    if any(kw in text for kw in ['检查', '合规', '审计', '核查', '启动']):
        result['action'] = 'start_check'
    elif any(kw in text for kw in ['状态', '查询', '列表', '报告']):
        result['action'] = 'query_status'
    elif any(kw in text for kw in ['帮助', 'help', '说明', '命令']):
        result['action'] = 'help'
    return result


def _handle_start_check(client: FeishuClient, open_id: str, command: dict, text: str):
    from src.agents.checklist_agent import checklist_node
    from src.state import ComplianceCheckState
    import uuid

    business_mode = '物流'
    business_type = '采购管理'

    for mode in ['物流', '社区驿站', '即时零售平台']:
        if mode in text:
            business_mode = mode
            break

    types = [
        '采购管理', '供应商管理', '销售管理', '市场营销',
        '仓储管理', '物流管理', '客服管理', '费用管理',
        '资金管理', '税务合规', '资产管理', '招聘入职',
        '薪酬福利', '离职管理', '行政采购', '信息安全'
    ]
    for bt in types:
        if bt in text:
            business_type = bt
            break

    check_id = str(uuid.uuid4())

    from src.database.models import CheckReport
    with get_session() as session:
        db_report = CheckReport(
            id=check_id,
            business_mode=business_mode,
            business_type=business_type,
            created_at=datetime.utcnow(),
            created_by=open_id,
            status='checklist_generating'
        )
        session.add(db_report)
        session.commit()

    client.send_text(open_id,
        f"✅ 收到！正在启动合规检查...\n\n"
        f"📋 检查信息\n"
        f"• 业务模式：{business_mode}\n"
        f"• 业务类型：{business_type}\n\n"
        f"⏳ 正在生成访谈清单，请稍候...")

    try:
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

        server_host = os.getenv('SERVER_HOST', '120.55.48.162:5000')
        form_url = f"http://{server_host}/interview/{check_id}"

        client.send_text(open_id,
            f"📋 访谈清单已生成！\n\n"
            f"请在浏览器打开以下链接填写：\n{form_url}\n\n"
            f"填写完成后系统会自动进行风险评估。")

        def run_check():
            try:
                from src.graph.workflow import run_compliance_check
                result = run_compliance_check(
                    business_type=business_type,
                    check_id=check_id,
                    use_conditional=True,
                    collector_name='feishu',
                    save_to_db=True,
                    business_mode=business_mode
                )
                with get_session() as session:
                    db_report = CRUDOperations.get_report(session, check_id)
                    if db_report:
                        db_report.status = 'completed'

                risk_level = result.get('risk_assessment', {}).get('risk_level', '未知')
                details = result.get('risk_assessment', {}).get('details', [])
                measures = result.get('rectification_measures', [])

                report_url = f"http://{server_host}/report/{check_id}"
                client.send_text(open_id,
                    f"✅ 合规检查完成！\n\n"
                    f"风险等级：{risk_level}\n"
                    f"风险点：{len(details)}个\n"
                    f"整改措施：{len(measures)}项\n\n"
                    f"报告链接：{report_url}")

            except Exception as e:
                logger.error(f"后台检查失败: {e}")
                import traceback
                traceback.print_exc()

        import threading
        thread = threading.Thread(target=run_check, daemon=True)
        thread.start()

    except Exception as e:
        logger.error(f"启动检查失败: {e}")
        client.send_text(open_id, f"❌ 启动检查失败: {str(e)}")


def _handle_query_status(client: FeishuClient, open_id: str):
    try:
        with get_session() as session:
            reports = CRUDOperations.list_check_reports(session, user_id=open_id, limit=5)

        if not reports:
            client.send_text(open_id,
                "📋 您还没有发起过合规检查。\n\n"
                '回复"帮我检查采购管理"开始。')
            return

        msg = "📋 您的检查报告列表\n\n"
        for report in reports:
            status_map = {
                "completed": "✅",
                "waiting_for_interview": "📝",
                "checklist_generating": "⏳",
                "checking": "⏳",
                "failed": "❌"
            }
            icon = status_map.get(report.status, "📋")
            msg += f"{icon} {report.business_mode}/{report.business_type}\n"
            msg += f"   风险:{report.risk_level or '待评估'} | 状态:{report.status}\n\n"

        client.send_text(open_id, msg)

    except Exception as e:
        logger.error(f"查询失败: {e}")
        client.send_text(open_id, f"❌ 查询失败: {str(e)}")


def _handle_help(client: FeishuClient, open_id: str):
    client.send_text(open_id,
        "📖 合规检查助手使用说明\n\n"
        "发起检查：回复\"帮我检查 + 业务类型\"\n"
        "示例：\"帮我检查采购管理\"\n\n"
        "查询报告：\"查询状态\"\n"
        "获取帮助：\"帮助\"")
