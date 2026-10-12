"""
Supabase (Meoo 托管) 持久化存储 — 用于 Meoo 镜像部署（容器无本地磁盘持久性）。

通过 Supabase REST API (PostgREST) 访问托管 Postgres：
  - 与容器网络环境无关，仅依赖 HTTPS 代理（SUPABASE_URL），已被验证可从函数内访问。
  - 鉴权使用 SUPABASE_SERVICE_ROLE_KEY（服务端密钥，仅存在于容器/服务端，不外泄）。
  - 表结构与 SQLite 版保持一致；证据文件以 base64 存入 evidence_files.file_data(TEXT)。

仅在检测到 SUPABASE_URL + (SUPABASE_SERVICE_ROLE_KEY 或 SUPABASE_ANON_KEY) 时启用。
DDL（建表）通过 `meoo db query --file scripts/supabase_schema.sql` 一次性执行，
运行时仅做 CRUD，因此不需要任何 DDL 权限。
"""

import os
import json
import uuid
import base64
import mimetypes
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple

import requests

from src.utils.logger import get_logger

logger = get_logger(__name__)

_REQUEST_TIMEOUT = 30


class SupabaseStore:
    """Postgres(Supabase) 数据存储，接口与 SQLite Store 保持一致。"""

    def __init__(self):
        self.base = (os.getenv("SUPABASE_URL") or "").rstrip("/")
        self.key = os.getenv("SUPABASE_SERVICE_ROLE_KEY") or os.getenv("SUPABASE_ANON_KEY") or ""
        if not self.base or not self.key:
            raise RuntimeError(
                "缺少 Supabase 连接信息（SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY）"
            )
        self._api = f"{self.base}/rest/v1"
        # 连通性自检：表已通过 meoo db query 预建，这里仅确认代理可达
        try:
            r = requests.get(
                f"{self._api}/specialist_cases?select=id&limit=1",
                headers=self._headers(),
                timeout=10,
            )
            r.raise_for_status()
        except Exception as e:  # 代理不可达 → 触发上层回退到 SQLite
            raise RuntimeError(f"Supabase REST 代理不可达: {e}")
        logger.info("SupabaseStore 已连接 (backend=Supabase REST)")

    # ------------------------------------------------------------------
    # 内部工具
    # ------------------------------------------------------------------

    def _headers(self, prefer: Optional[str] = None) -> Dict[str, str]:
        h = {
            "apikey": self.key,
            "Authorization": f"Bearer {self.key}",
            "Content-Type": "application/json",
        }
        if prefer:
            h["Prefer"] = prefer
        return h

    @staticmethod
    def _row_to_case(d: Dict[str, Any]) -> Dict[str, Any]:
        for k in ("case_json", "result_json", "docs_json"):
            if d.get(k):
                try:
                    d[k] = json.loads(d[k])
                except (json.JSONDecodeError, TypeError):
                    pass
        return d

    # ------------------------------------------------------------------
    # Case CRUD
    # ------------------------------------------------------------------

    def save_case(self, case: Dict[str, Any], result: Dict[str, Any], docs: Dict[str, str]) -> str:
        case_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        summary = result.get("defect_summary") or {}
        if not summary and "summary" in result:
            summary = result["summary"]

        if "summary" in result and isinstance(result["summary"], dict):
            s = result["summary"]
            findings_count = s.get("findings", 0)
            major = s.get("major", 0)
            important = s.get("important", 0)
            general = s.get("general", 0)
            effectiveness = s.get("effectiveness", "")
        else:
            findings_count = result.get("findings_count", 0)
            major = summary.get("重大缺陷", 0)
            important = summary.get("重要缺陷", 0)
            general = summary.get("一般缺陷", 0)
            effectiveness = result.get("effectiveness_rating", "")

        scope = result.get("scope") or case
        company = case.get("company") or (scope.get("company", "未知公司") if isinstance(scope, dict) else "未知公司")
        bt = case.get("business_type", "")
        industry = scope.get("industry", "") if isinstance(scope, dict) else ""

        payload = {
            "id": case_id,
            "company": company,
            "business_type": bt,
            "industry": industry,
            "effectiveness": effectiveness,
            "findings_count": findings_count,
            "major_count": major,
            "important_count": important,
            "general_count": general,
            "case_json": json.dumps(case, ensure_ascii=False, default=str),
            "result_json": json.dumps(result, ensure_ascii=False, default=str),
            "docs_json": json.dumps(docs, ensure_ascii=False, default=str),
            "created_at": now,
            "updated_at": now,
        }
        r = requests.post(
            f"{self._api}/specialist_cases",
            headers=self._headers("return=representation"),
            json=payload,
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        return case_id

    def get_case(self, case_id: str) -> Optional[Dict[str, Any]]:
        r = requests.get(
            f"{self._api}/specialist_cases?id=eq.{case_id}",
            headers=self._headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        rows = r.json()
        return self._row_to_case(rows[0]) if rows else None

    def list_cases(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        url = (
            f"{self._api}/specialist_cases"
            f"?select=id,company,business_type,industry,effectiveness,"
            f"findings_count,major_count,important_count,general_count,created_at,updated_at"
            f"&order=created_at.desc&limit={int(limit)}&offset={int(offset)}"
        )
        r = requests.get(url, headers=self._headers(), timeout=_REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def delete_case(self, case_id: str) -> bool:
        requests.delete(
            f"{self._api}/evidence_files?case_id=eq.{case_id}",
            headers=self._headers(),
            timeout=_REQUEST_TIMEOUT,
        ).raise_for_status()
        r = requests.delete(
            f"{self._api}/specialist_cases?id=eq.{case_id}",
            headers=self._headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        return True

    def count_cases(self) -> int:
        r = requests.get(
            f"{self._api}/specialist_cases?select=id",
            headers={**self._headers(), "Prefer": "count=exact"},
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        cr = r.headers.get("content-range", "*/0")
        try:
            return int(cr.split("/")[-1])
        except (ValueError, IndexError):
            return len(r.json())

    # ------------------------------------------------------------------
    # Evidence file management
    # ------------------------------------------------------------------

    def save_evidence(
        self,
        case_id: str,
        filename: str,
        file_data: bytes,
        file_type: str = "",
        finding_ref: str = "",
        description: str = "",
    ) -> Dict[str, Any]:
        ev_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        content_type, _ = mimetypes.guess_type(filename)
        content_type = content_type or "application/octet-stream"
        payload = {
            "id": ev_id,
            "case_id": case_id,
            "finding_ref": finding_ref,
            "filename": filename,
            "file_type": file_type,
            "content_type": content_type,
            "file_size": len(file_data),
            "file_data": base64.b64encode(file_data).decode("ascii"),
            "description": description,
            "uploaded_at": now,
        }
        r = requests.post(
            f"{self._api}/evidence_files",
            headers=self._headers("return=representation"),
            json=payload,
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        return {
            "id": ev_id,
            "case_id": case_id,
            "finding_ref": finding_ref,
            "filename": filename,
            "file_type": file_type,
            "content_type": content_type,
            "file_size": len(file_data),
            "description": description,
            "uploaded_at": now,
        }

    def list_evidence(self, case_id: str) -> List[Dict[str, Any]]:
        url = (
            f"{self._api}/evidence_files"
            f"?case_id=eq.{case_id}"
            f"&select=id,case_id,finding_ref,filename,file_type,content_type,file_size,description,uploaded_at"
            f"&order=uploaded_at.desc"
        )
        r = requests.get(url, headers=self._headers(), timeout=_REQUEST_TIMEOUT)
        r.raise_for_status()
        return r.json()

    def read_evidence(self, evidence_id: str) -> Optional[Tuple[bytes, str, str]]:
        """读取证据文件字节，返回 (data, filename, content_type)。"""
        r = requests.get(
            f"{self._api}/evidence_files?id=eq.{evidence_id}&select=file_data,filename,content_type",
            headers=self._headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        rows = r.json()
        if not rows:
            return None
        row = rows[0]
        raw = row.get("file_data") or ""
        try:
            data = base64.b64decode(raw)
        except Exception:
            data = raw.encode("utf-8", "ignore")
        return (data, row.get("filename", ""), row.get("content_type") or "application/octet-stream")

    def get_evidence_path(self, evidence_id: str) -> Optional[str]:
        """兼容接口（Supabase 后端不使用本地路径）。"""
        return None

    def delete_evidence(self, evidence_id: str) -> bool:
        r = requests.delete(
            f"{self._api}/evidence_files?id=eq.{evidence_id}",
            headers=self._headers(),
            timeout=_REQUEST_TIMEOUT,
        )
        r.raise_for_status()
        return True
