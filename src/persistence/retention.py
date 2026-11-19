"""数据治理：容量统计 / 备份恢复 / 过期清理 / 孤儿证据 / VACUUM（W2-A）。

为什么单独一个模块
------------------
运维动作（备份、清理、压库）不应该和 Web 进程的生命周期绑在一起，也不该
在 import 时就产生副作用。这里全部是**可参数化的纯函数**：默认路径取
``agent/data`` 与 ``agent/logs``，但每个入口都允许显式传路径，因此测试可以
完全在临时目录里跑，不会碰仓库里的真实数据。

设计约束
--------
1. 只用标准库（sqlite3 / zipfile / hashlib / pathlib…），不依赖 Flask、
   不 import 日志封装，方便在容器、CI、离线机器上直接调用。
2. ``data_stats`` 是**只读**的：用 SQLite URI ``mode=ro`` 打开数据库，不建库、
   不写 WAL、不触发 checkpoint；路径不存在时返回 0 而不是去创建文件。
3. 删除顺序一律"先 DB 事务提交，再删物理文件"。反过来会留下"有记录没文件"
   的脏数据；而"文件已先被手工删掉"则属于可容忍情况，不报错。
4. 备份默认**不包含 `.env`**（含密钥），只包含 `.env.example` 作为配置模板；
   ``restore`` 也会拒绝任何试图写 `.env` 的条目（防篡改/防误覆盖密钥）。
5. **破坏性操作默认不可执行**：``purge_orphan_evidence`` / ``cleanup_old_cases``
   / ``vacuum_db`` / ``restore`` 都必须显式 ``confirm=True`` 才会写盘；只传
   ``dry_run=True`` 时只做只读演练；两者都不传则抛 ``ValueError``。
   这是 2026-11-19 误清理事故后的硬性防护（默认参数绝不能删数据）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 默认路径与阈值（测试/运维都可通过参数覆盖）
# ---------------------------------------------------------------------------

# src/persistence/retention.py -> src/persistence -> src -> agent（仓库根目录）
REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DATA_DIR = os.path.join(REPO_ROOT, "data")
LOGS_DIR = os.path.join(REPO_ROOT, "logs")
DB_PATH = os.path.join(DATA_DIR, "specialist.db")
EVIDENCE_DIR = os.path.join(DATA_DIR, "evidence")
CHECKPOINT_DB = os.path.join(DATA_DIR, "hitl_checkpoints.sqlite")
RUN_META_FILE = os.path.join(DATA_DIR, "hitl_runs.json")
ENV_EXAMPLE_FILE = os.path.join(REPO_ROOT, ".env.example")

# 容量告警阈值：单文件 200MB、数据总量 1GB（超过就提示备份/清理，不自动动数据）
MAX_FILE_BYTES = 200 * 1024 * 1024
MAX_TOTAL_BYTES = 1024 * 1024 * 1024

BACKUP_FORMAT = "specialist-backup/1"
_MANIFEST_NAME = "manifest.json"


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------

def format_bytes(num: Optional[float]) -> str:
    """把字节数格式化成便于人读的字符串（如 ``68.0 MB``）。"""
    try:
        n = float(num or 0)
    except (TypeError, ValueError):
        return "0 B"
    sign = "-" if n < 0 else ""
    n = abs(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            if unit == "B":
                return f"{sign}{int(n)} B"
            return f"{sign}{n:.1f} {unit}"
        n /= 1024.0
    return f"{sign}{n:.1f} TB"


def _normpath(path: Any) -> str:
    """跨平台比较用：绝对化 + 统一分隔符 + 大小写归一（Windows 不区分大小写）。"""
    if not path:
        return ""
    try:
        p = os.path.abspath(str(path))
    except (TypeError, ValueError):
        return ""
    return os.path.normcase(p)


def _basename(path: Any) -> str:
    if not path:
        return ""
    return os.path.basename(str(path).replace("\\", "/"))


def _file_size(path: Any) -> int:
    try:
        return os.path.getsize(path) if os.path.isfile(path) else 0
    except OSError:
        return 0


def _iter_files(root: str) -> List[str]:
    """递归列出目录下的普通文件（排序保证结果稳定；目录不存在返回空）。"""
    if not root or not os.path.isdir(root):
        return []
    out: List[str] = []
    for dirpath, _dirnames, filenames in os.walk(root):
        for name in filenames:
            full = os.path.join(dirpath, name)
            if os.path.isfile(full):
                out.append(full)
    return sorted(out)


def _dir_size(root: str) -> Tuple[int, int]:
    """返回 (文件数, 总字节)。"""
    files = _iter_files(root)
    return len(files), sum(_file_size(f) for f in files)


def _readonly_conn(db_path: str) -> sqlite3.Connection:
    """以只读方式打开 SQLite（不存在的库不会被创建）。"""
    uri = "file:" + _uri_path(db_path) + "?mode=ro"
    return sqlite3.connect(uri, uri=True)


def _uri_path(path: str) -> str:
    """把本地路径转成 SQLite URI 可用的形式（保留盘符、百分号转义）。"""
    p = os.path.abspath(path).replace("\\", "/")
    if p.startswith("//"):  # UNC：\\server\share -> //server/share
        return "//" + p[2:]
    return "/" + p if not p.startswith("/") else p


def _query_db(db_path: str, sql: str, params: Iterable[Any] = ()) -> Optional[List[sqlite3.Row]]:
    """只读查询；库/表不存在返回 None（不抛异常）。"""
    if not os.path.isfile(db_path):
        return None
    conn = None
    try:
        conn = _readonly_conn(db_path)
        return conn.execute(sql, tuple(params)).fetchall()
    except sqlite3.Error:
        return None
    finally:
        if conn is not None:
            conn.close()


def _count_cases(db_path: str) -> int:
    rows = _query_db(db_path, "SELECT COUNT(*) FROM specialist_cases")
    return int(rows[0][0]) if rows else 0


def _evidence_summary(db_path: str) -> Dict[str, int]:
    """证据记录数/记录申报总字节（DB 口径）。"""
    out = {"count": 0, "bytes": 0}
    rows = _query_db(
        db_path,
        "SELECT COUNT(*), COALESCE(SUM(file_size), 0) FROM evidence_files",
    )
    if rows:
        out["count"] = int(rows[0][0] or 0)
        out["bytes"] = int(rows[0][1] or 0)
    return out


def _parse_created_at(value: Any) -> Optional[datetime]:
    """解析 created_at；兼容 ``2026-11-19T14:51:08`` / 带空格 / 带时区。"""
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    for candidate in (text, text.replace("Z", "+00:00")):
        try:
            return datetime.fromisoformat(candidate)
        except ValueError:
            continue
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(text[:19], fmt)
        except ValueError:
            continue
    return None


def _remove_quietly(path: Any) -> bool:
    if not path:
        return False
    try:
        os.remove(path)
        return True
    except OSError:
        return False


def _require_confirmation(action: str, dry_run: bool, confirm: bool) -> None:
    """破坏性操作的护栏：未确认且非演练 -> 直接拒绝，绝不"默认执行"。"""
    if not dry_run and not confirm:
        raise ValueError(
            f"{action}属于破坏性操作，已拒绝执行：请显式传 confirm=True 才会写盘；"
            f"只想先看影响请传 dry_run=True。")


# ---------------------------------------------------------------------------
# 路径解析：显式参数 > store 实例属性 > 默认仓库路径
# ---------------------------------------------------------------------------

def _resolve_db_path(store: Any = None, db_path: Optional[str] = None) -> str:
    if db_path:
        return os.path.abspath(db_path)
    p = getattr(store, "db_path", None) if store is not None else None
    return os.path.abspath(p) if p else DB_PATH


def _resolve_data_dir(store: Any = None, data_dir: Optional[str] = None,
                      db_path: Optional[str] = None) -> str:
    if data_dir:
        return os.path.abspath(data_dir)
    p = getattr(store, "data_dir", None) if store is not None else None
    if p:
        return os.path.abspath(p)
    # 未显式给 data 目录时，以库文件所在目录为数据目录（临时目录测试的自然语义）
    return os.path.dirname(_resolve_db_path(store, db_path))


def _resolve_evidence_dir(store: Any = None, evidence_dir: Optional[str] = None,
                          data_dir: Optional[str] = None) -> str:
    if evidence_dir:
        return os.path.abspath(evidence_dir)
    p = getattr(store, "evidence_dir", None) if store is not None else None
    if p:
        return os.path.abspath(p)
    return os.path.join(data_dir or DATA_DIR, "evidence")


# ---------------------------------------------------------------------------
# 1) 容量统计（只读）
# ---------------------------------------------------------------------------

def data_stats(
    store: Any = None,
    *,
    db_path: Optional[str] = None,
    data_dir: Optional[str] = None,
    evidence_dir: Optional[str] = None,
    logs_dir: Optional[str] = None,
    max_file_bytes: int = MAX_FILE_BYTES,
    max_total_bytes: int = MAX_TOTAL_BYTES,
) -> Dict[str, Any]:
    """统计数据占用，并对超阈值项给出 warnings（中文）。

    返回字段：
      cases               案例数（DB）
      evidence_db_count   证据记录数（DB）
      evidence_db_bytes   证据记录申报字节（DB file_size 之和）
      evidence_files      证据目录实际文件数
      evidence_dir_bytes  证据目录实际占用字节
      db_path/db_bytes            SQLite 主库
      checkpoint_path/checkpoint_bytes  HITL checkpoint 库
      runs_meta_path/hitl_runs_bytes    HITL 运行元数据 json
      logs_dir/logs_bytes        运行日志目录
      data_dir/data_total_bytes  数据目录合计（不含 logs）
      total_bytes         本次统计口径总占用（data + logs）
      warnings            容量告警列表（空列表表示健康）

    只读：数据库以 ``mode=ro`` 打开，任何文件都不会被创建或修改。
    """
    db = _resolve_db_path(store, db_path)
    data = _resolve_data_dir(store, data_dir, db)
    ev = _resolve_evidence_dir(store, evidence_dir, data)
    logs = os.path.abspath(logs_dir) if logs_dir else LOGS_DIR

    checkpoint = os.path.join(data, os.path.basename(CHECKPOINT_DB))
    runs_meta = os.path.join(data, os.path.basename(RUN_META_FILE))

    evidence_files, evidence_dir_bytes = _dir_size(ev)
    logs_files, logs_bytes = _dir_size(logs)
    evidence_db = _evidence_summary(db)

    stats: Dict[str, Any] = {
        "cases": _count_cases(db),
        "evidence_db_count": evidence_db["count"],
        "evidence_db_bytes": evidence_db["bytes"],
        "evidence_files": evidence_files,
        "evidence_dir_bytes": evidence_dir_bytes,
        "db_path": db,
        "db_bytes": _file_size(db),
        "checkpoint_path": checkpoint,
        "checkpoint_bytes": _file_size(checkpoint),
        "runs_meta_path": runs_meta,
        "hitl_runs_bytes": _file_size(runs_meta),
        "logs_dir": logs,
        "logs_files": logs_files,
        "logs_bytes": logs_bytes,
        "evidence_dir": ev,
        "data_dir": data,
    }
    data_total = stats["db_bytes"] + stats["checkpoint_bytes"] + stats["hitl_runs_bytes"] + evidence_dir_bytes
    stats["data_total_bytes"] = data_total
    stats["total_bytes"] = data_total + logs_bytes

    warnings: List[str] = []
    file_checks = [
        ("SQLite 主库", db, stats["db_bytes"]),
        ("HITL checkpoint 库", checkpoint, stats["checkpoint_bytes"]),
        ("HITL 运行元数据 hitl_runs.json", runs_meta, stats["hitl_runs_bytes"]),
    ]
    for label, path, size in file_checks:
        if max_file_bytes and size > max_file_bytes:
            warnings.append(
                f"{label} 大小 {format_bytes(size)} 超过单文件阈值 {format_bytes(max_file_bytes)}：{path}")
    if max_file_bytes and evidence_dir_bytes > max_file_bytes:
        warnings.append(
            f"证据目录合计 {format_bytes(evidence_dir_bytes)} 超过单文件阈值 "
            f"{format_bytes(max_file_bytes)}（{ev}）")
    if max_file_bytes and logs_bytes > max_file_bytes:
        warnings.append(
            f"日志目录合计 {format_bytes(logs_bytes)} 超过单文件阈值 "
            f"{format_bytes(max_file_bytes)}（{logs}）")
    if max_total_bytes and stats["total_bytes"] > max_total_bytes:
        warnings.append(
            f"数据总量 {format_bytes(stats['total_bytes'])} 超过总量阈值 "
            f"{format_bytes(max_total_bytes)}")
    stats["warnings"] = warnings
    return stats


# ---------------------------------------------------------------------------
# 2) 孤儿证据：DB 无记录、但证据目录里存在的文件
# ---------------------------------------------------------------------------

def purge_orphan_evidence(
    store: Any = None,
    dry_run: bool = False,
    *,
    confirm: bool = False,
    db_path: Optional[str] = None,
    data_dir: Optional[str] = None,
    evidence_dir: Optional[str] = None,
) -> Dict[str, Any]:
    """清理孤儿证据文件（DB 里没有任何记录指向它们）。

    判定：文件的绝对路径不在任何 ``evidence_files.file_path`` 中，**且**文件名
    （basename）也不同 —— 后者用于兼容"数据目录整体搬过家/换过盘符"后 DB 里
    仍是旧绝对路径的情况，避免把有效证据误判成孤儿。

    破坏性操作：``dry_run=False`` 时必须 ``confirm=True``，否则抛 ``ValueError``
    （默认参数绝不会删文件）；``dry_run=True`` 只做只读演练。

    返回：
      scanned             扫描到的文件数
      orphans             孤儿文件数
      orphan_files        孤儿文件名列表（便于人工复核）
      deleted             实际删除数（dry_run 恒为 0）
      freed_bytes         实际释放字节（dry_run 恒为 0）
      reclaimable_bytes   可释放字节（dry_run 时即预计能释放多少）
      would_delete        dry_run 下"将会删除"的孤儿数（真删时等于 deleted）
      missing_records     DB 有记录但磁盘文件已丢失的条数（只报告，不删记录）
      dry_run             是否演练
      warning             数据库不可用等情况下的人读说明（可选）

    安全：数据库文件不存在时**不删任何东西**（无法证明谁是孤儿），只报告。
    """
    _require_confirmation("孤儿证据清理", dry_run, confirm)
    db = _resolve_db_path(store, db_path)
    data = _resolve_data_dir(store, data_dir, db)
    ev = _resolve_evidence_dir(store, evidence_dir, data)

    files = _iter_files(ev)
    result: Dict[str, Any] = {
        "scanned": len(files),
        "orphans": 0,
        "orphan_files": [],
        "deleted": 0,
        "freed_bytes": 0,
        "reclaimable_bytes": 0,
        "would_delete": 0,
        "missing_records": 0,
        "dry_run": bool(dry_run),
        "evidence_dir": ev,
        "db_path": db,
    }
    if not os.path.isdir(ev):
        result["warning"] = f"证据目录不存在，跳过：{ev}"
        return result
    if not os.path.isfile(db):
        result["warning"] = f"数据库不存在，无法判定孤儿（未删除任何文件）：{db}"
        return result

    rows = _query_db(db, "SELECT file_path FROM evidence_files")
    if rows is None:
        result["warning"] = f"数据库不可读（或缺少 evidence_files 表），未删除任何文件：{db}"
        return result

    known_paths = set()
    known_names = set()
    for row in rows:
        file_path = row[0]
        if not file_path:
            continue
        known_paths.add(_normpath(file_path))
        name = _basename(file_path)
        if name:
            known_names.add(name)
        if not os.path.isfile(str(file_path)):
            result["missing_records"] += 1

    for full in files:
        if _normpath(full) in known_paths:
            continue
        if os.path.basename(full) in known_names:
            continue
        size = _file_size(full)
        result["orphans"] += 1
        result["orphan_files"].append(os.path.basename(full))
        result["reclaimable_bytes"] += size
        if not dry_run and _remove_quietly(full):
            result["deleted"] += 1
            result["freed_bytes"] += size
    result["would_delete"] = result["orphans"]
    return result


# ---------------------------------------------------------------------------
# 3) 过期案例清理（含物理证据）
# ---------------------------------------------------------------------------

def cleanup_old_cases(
    store: Any = None,
    days: int = 180,
    dry_run: bool = False,
    *,
    confirm: bool = False,
    db_path: Optional[str] = None,
    data_dir: Optional[str] = None,
    evidence_dir: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """按 ``created_at`` 删除超过 ``days`` 天的案例，并删除其证据物理文件。

    破坏性操作：``dry_run=False`` 时必须 ``confirm=True``，否则抛 ``ValueError``；
    ``dry_run=True`` 只统计影响面、不写盘。

    返回：
      scanned           案例总数
      matched           命中删除条件的案例数
      deleted           实际删除数（dry_run 恒为 0）
      freed_bytes       实际释放证据字节（dry_run 恒为 0）
      reclaimable_bytes 可释放证据字节
      would_delete      dry_run 下"将会删除"的案例数（真删时等于 deleted）
      case_ids          命中的案例 id 列表
      cutoff/days/now   本次判定口径（便于审计与复核）
      dry_run           是否演练

    安全：``created_at`` 缺失或无法解析的案例一律**不删**（宁可漏删不可误删）。
    删除顺序：DB 事务删记录并提交 -> 再删物理文件。
    """
    _require_confirmation("过期案例清理", dry_run, confirm)
    try:
        days = int(days)
    except (TypeError, ValueError):
        raise ValueError(f"days 必须是整数：{days!r}")
    if days < 0:
        raise ValueError(f"days 不能为负数：{days}")

    db = _resolve_db_path(store, db_path)
    data = _resolve_data_dir(store, data_dir, db)
    ev = _resolve_evidence_dir(store, evidence_dir, data)
    now_dt = now or datetime.now()
    cutoff = now_dt - timedelta(days=days)

    result: Dict[str, Any] = {
        "scanned": 0,
        "matched": 0,
        "deleted": 0,
        "freed_bytes": 0,
        "reclaimable_bytes": 0,
        "would_delete": 0,
        "case_ids": [],
        "cutoff": cutoff.isoformat(timespec="seconds"),
        "days": days,
        "now": now_dt.isoformat(timespec="seconds"),
        "dry_run": bool(dry_run),
        "db_path": db,
    }
    if not os.path.isfile(db):
        result["warning"] = f"数据库不存在，跳过：{db}"
        return result

    conn = None
    try:
        conn = sqlite3.connect(db)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT id, created_at FROM specialist_cases").fetchall()
        result["scanned"] = len(rows)
        matched: List[str] = []
        for row in rows:
            created = _parse_created_at(row["created_at"])
            if created is None:
                continue  # 无法解析 -> 保守跳过
            if created.tzinfo is not None and cutoff.tzinfo is None:
                created = created.replace(tzinfo=None)
            if created < cutoff:
                matched.append(str(row["id"]))
        result["matched"] = len(matched)
        result["would_delete"] = len(matched)
        result["case_ids"] = matched
        if not matched:
            return result

        evidence: List[Tuple[str, int]] = []
        for case_id in matched:
            for ev_row in conn.execute(
                "SELECT file_path, file_size FROM evidence_files WHERE case_id = ?",
                (case_id,),
            ).fetchall():
                path = ev_row["file_path"]
                size = _file_size(path)
                evidence.append((path, int(size or ev_row["file_size"] or 0)))
        result["reclaimable_bytes"] = sum(size for _, size in evidence)

        if dry_run:
            return result

        # DB 事务：先删证据记录与案例行，提交成功后再删物理文件
        try:
            conn.execute("BEGIN IMMEDIATE")
            for case_id in matched:
                conn.execute("DELETE FROM evidence_files WHERE case_id = ?", (case_id,))
                conn.execute("DELETE FROM specialist_cases WHERE id = ?", (case_id,))
            conn.commit()
        except sqlite3.Error:
            conn.rollback()
            raise
        for path, size in evidence:
            if _remove_quietly(path):
                result["freed_bytes"] += size
        result["deleted"] = len(matched)
        return result
    finally:
        if conn is not None:
            conn.close()


# ---------------------------------------------------------------------------
# 4) VACUUM
# ---------------------------------------------------------------------------

def vacuum_db(db_path: Optional[str] = None, *, store: Any = None,
              dry_run: bool = False, confirm: bool = False) -> Dict[str, Any]:
    """对 SQLite 执行 VACUUM，返回前后体积与回收量。

    破坏性操作（会重写库文件）：``dry_run=False`` 时必须 ``confirm=True``，
    否则抛 ``ValueError``；``dry_run=True`` 只报告库文件大小、不执行 VACUUM。

    返回：``{db_path, before_bytes, after_bytes, reclaimed_bytes, vacuumed,
    dry_run, would_vacuum, warning/error}``
    VACUUM 需要临时磁盘空间（约等于库大小），库不存在时直接跳过。
    """
    _require_confirmation("SQLite VACUUM", dry_run, confirm)
    path = _resolve_db_path(store, db_path)
    before = _file_size(path)
    result: Dict[str, Any] = {
        "db_path": path,
        "before_bytes": before,
        "after_bytes": before,
        "reclaimed_bytes": 0,
        "vacuumed": False,
        "dry_run": bool(dry_run),
        "would_vacuum": os.path.isfile(path),
    }
    if dry_run:
        if not os.path.isfile(path):
            result["warning"] = f"数据库不存在，跳过 VACUUM：{path}"
        return result
    if not os.path.isfile(path):
        result["warning"] = f"数据库不存在，跳过 VACUUM：{path}"
        return result
    conn = None
    try:
        conn = sqlite3.connect(path)
        conn.execute("VACUUM")
        conn.commit()
        after = _file_size(path)
        result.update(
            after_bytes=after,
            reclaimed_bytes=max(before - after, 0),
            vacuumed=True,
        )
    except sqlite3.Error as exc:  # 锁被占用等：不抛，交给人读错误
        result["error"] = f"VACUUM 失败：{exc}"
    finally:
        if conn is not None:
            conn.close()
    return result


# ---------------------------------------------------------------------------
# 5) 备份（zip + manifest 校验）
# ---------------------------------------------------------------------------

def _app_version() -> str:
    """取应用版本号；导入失败时回落 unknown（备份不应因版本模块异常而失败）。"""
    try:
        from src import config  # 局部导入：避免模块级对 config 的硬依赖
        return str(getattr(config, "APP_VERSION", "unknown"))
    except Exception:  # pragma: no cover - 仅在极端环境触发
        return "unknown"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _sqlite_snapshot_bytes(db_path: str) -> bytes:
    """用 SQLite 在线备份 API 取一致快照，避免直接拷贝运行时文件读到半页。

    失败时回落为直接读文件（例如库损坏/不是 SQLite 时仍尽量保留原始字节）。
    """
    tmp_name = None
    try:
        fd, tmp_name = tempfile.mkstemp(suffix=".db", prefix="specialist-backup-")
        os.close(fd)
        src = _readonly_conn(db_path)
        try:
            dst = sqlite3.connect(tmp_name)
            try:
                src.backup(dst)
                dst.commit()
            finally:
                dst.close()
        finally:
            src.close()
        with open(tmp_name, "rb") as f:
            return f.read()
    except (sqlite3.Error, OSError):
        with open(db_path, "rb") as f:
            return f.read()
    finally:
        if tmp_name:
            _remove_quietly(tmp_name)


def _arcname_for(path: str, root: str, fallback_dir: str) -> str:
    """生成 zip 内相对路径；不允许出现 ``..``（越界则落到 fallback 目录）。"""
    try:
        rel = os.path.relpath(os.path.abspath(path), root)
    except ValueError:
        rel = os.path.join("..", os.path.basename(path))
    if rel.startswith("..") or os.path.isabs(rel):
        rel = os.path.join(fallback_dir, os.path.basename(path))
    return rel.replace(os.sep, "/")


def _unique_archive_path(out_dir: str, timestamp: str) -> str:
    base = os.path.join(out_dir, f"specialist-backup-{timestamp}")
    candidate = base + ".zip"
    i = 2
    while os.path.exists(candidate):
        candidate = f"{base}-{i}.zip"
        i += 1
    return candidate


def backup(
    out_dir: str,
    db_path: Optional[str] = None,
    *,
    store: Any = None,
    data_dir: Optional[str] = None,
    root_dir: Optional[str] = None,
    timestamp: Optional[str] = None,
) -> Dict[str, Any]:
    """把数据打包成 zip（含 manifest 校验清单），返回归档信息。

    打包内容（存在才打）：
      data/<主库名>（specialist.db，按 SQLite 在线快照）
      data/hitl_runs.json
      data/evidence/**（证据文件）
      .env.example（配置模板）
      manifest.json（时间/版本/文件清单/逐文件 sha256/总字节）

    明确**不打包** ``.env``（含密钥）、``hitl_checkpoints.sqlite``（可重建的运行时
    checkpoint）与 ``logs/``（可再生的调用日志）。

    返回 ``{archive, files, file_list, bytes, sha256, manifest}``：
      files     打包的文件数（含 manifest 自身）
      bytes     归档文件（zip）字节数
      sha256    归档文件整体 sha256（可用于异地校验）
    """
    if not out_dir:
        raise ValueError("必须提供备份输出目录 out_dir")
    out_dir = os.path.abspath(out_dir)
    db = _resolve_db_path(store, db_path)
    data = _resolve_data_dir(store, data_dir, db)
    root = os.path.abspath(root_dir) if root_dir else os.path.dirname(data)
    ts = timestamp or datetime.now().strftime("%Y%m%d-%H%M%S")

    os.makedirs(out_dir, exist_ok=True)
    archive = _unique_archive_path(out_dir, ts)

    # (物理路径, zip 内路径, 是否 sqlite 快照)
    planned: List[Tuple[str, str, bool]] = []
    if os.path.isfile(db):
        planned.append((db, _arcname_for(db, root, "data"), True))
    runs_meta = os.path.join(data, os.path.basename(RUN_META_FILE))
    if os.path.isfile(runs_meta):
        planned.append((runs_meta, _arcname_for(runs_meta, root, "data"), False))
    ev = _resolve_evidence_dir(store, None, data)
    for full in _iter_files(ev):
        planned.append((full, _arcname_for(full, root, "data/evidence"), False))
    env_example = os.path.join(root, ".env.example")
    if os.path.isfile(env_example):
        planned.append((env_example, ".env.example", False))

    entries: List[Dict[str, Any]] = []
    total_uncompressed = 0
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path, arcname, is_db in planned:
            if _basename(arcname).lower() == ".env":
                continue  # 双保险：任何情况下都不把 .env 打进包
            payload = _sqlite_snapshot_bytes(path) if is_db else _read_open(path)
            sha = _sha256_bytes(payload)
            zf.writestr(arcname, payload)
            entries.append({"path": arcname, "size": len(payload), "sha256": sha})
            total_uncompressed += len(payload)

        manifest = {
            "format": BACKUP_FORMAT,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "app_version": _app_version(),
            "source": {"db_path": db, "data_dir": data},
            "files": entries,
            "total_bytes": total_uncompressed,
            "excludes": [".env", "hitl_checkpoints.sqlite", "logs/"],
        }
        zf.writestr(
            _MANIFEST_NAME,
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8"),
        )

    return {
        "archive": archive,
        "files": len(entries) + 1,
        "file_list": [e["path"] for e in entries],
        "bytes": _file_size(archive),
        "sha256": _sha256_file(archive),
        "manifest": manifest,
    }


def _read_open(path: str) -> bytes:
    with open(path, "rb") as f:
        return f.read()


# ---------------------------------------------------------------------------
# 6) 恢复（先校验 manifest，再落盘）
# ---------------------------------------------------------------------------

def _safe_relpath(arcname: str) -> str:
    """zip 条目 -> 安全相对路径；拒绝绝对路径、盘符与 ``..``（zip slip）。"""
    name = str(arcname or "").replace("\\", "/")
    if not name or name.startswith("/") or re.match(r"^[A-Za-z]:", name):
        raise ValueError(f"备份中包含非法路径，拒绝恢复：{arcname!r}")
    parts = [p for p in name.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise ValueError(f"备份中包含越界路径，拒绝恢复：{arcname!r}")
    if not parts:
        raise ValueError(f"备份中包含空路径，拒绝恢复：{arcname!r}")
    return os.path.join(*parts)


def _zip_entry_sha(zf: zipfile.ZipFile, name: str) -> Tuple[str, int]:
    h = hashlib.sha256()
    size = 0
    with zf.open(name) as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def restore(
    archive: str,
    target_dir: Optional[str] = None,
    force: bool = False,
    *,
    confirm: bool = False,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """从 ``backup()`` 产生的 zip 恢复数据。

    流程：读 manifest -> 逐文件校验 sha256 与大小（全部通过才开始写盘）->
    ``force=False`` 且目标目录已存在时拒绝（``FileExistsError``）-> 安全解包。

    破坏性操作（会写/覆盖目标目录）：``dry_run=False`` 时必须 ``confirm=True``，
    否则抛 ``ValueError``；``dry_run=True`` 只校验备份并列出将恢复的文件。

    拒绝恢复的条目：``.env``（备份本就不该含密钥；出现即视为篡改）、绝对路径、
    含 ``..`` 的越界路径。

    返回 ``{archive, target_dir, restored, skipped, bytes, files}``（dry_run 时为
    ``{dry_run: True, would_restore, files, target_dir, target_exists}``）。
    默认恢复到仓库根目录（``target_dir=None``）；因此不带 ``force`` 时默认
    会因仓库目录已存在而拒绝——恢复是破坏性动作，要求显式确认。
    """
    _require_confirmation("恢复备份", dry_run, confirm)
    archive = os.path.abspath(archive)
    if not os.path.isfile(archive):
        raise FileNotFoundError(f"备份文件不存在：{archive}")
    target = os.path.abspath(target_dir) if target_dir else REPO_ROOT

    with zipfile.ZipFile(archive) as zf:
        names = set(zf.namelist())
        if _MANIFEST_NAME not in names:
            raise ValueError(f"备份缺少 {_MANIFEST_NAME}，拒绝恢复：{archive}")
        try:
            manifest = json.loads(zf.read(_MANIFEST_NAME).decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise ValueError(f"manifest.json 无法解析，拒绝恢复：{exc}")
        entries = manifest.get("files")
        if not isinstance(entries, list) or not entries:
            raise ValueError("manifest.json 缺少文件清单，拒绝恢复")

        # 第一遍：只校验，不写盘
        preserved: List[Tuple[str, str]] = []  # (安全相对路径, zip 内路径)
        for entry in entries:
            arcname = str((entry or {}).get("path") or "")
            expect_sha = (entry or {}).get("sha256")
            expect_size = (entry or {}).get("size")
            if not arcname:
                raise ValueError("manifest.json 存在缺少 path 的条目，拒绝恢复")
            if _basename(arcname).lower() == ".env":
                raise ValueError("备份中包含 .env，拒绝恢复（备份不应携带密钥文件）")
            if arcname not in names:
                raise ValueError(f"备份缺少清单中的文件：{arcname}")
            got_sha, got_size = _zip_entry_sha(zf, arcname)
            if expect_sha and got_sha != expect_sha:
                raise ValueError(f"备份校验失败：{arcname} 的 sha256 与 manifest 不一致")
            if expect_size is not None and int(expect_size) != got_size:
                raise ValueError(
                    f"备份校验失败：{arcname} 的大小 {got_size} 与 manifest 记录 {expect_size} 不一致")
            preserved.append((_safe_relpath(arcname), arcname))

        if dry_run:
            return {
                "dry_run": True,
                "archive": archive,
                "target_dir": target,
                "would_restore": len(preserved),
                "files": [rel.replace(os.sep, "/") for rel, _arc in preserved],
                "target_exists": os.path.exists(target),
                "requires_force": os.path.exists(target) and not force,
            }

        # 目标目录检查放在校验之后：先证明备份可信，再判断能否落盘
        if os.path.exists(target) and not force:
            raise FileExistsError(
                f"目标目录已存在，拒绝恢复（确认覆盖请加 force/--force）：{target}")

        # 第二遍：流式解包（边写边再校验一次 sha256）
        restored = 0
        written: List[str] = []
        total_bytes = 0
        for rel_path, arcname in preserved:
            dest = os.path.join(target, rel_path)
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            h = hashlib.sha256()
            with zf.open(arcname) as src, open(dest, "wb") as dst:
                for chunk in iter(lambda: src.read(1024 * 1024), b""):
                    h.update(chunk)
                    dst.write(chunk)
                    total_bytes += len(chunk)
            expect = next(e["sha256"] for e in entries if e.get("path") == arcname)
            if expect and h.hexdigest() != expect:
                _remove_quietly(dest)
                raise ValueError(f"备份校验失败：{arcname} 写出后 sha256 不一致")
            restored += 1
            written.append(rel_path.replace(os.sep, "/"))

    return {
        "archive": archive,
        "target_dir": target,
        "restored": restored,
        "skipped": max(len(manifest.get("files") or []) - restored, 0),
        "bytes": total_bytes,
        "files": written,
        "manifest": manifest,
    }
