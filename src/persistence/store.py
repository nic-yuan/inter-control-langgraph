"""
SQLite 持久化存储 — 纯 stdlib，零外部依赖
"""

import os
import json
import uuid
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional, Any
from contextlib import contextmanager

_DB_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "data",
)
_DB_PATH = os.path.join(_DB_DIR, "specialist.db")
_EVIDENCE_DIR = os.path.join(_DB_DIR, "evidence")

os.makedirs(_DB_DIR, exist_ok=True)
os.makedirs(_EVIDENCE_DIR, exist_ok=True)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS specialist_cases (
    id              TEXT PRIMARY KEY,
    company         TEXT NOT NULL,
    business_type   TEXT,
    industry        TEXT,
    effectiveness   TEXT,
    findings_count  INTEGER DEFAULT 0,
    major_count     INTEGER DEFAULT 0,
    important_count INTEGER DEFAULT 0,
    general_count   INTEGER DEFAULT 0,
    case_json       TEXT,
    result_json     TEXT,
    docs_json       TEXT,
    created_at      TEXT,
    updated_at      TEXT
);

CREATE TABLE IF NOT EXISTS evidence_files (
    id          TEXT PRIMARY KEY,
    case_id     TEXT NOT NULL,
    finding_ref TEXT,
    filename    TEXT NOT NULL,
    file_path   TEXT NOT NULL,
    file_type   TEXT,
    file_size   INTEGER DEFAULT 0,
    description TEXT,
    uploaded_at TEXT,
    FOREIGN KEY (case_id) REFERENCES specialist_cases(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_cases_company ON specialist_cases(company);
CREATE INDEX IF NOT EXISTS idx_cases_created ON specialist_cases(created_at);
CREATE INDEX IF NOT EXISTS idx_evidence_case ON evidence_files(case_id);
"""


def _remove_file_quietly(path: Optional[str]) -> bool:
    """删除单个物理文件；不存在或删不掉都返回 False（不抛异常）。

    删除接口的返回值语义是"数据库记录是否删掉"，不能因为一个文件已被
    手工清理过就让接口报错，否则前端会误以为删除失败而重试。
    """
    if not path:
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


class Store:
    """SQLite 数据存储，进程内单例。"""

    def __init__(self, db_path: str = None, evidence_dir: str = None):
        self.db_path = db_path or _DB_PATH
        if db_path:
            os.makedirs(os.path.dirname(os.path.abspath(self.db_path)), exist_ok=True)
        if evidence_dir:
            self.evidence_dir = evidence_dir
        elif db_path:
            # 自定义数据库路径时，证据默认与库文件同级的 evidence/（避免写进仓库 data/）
            self.evidence_dir = os.path.join(
                os.path.dirname(os.path.abspath(self.db_path)), "evidence")
        else:
            self.evidence_dir = _EVIDENCE_DIR
        os.makedirs(self.evidence_dir, exist_ok=True)
        self._init_schema()

    def _init_schema(self):
        with self._conn() as c:
            c.executescript(_SCHEMA)

    @contextmanager
    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Case CRUD
    # ------------------------------------------------------------------

    def save_case(
        self,
        case: Dict[str, Any],
        result: Dict[str, Any],
        docs: Dict[str, str],
    ) -> str:
        """保存检查案例（含输入、结果、渲染文档）。返回 case_id。"""
        case_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        summary = result.get("defect_summary") or {}
        if not summary and "summary" in result:
            summary = result["summary"]

        # 兼容两种返回格式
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
        company = case.get("company") or scope.get("company", "未知公司")
        bt = case.get("business_type", "")
        industry = scope.get("industry", "") if isinstance(scope, dict) else ""

        with self._conn() as c:
            c.execute(
                """INSERT INTO specialist_cases
                   (id, company, business_type, industry, effectiveness,
                    findings_count, major_count, important_count, general_count,
                    case_json, result_json, docs_json, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    case_id, company, bt, industry, effectiveness,
                    findings_count, major, important, general,
                    json.dumps(case, ensure_ascii=False, default=str),
                    json.dumps(result, ensure_ascii=False, default=str),
                    json.dumps(docs, ensure_ascii=False, default=str),
                    now, now,
                ),
            )
        return case_id

    def get_case(self, case_id: str) -> Optional[Dict[str, Any]]:
        """获取单个案例详情。"""
        with self._conn() as c:
            row = c.execute(
                "SELECT * FROM specialist_cases WHERE id = ?", (case_id,)
            ).fetchone()
        if not row:
            return None
        return self._row_to_case(row)

    def list_cases(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        """列出案例（摘要，不含 JSON 全量）。"""
        with self._conn() as c:
            rows = c.execute(
                """SELECT id, company, business_type, industry, effectiveness,
                          findings_count, major_count, important_count, general_count,
                          created_at, updated_at
                   FROM specialist_cases
                   ORDER BY created_at DESC
                   LIMIT ? OFFSET ?""",
                (limit, offset),
            ).fetchall()
        return [dict(r) for r in rows]

    def delete_case(self, case_id: str) -> bool:
        """删除案例及其全部证据（DB 记录 + 磁盘文件）。

        先在同一事务里删证据记录与案例行，提交成功后再逐个删除物理文件：
        顺序不能反——若先删文件而事务回滚，就会留下"有记录没文件"的脏数据。
        文件已被手工删除 / 无法删除时不报错（返回仍以案例行是否删掉为准）。
        """
        with self._conn() as c:
            rows = c.execute(
                "SELECT file_path FROM evidence_files WHERE case_id = ?", (case_id,)
            ).fetchall()
            cur = c.execute("DELETE FROM specialist_cases WHERE id = ?", (case_id,))
            # 删除关联证据文件记录
            c.execute("DELETE FROM evidence_files WHERE case_id = ?", (case_id,))
            deleted = cur.rowcount > 0
        for row in rows:
            _remove_file_quietly(row["file_path"])
        return deleted

    def count_cases(self) -> int:
        with self._conn() as c:
            row = c.execute("SELECT COUNT(*) as cnt FROM specialist_cases").fetchone()
            return row["cnt"] if row else 0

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
        """保存证据文件到磁盘 + 记录元数据。"""
        ev_id = str(uuid.uuid4())
        now = datetime.now().isoformat()
        # 安全文件名：只保留字母数字中文和._-
        safe_name = "".join(ch if ch.isalnum() or ch in "._-中" else "_" for ch in filename)
        stored_name = f"{ev_id[:8]}_{safe_name}"
        file_path = os.path.join(self.evidence_dir, stored_name)
        with open(file_path, "wb") as f:
            f.write(file_data)

        with self._conn() as c:
            c.execute(
                """INSERT INTO evidence_files
                   (id, case_id, finding_ref, filename, file_path, file_type,
                    file_size, description, uploaded_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    ev_id, case_id, finding_ref, filename, file_path,
                    file_type, len(file_data), description, now,
                ),
            )
        return {
            "id": ev_id,
            "case_id": case_id,
            "finding_ref": finding_ref,
            "filename": filename,
            "file_type": file_type,
            "file_size": len(file_data),
            "description": description,
            "uploaded_at": now,
        }

    def list_evidence(self, case_id: str) -> List[Dict[str, Any]]:
        """列出某案例的所有证据文件。"""
        with self._conn() as c:
            rows = c.execute(
                """SELECT id, case_id, finding_ref, filename, file_path,
                          file_type, file_size, description, uploaded_at
                   FROM evidence_files
                   WHERE case_id = ?
                   ORDER BY uploaded_at DESC""",
                (case_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_evidence_path(self, evidence_id: str) -> Optional[str]:
        """获取证据文件磁盘路径。"""
        with self._conn() as c:
            row = c.execute(
                "SELECT file_path FROM evidence_files WHERE id = ?", (evidence_id,)
            ).fetchone()
        return row["file_path"] if row else None

    def delete_evidence(self, evidence_id: str) -> bool:
        """删除证据文件（磁盘 + 记录）。文件已不存在时仍继续删记录。"""
        with self._conn() as c:
            row = c.execute(
                "SELECT file_path FROM evidence_files WHERE id = ?", (evidence_id,)
            ).fetchone()
            if not row:
                return False
            file_path = row["file_path"]
            c.execute("DELETE FROM evidence_files WHERE id = ?", (evidence_id,))
        _remove_file_quietly(file_path)
        return True

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _row_to_case(row: sqlite3.Row) -> Dict[str, Any]:
        d = dict(row)
        for k in ("case_json", "result_json", "docs_json"):
            if d.get(k):
                try:
                    d[k] = json.loads(d[k])
                except (json.JSONDecodeError, TypeError):
                    pass
        return d
