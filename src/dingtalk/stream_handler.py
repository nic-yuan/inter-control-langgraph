import os
import json
import sys
import threading
import logging

from dingtalk_stream import AckMessage
import dingtalk_stream

from src.dingtalk.server import (
    parse_user_command, send_dingtalk_message,
    start_compliance_check, query_user_reports, get_help_text
)


class ComplianceStreamHandler(dingtalk_stream.ChatbotHandler):
    def __init__(self, logger=None):
        super().__init__()
        self.logger = logger or logging.getLogger(__name__)

    async def process(self, callback: dingtalk_stream.CallbackMessage):
        incoming_message = dingtalk_stream.ChatbotMessage.from_dict(callback.data)
        content = incoming_message.text.content.strip()
        user_id = incoming_message.sender_staff_id or incoming_message.sender_id or ''

        self.logger.info(f"Stream收到消息: user={user_id}, content={content}")

        command = parse_user_command(content)

        if command['action'] == 'start_check':
            business_mode = command['business_mode'] or '物流'
            business_type = command['business_type'] or '采购管理'

            response_text = (
                f"✅ 收到！正在启动合规检查...\n\n"
                f"📋 **检查信息**\n"
                f"• 业务模式：{business_mode}\n"
                f"• 业务类型：{business_type}\n\n"
                f"⏳ 正在生成访谈清单...\n\n"
                f"检查启动后会发送访谈表单链接给您，请注意查收。"
            )
            self.reply_text(response_text, incoming_message)

            try:
                check_id = start_compliance_check(user_id, business_mode, business_type)
                self.logger.info(f"检查已启动: {check_id}")
            except Exception as e:
                error_msg = f"❌ 启动检查失败: {str(e)}"
                self.logger.error(error_msg)
                self.reply_text(error_msg, incoming_message)

        elif command['action'] == 'query_status':
            response_text = query_user_reports(user_id)
            self.reply_text(response_text, incoming_message)

        elif command['action'] == 'help':
            response_text = get_help_text()
            self.reply_text(response_text, incoming_message)

        else:
            response_text = (
                "⚠️ 无法理解您的消息。\n\n"
                "试试：\n"
                '• "帮我检查物流采购管理"\n'
                '• "查询状态"\n'
                '• "帮助"'
            )
            self.reply_text(response_text, incoming_message)

        return AckMessage.STATUS_OK, 'OK'


def run_stream_forever():
    client_id = os.getenv('DINGTALK_CLIENT_ID', '')
    client_secret = os.getenv('DINGTALK_CLIENT_SECRET', '')

    if not client_id or not client_secret:
        print("[ERROR] Stream 模式缺少凭证: DINGTALK_CLIENT_ID / DINGTALK_CLIENT_SECRET 未配置")
        return

    logger = logging.getLogger('dingtalk_stream')
    logger.setLevel(logging.INFO)
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)-8s %(message)s'))
    logger.addHandler(handler)

    credential = dingtalk_stream.Credential(client_id, client_secret)
    client = dingtalk_stream.DingTalkStreamClient(credential)
    client.register_callback_handler(
        dingtalk_stream.chatbot.ChatbotMessage.TOPIC,
        ComplianceStreamHandler(logger)
    )

    print("[INFO] 钉钉 Stream 模式监听已启动")
    client.start_forever()


def start_stream_listener():
    """启动 Stream 监听（非阻塞，在新线程中运行）"""
    thread = threading.Thread(target=run_stream_forever, daemon=True, name='dingtalk-stream')
    thread.start()
    return thread
