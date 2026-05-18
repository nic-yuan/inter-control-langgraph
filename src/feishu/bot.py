import os
import json
import time
import requests
from typing import Optional


class FeishuClient:
    def __init__(self, app_id: str = None, app_secret: str = None):
        self.app_id = app_id or os.getenv('FEISHU_APP_ID', '')
        self.app_secret = app_secret or os.getenv('FEISHU_APP_SECRET', '')
        self._token = None
        self._token_expire_at = 0
        self.BASE = 'https://open.feishu.cn/open-apis'

    def _get_token(self) -> str:
        if time.time() < self._token_expire_at:
            return self._token
        resp = requests.post(
            f'{self.BASE}/auth/v3/tenant_access_token/internal',
            json={'app_id': self.app_id, 'app_secret': self.app_secret},
            timeout=10
        )
        data = resp.json()
        self._token = data.get('tenant_access_token', '')
        self._token_expire_at = time.time() + (data.get('expire', 7200) - 60)
        return self._token

    def _headers(self) -> dict:
        return {
            'Authorization': f'Bearer {self._get_token()}',
            'Content-Type': 'application/json; charset=utf-8'
        }

    def send_text(self, user_id: str, text: str) -> dict:
        content = json.dumps({"text": text}, ensure_ascii=False)
        resp = requests.post(
            f'{self.BASE}/im/v1/messages?receive_id_type=open_id',
            headers=self._headers(),
            json={
                'receive_id': user_id,
                'msg_type': 'text',
                'content': content
            },
            timeout=10
        )
        return resp.json()

    def send_post(self, user_id: str, title: str, content_lines: list) -> dict:
        post_content = {
            "zh_cn": {
                "title": title,
                "content": content_lines
            }
        }
        resp = requests.post(
            f'{self.BASE}/im/v1/messages?receive_id_type=open_id',
            headers=self._headers(),
            json={
                'receive_id': user_id,
                'msg_type': 'post',
                'content': json.dumps(post_content, ensure_ascii=False)
            },
            timeout=10
        )
        return resp.json()

    def send_interactive_card(self, user_id: str, title: str, content: str,
                               button_text: str = None, button_url: str = None) -> dict:
        elements = []
        if button_text and button_url:
            elements.append({
                "tag": "button",
                "text": {"tag": "lark_md", "content": button_text},
                "url": button_url,
                "type": "default"
            })
        card = {
            "config": {"wide_screen_mode": True},
            "header": {
                "title": {"tag": "plain_text", "content": title},
                "template": "blue"
            },
            "elements": [
                {"tag": "markdown", "content": content}
            ] + elements
        }
        resp = requests.post(
            f'{self.BASE}/im/v1/messages?receive_id_type=open_id',
            headers=self._headers(),
            json={
                'receive_id': user_id,
                'msg_type': 'interactive',
                'content': json.dumps(card, ensure_ascii=False)
            },
            timeout=10
        )
        return resp.json()


_default_client = None


def get_feishu_client() -> FeishuClient:
    global _default_client
    if _default_client is None:
        _default_client = FeishuClient()
    return _default_client
