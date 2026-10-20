"""确定性证据采集层（对账 / 台账文件的结构化解析）。

与 LLM 文档分析（`src/llm/deepseek_client.analyze_documents`）的分工：
- 结构化账务数据（余额表、对账单）走本层 —— **确定性、可复算、不依赖模型**；
- 非结构化制度文本才走 LLM，且必须声明为未核验线索。

一句话原则：**能用确定性解析拿到的证据，就不要让模型去"读"。**
"""

from .recon import (
    SCHEMA_NAME,
    read_balance_file,
    recon_evidence_ids,
    run_all,
    run_reconciliation,
)

__all__ = [
    "SCHEMA_NAME",
    "read_balance_file",
    "run_reconciliation",
    "run_all",
    "recon_evidence_ids",
]
