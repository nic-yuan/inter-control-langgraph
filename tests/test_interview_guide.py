"""访谈作业指导：接口与"不依赖 LLM"的约束。

存在理由（真实事故）：
    这份指导一开始从 `src.collectors.interview` 取，而该模块顶部 import 了 LLM 客户端
    （openai）。在没装 LLM 依赖的环境里整体导入失败，导致一份**纯静态知识**拿不到，
    接口返回 503。现场访谈要能随时翻，不能被这种依赖拖死。

所以本测试锁三件事：
    1. /api/interview/guide 在未启用外部模型时仍返回 200（不受 LLM 开关限制）
    2. 内容来自 knowledge 层，不需要 openai 包
    3. 报告导出支持把指导作为附录追加（单篇导出不受影响）
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(scope="module")
def client():
    from src.specialist_web import app

    app.config.update(TESTING=True)
    with app.test_client() as c:
        yield c


def test_guide_endpoint_works_without_llm(client):
    """即使外部模型未启用，指导也必须可读。"""
    resp = client.get("/api/interview/guide")
    assert resp.status_code == 200, resp.data[:200]
    data = resp.get_json()
    assert data["title"]
    guide = data["guide"]
    assert len(guide) > 500, "指导正文过短，可能是取文失败"
    assert "访谈不是结论来源" in guide
    assert "常见误区" in guide


def test_guide_comes_from_knowledge_layer_not_llm_client():
    """直接从 knowledge 层取，不进 collectors（那条路依赖 openai）。"""
    from src.knowledge import get_interview_technique_guide

    guide = get_interview_technique_guide()
    assert "访谈不是结论来源" in guide
    assert "证据效力" in guide


def test_outline_response_carries_guide(client, monkeypatch):
    """提纲接口在 LLM 关闭时仍应被拦截，但一旦放行要顺带把指导带上。"""
    from src import specialist_web as web

    monkeypatch.setattr(web, "_llm_allowed", lambda: True)
    monkeypatch.setattr(
        web, "_get_interview_modules", lambda: (lambda info: {"outline": ["Q1"]}, None, None)
    )
    resp = client.post("/api/interview/outline", json={"company": "测试公司"})
    assert resp.status_code == 200, resp.data[:200]
    data = resp.get_json()
    assert data["outline"] == {"outline": ["Q1"]}
    assert "访谈不是结论来源" in data["technique_guide"]


def test_word_export_appends_guide_only_for_full_report():
    from docx import Document

    from src.exporters.word_exporter import export_to_word

    guide = "【内控访谈作业指导】\n访谈不是结论来源，是线索来源。"
    docs = {"summary": "# 摘要\n内容"}

    full = export_to_word(docs, {"findings": 1}, "测试公司", interview_guide=guide)
    headings = [p.text for p in Document(io.BytesIO(full)).paragraphs if p.style.name.startswith("Heading")]
    assert any("访谈作业指导" in h for h in headings)

    single = export_to_word(
        docs, {"findings": 1}, include_cover=False,
        titles={"summary": "摘要"}, interview_guide=guide,
    )
    headings_single = [
        p.text for p in Document(io.BytesIO(single)).paragraphs if p.style.name.startswith("Heading")
    ]
    assert not any("访谈作业指导" in h for h in headings_single), "单篇导出不应附整份报告的附录"
