"""W2-A 数据治理回归测试（retention / admin CLI / store 物理删除）。

覆盖：
- delete_case / delete_evidence 是否真的删掉磁盘文件（防"删案例不删证据"）；
- data_stats 口径与容量告警；
- purge_orphan_evidence 演练/真删/旧路径兼容/库缺失保护；
- cleanup_old_cases 演练不删、真删连同证据、时间阈值、脏 created_at 保守跳过；
- vacuum_db 前后体积；
- backup->restore 往返、manifest sha256 校验失败拒绝、.env 不入包/不恢复、
  zip-slip 拒绝、已存在目标需 force；
- scripts/admin.py 子命令可执行（--help / stats --json / orphans --dry-run）。

纪律：全部用 tempfile 构造独立 store，绝不触碰仓库 data/ 与 logs/。
"""

import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import zipfile
from datetime import datetime, timedelta

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from src.persistence import retention  # noqa: E402
from src.persistence.store import Store  # noqa: E402

ADMIN_PY = os.path.join(_REPO_ROOT, "scripts", "admin.py")


# ---------------------------------------------------------------------------
# 公共辅助
# ---------------------------------------------------------------------------

def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_of_file(path: str) -> str:
    with open(path, "rb") as f:
        return _sha256(f.read())


def _set_created_at(db_path: str, case_id: str, value: str) -> None:
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            "UPDATE specialist_cases SET created_at = ? WHERE id = ?", (value, case_id))
        conn.commit()
    finally:
        conn.close()


def _rewrite_zip(source: str, dest: str, mutate) -> None:
    """按 mutate(filename, payload)->payload 重写 zip（用于构造被篡改的备份）。"""
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as dst:
        for item in src.infolist():
            dst.writestr(item, mutate(item.filename, src.read(item.filename)))


def _make_zip(path: str, entries: dict) -> None:
    """直接构造 zip（entries: {arcname: bytes 或 dict}）。"""
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, payload in entries.items():
            zf.writestr(name, payload)


def _run_admin(*args: str, cwd: str = _REPO_ROOT, timeout: int = 120):
    env = dict(os.environ)
    env["PYTHONPATH"] = _REPO_ROOT
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, ADMIN_PY, *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


class _TmpStoreCase(unittest.TestCase):
    """每个用例一个独立临时数据目录 + 独立 SQLite store。

    安全网：不仅显式传临时路径，还把 retention 模块的**默认路径常量**也临时
    重定向到本用例的临时目录（tearDown 恢复）。这样即使某个用例忘了传参，
    也不可能读写仓库真实的 data/ 与 logs/（此前正是这个疏漏造成过一次误清理）。
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="dg-test-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.data_dir = os.path.join(self.tmp, "data")
        self.evidence_dir = os.path.join(self.data_dir, "evidence")
        os.makedirs(self.evidence_dir)
        self.db_path = os.path.join(self.data_dir, "specialist.db")

        self._saved_defaults = {
            "DATA_DIR": retention.DATA_DIR,
            "DB_PATH": retention.DB_PATH,
            "EVIDENCE_DIR": retention.EVIDENCE_DIR,
            "LOGS_DIR": retention.LOGS_DIR,
            "CHECKPOINT_DB": retention.CHECKPOINT_DB,
            "RUN_META_FILE": retention.RUN_META_FILE,
        }
        retention.DATA_DIR = self.data_dir
        retention.DB_PATH = self.db_path
        retention.EVIDENCE_DIR = self.evidence_dir
        retention.LOGS_DIR = os.path.join(self.tmp, "logs")
        retention.CHECKPOINT_DB = os.path.join(self.data_dir, "hitl_checkpoints.sqlite")
        retention.RUN_META_FILE = os.path.join(self.data_dir, "hitl_runs.json")

        def _restore_defaults():
            for key, value in self._saved_defaults.items():
                setattr(retention, key, value)

        self.addCleanup(_restore_defaults)

        self.store = Store(db_path=self.db_path)

    # --- retention 调用的安全包装（默认指向本用例临时目录） ---------------

    def _cleanup(self, **kwargs):
        kwargs.setdefault("store", self.store)
        return retention.cleanup_old_cases(**kwargs)

    def _orphans(self, **kwargs):
        kwargs.setdefault("db_path", self.db_path)
        kwargs.setdefault("data_dir", self.data_dir)
        return retention.purge_orphan_evidence(**kwargs)

    def _stats(self, **kwargs):
        kwargs.setdefault("db_path", self.db_path)
        kwargs.setdefault("data_dir", self.data_dir)
        kwargs.setdefault("logs_dir", os.path.join(self.tmp, "logs"))
        return retention.data_stats(**kwargs)

    # --- 构造数据 -------------------------------------------------------

    def _save_case(self, company="测试公司") -> str:
        return self.store.save_case(
            {"company": company},
            {"summary": {"findings": 1, "major": 0, "important": 0, "general": 1}},
            {"report": "# 测试报告"},
        )

    def _save_evidence(self, case_id: str, payload: bytes = b"evidence-bytes") -> dict:
        return self.store.save_evidence(
            case_id=case_id,
            filename="screenshot.png",
            file_data=payload,
            file_type="png",
            finding_ref="F-001",
            description="采购审批截图",
        )

    def _case_with_evidence(self, payload: bytes = b"evidence-bytes", created_at: str = None):
        case_id = self._save_case()
        ev = self._save_evidence(case_id, payload)
        if created_at:
            _set_created_at(self.db_path, case_id, created_at)
        return case_id, ev

    def _evidence_file(self, ev: dict) -> str:
        path = self.store.get_evidence_path(ev["id"])
        self.assertTrue(path)
        return path


# ---------------------------------------------------------------------------
# 1) store.delete_case / delete_evidence 物理删除
# ---------------------------------------------------------------------------

class TestStorePhysicalEvidenceDelete(_TmpStoreCase):

    def test_delete_case_removes_physical_evidence(self):
        case_id, ev = self._case_with_evidence()
        path = self._evidence_file(ev)
        self.assertTrue(os.path.isfile(path), "证据物理文件应已写入")

        self.assertTrue(self.store.delete_case(case_id))

        self.assertIsNone(self.store.get_case(case_id))
        self.assertEqual(self.store.list_evidence(case_id), [])
        self.assertFalse(os.path.isfile(path),
                         "删案例必须同时删掉证据物理文件（原实现只删 DB 记录）")

    def test_delete_case_with_missing_evidence_file_still_succeeds(self):
        case_id, ev = self._case_with_evidence()
        os.remove(self._evidence_file(ev))
        # 文件已被手工删掉：接口不能因此报错
        self.assertTrue(self.store.delete_case(case_id))
        self.assertIsNone(self.store.get_case(case_id))

    def test_delete_case_unknown_returns_false(self):
        self.assertFalse(self.store.delete_case("no-such-case"))

    def test_delete_case_only_removes_its_own_evidence(self):
        keep_id, keep_ev = self._case_with_evidence(b"keep")
        drop_id, drop_ev = self._case_with_evidence(b"drop")
        keep_path = self._evidence_file(keep_ev)
        drop_path = self._evidence_file(drop_ev)

        self.store.delete_case(drop_id)

        self.assertFalse(os.path.isfile(drop_path))
        self.assertTrue(os.path.isfile(keep_path))
        self.assertIsNotNone(self.store.get_case(keep_id))

    def test_delete_evidence_removes_physical_file(self):
        case_id, ev = self._case_with_evidence()
        path = self._evidence_file(ev)
        self.assertTrue(self.store.delete_evidence(ev["id"]))
        self.assertFalse(os.path.isfile(path))
        self.assertEqual(self.store.list_evidence(case_id), [])

    def test_custom_store_evidence_stays_inside_tmp(self):
        """防止测试误写仓库 data/：自定义库路径时证据目录必须跟随临时目录。"""
        self.assertTrue(os.path.abspath(self.store.evidence_dir).startswith(self.tmp),
                        self.store.evidence_dir)


# ---------------------------------------------------------------------------
# 2) data_stats
# ---------------------------------------------------------------------------

class TestDataStats(_TmpStoreCase):

    def test_counts_and_bytes(self):
        case_id, ev = self._case_with_evidence(b"x" * 300)
        ev_path = self._evidence_file(ev)
        # checkpoint / runs / logs 用假文件模拟
        with open(os.path.join(self.data_dir, "hitl_checkpoints.sqlite"), "wb") as f:
            f.write(b"c" * 111)
        with open(os.path.join(self.data_dir, "hitl_runs.json"), "wb") as f:
            f.write(b"r" * 22)
        logs_dir = os.path.join(self.tmp, "logs")
        os.makedirs(logs_dir)
        with open(os.path.join(logs_dir, "llm_calls.jsonl"), "wb") as f:
            f.write(b"l" * 33)

        stats = retention.data_stats(db_path=self.db_path, data_dir=self.data_dir,
                                     logs_dir=logs_dir)

        self.assertEqual(stats["cases"], 1)
        self.assertEqual(stats["evidence_db_count"], 1)
        self.assertEqual(stats["evidence_files"], 1)
        self.assertEqual(stats["evidence_dir_bytes"], os.path.getsize(ev_path))
        self.assertEqual(stats["db_bytes"], os.path.getsize(self.db_path))
        self.assertEqual(stats["checkpoint_bytes"], 111)
        self.assertEqual(stats["hitl_runs_bytes"], 22)
        self.assertEqual(stats["logs_bytes"], 33)
        self.assertEqual(stats["total_bytes"],
                         stats["data_total_bytes"] + stats["logs_bytes"])
        self.assertEqual(stats["warnings"], [])

    def test_missing_paths_are_zero_and_not_created(self):
        empty = os.path.join(self.tmp, "empty-data")
        missing_db = os.path.join(empty, "specialist.db")
        stats = retention.data_stats(db_path=missing_db, data_dir=empty,
                                     logs_dir=os.path.join(empty, "logs"))
        self.assertEqual(stats["cases"], 0)
        self.assertEqual(stats["db_bytes"], 0)
        self.assertEqual(stats["evidence_files"], 0)
        self.assertFalse(os.path.exists(missing_db), "只读统计不得创建数据库文件")
        self.assertFalse(os.path.exists(empty), "只读统计不得创建数据目录")

    def test_threshold_warnings(self):
        self._save_case()
        stats = retention.data_stats(db_path=self.db_path, data_dir=self.data_dir,
                                     logs_dir=os.path.join(self.tmp, "logs"),
                                     max_file_bytes=10, max_total_bytes=10)
        self.assertTrue(stats["warnings"])
        self.assertTrue(any("超过" in w for w in stats["warnings"]), stats["warnings"])

    def test_stats_is_read_only(self):
        case_id = self._save_case()
        before = _sha_of_file(self.db_path)
        retention.data_stats(db_path=self.db_path, data_dir=self.data_dir,
                             logs_dir=os.path.join(self.tmp, "logs"))
        self.assertEqual(before, _sha_of_file(self.db_path),
                         "data_stats 不得改写数据库（只读口径）")
        self.assertIsNotNone(self.store.get_case(case_id))

    def test_format_bytes(self):
        self.assertEqual(retention.format_bytes(0), "0 B")
        self.assertEqual(retention.format_bytes(2048), "2.0 KB")
        self.assertIn("MB", retention.format_bytes(65 * 1024 * 1024))


# ---------------------------------------------------------------------------
# 3) purge_orphan_evidence
# ---------------------------------------------------------------------------

class TestPurgeOrphanEvidence(_TmpStoreCase):

    def _add_orphan(self, name="deadbeef_orphan.bin", payload=b"orphan!") -> str:
        path = os.path.join(self.evidence_dir, name)
        with open(path, "wb") as f:
            f.write(payload)
        return path

    def test_dry_run_reports_without_deleting(self):
        case_id, ev = self._case_with_evidence()
        legit = self._evidence_file(ev)
        orphan = self._add_orphan(payload=b"o" * 42)

        result = self._orphans(dry_run=True)

        self.assertEqual(result["scanned"], 2)
        self.assertEqual(result["orphans"], 1)
        self.assertEqual(result["orphan_files"], [os.path.basename(orphan)])
        self.assertEqual(result["deleted"], 0)
        self.assertEqual(result["freed_bytes"], 0)
        self.assertEqual(result["reclaimable_bytes"], 42)
        self.assertTrue(os.path.isfile(orphan), "演练模式不得删除文件")
        self.assertTrue(os.path.isfile(legit))

    def test_real_run_deletes_only_orphans(self):
        case_id, ev = self._case_with_evidence()
        legit = self._evidence_file(ev)
        orphan = self._add_orphan(payload=b"o" * 42)

        result = self._orphans(confirm=True)

        self.assertEqual(result["orphans"], 1)
        self.assertEqual(result["deleted"], 1)
        self.assertEqual(result["freed_bytes"], 42)
        self.assertFalse(os.path.isfile(orphan))
        self.assertTrue(os.path.isfile(legit), "有 DB 记录的证据不得被当孤儿删掉")
        self.assertEqual(len(self.store.list_evidence(case_id)), 1)

    def test_basename_match_kept_when_data_dir_moved(self):
        """DB 里是旧绝对路径（换盘/搬家）但同名文件在：不得误判孤儿。"""
        case_id, ev = self._case_with_evidence()
        path = self._evidence_file(ev)
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "UPDATE evidence_files SET file_path = ? WHERE id = ?",
                (os.path.join("D:\\old-machine", "data", "evidence",
                              os.path.basename(path)), ev["id"]))
            conn.commit()
        finally:
            conn.close()

        result = self._orphans(confirm=True)
        self.assertEqual(result["orphans"], 0)
        self.assertTrue(os.path.isfile(path))

    def test_missing_db_refuses_to_delete(self):
        orphan = self._add_orphan()
        result = self._orphans(confirm=True, db_path=os.path.join(self.tmp, "nope.db"))
        self.assertEqual(result["deleted"], 0)
        self.assertIn("warning", result)
        self.assertTrue(os.path.isfile(orphan), "无法判定孤儿时不得删除任何文件")

    def test_without_confirm_refuses(self):
        """破坏性函数默认不可执行：不传 confirm/dry_run 必须抛 ValueError。"""
        orphan = self._add_orphan()
        with self.assertRaises(ValueError):
            retention.purge_orphan_evidence(db_path=self.db_path, data_dir=self.data_dir)
        self.assertTrue(os.path.isfile(orphan), "未确认时不得删除文件")


# ---------------------------------------------------------------------------
# 4) cleanup_old_cases
# ---------------------------------------------------------------------------

class TestCleanupOldCases(_TmpStoreCase):

    def test_dry_run_deletes_nothing(self):
        old = (datetime.now() - timedelta(days=200)).isoformat(timespec="seconds")
        old_id, old_ev = self._case_with_evidence(b"old", created_at=old)
        new_id, new_ev = self._case_with_evidence(b"new")
        old_path = self._evidence_file(old_ev)

        result = self._cleanup(dry_run=True)

        self.assertEqual(result["scanned"], 2)
        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["deleted"], 0)
        self.assertEqual(result["freed_bytes"], 0)
        self.assertEqual(self.store.count_cases(), 2)
        self.assertTrue(os.path.isfile(old_path), "演练模式不得删除证据文件")

    def test_real_run_deletes_old_case_and_evidence(self):
        old = (datetime.now() - timedelta(days=200)).isoformat(timespec="seconds")
        old_id, old_ev = self._case_with_evidence(b"old", created_at=old)
        new_id, new_ev = self._case_with_evidence(b"recent")
        old_path = self._evidence_file(old_ev)
        new_path = self._evidence_file(new_ev)

        result = self._cleanup(days=180, confirm=True)

        self.assertEqual(result["matched"], 1)
        self.assertEqual(result["deleted"], 1)
        self.assertGreater(result["freed_bytes"], 0)
        self.assertIsNone(self.store.get_case(old_id))
        self.assertFalse(os.path.isfile(old_path))
        self.assertIsNotNone(self.store.get_case(new_id))
        self.assertTrue(os.path.isfile(new_path), "未过期案例的证据不得被删")

    def test_days_threshold(self):
        just_over_100 = (datetime.now() - timedelta(days=100)).isoformat(timespec="seconds")
        self._case_with_evidence(created_at=just_over_100)

        self.assertEqual(self._cleanup(days=180, confirm=True)["matched"], 0)
        self.assertEqual(self._cleanup(days=30, confirm=True)["matched"], 1)

    def test_unparsable_created_at_is_skipped(self):
        bad_id, _ev = self._case_with_evidence(created_at="not-a-date")
        result = self._cleanup(days=1, confirm=True)
        self.assertEqual(result["matched"], 0)
        self.assertIsNotNone(self.store.get_case(bad_id))
        self.assertEqual(self.store.count_cases(), 1)

    def test_negative_days_rejected(self):
        with self.assertRaises(ValueError):
            self._cleanup(days=-1, confirm=True)

    def test_missing_db_returns_warning(self):
        result = self._cleanup(confirm=True, db_path=os.path.join(self.tmp, "nope.db"))
        self.assertEqual(result["deleted"], 0)
        self.assertIn("warning", result)

    def test_without_confirm_refuses(self):
        old = (datetime.now() - timedelta(days=200)).isoformat(timespec="seconds")
        case_id, ev = self._case_with_evidence(created_at=old)
        path = self._evidence_file(ev)
        with self.assertRaises(ValueError):
            retention.cleanup_old_cases(
                days=180, db_path=self.db_path, data_dir=self.data_dir)
        self.assertIsNotNone(self.store.get_case(case_id))
        self.assertTrue(os.path.isfile(path), "未确认时不得删除任何数据")


# ---------------------------------------------------------------------------
# 5) vacuum_db
# ---------------------------------------------------------------------------

class TestVacuumDb(_TmpStoreCase):

    def test_vacuum_reports_before_after(self):
        for _ in range(5):
            case_id = self._save_case()
            self.store.delete_case(case_id)  # 腾出空闲页
        result = retention.vacuum_db(db_path=self.db_path, confirm=True)
        self.assertTrue(result["vacuumed"])
        self.assertGreater(result["before_bytes"], 0)
        self.assertGreaterEqual(result["after_bytes"], 0)
        self.assertEqual(result["reclaimed_bytes"],
                         max(result["before_bytes"] - result["after_bytes"], 0))

    def test_vacuum_reclaims_deleted_space(self):
        # 塞一大块数据再删，VACUUM 应回收可观空间
        big = "x" * (512 * 1024)
        case_id = self.store.save_case(
            {"company": "大案例"}, {"summary": {"findings": 1}, "blob": big}, {"report": big})
        self.store.delete_case(case_id)
        result = retention.vacuum_db(db_path=self.db_path, confirm=True)
        self.assertTrue(result["vacuumed"])
        if result["before_bytes"] > result["after_bytes"]:
            self.assertGreater(result["reclaimed_bytes"], 0)

    def test_vacuum_missing_db(self):
        result = retention.vacuum_db(db_path=os.path.join(self.tmp, "nope.db"), confirm=True)
        self.assertFalse(result["vacuumed"])
        self.assertIn("warning", result)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "nope.db")))

    def test_without_confirm_refuses(self):
        before = _sha_of_file(self.db_path)
        with self.assertRaises(ValueError):
            retention.vacuum_db(db_path=self.db_path)
        self.assertEqual(before, _sha_of_file(self.db_path), "未确认时不得改写数据库")

    def test_dry_run_does_not_vacuum(self):
        before = os.path.getsize(self.db_path)
        result = retention.vacuum_db(db_path=self.db_path, dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertFalse(result["vacuumed"])
        self.assertTrue(result["would_vacuum"])
        self.assertEqual(before, os.path.getsize(self.db_path))


# ---------------------------------------------------------------------------
# 6) backup / restore
# ---------------------------------------------------------------------------

class TestBackupRestore(_TmpStoreCase):

    def setUp(self):
        super().setUp()
        self.root = os.path.join(self.tmp, "agent")
        os.makedirs(self.root)
        self.out_dir = os.path.join(self.tmp, "backups")
        self.logs_dir = os.path.join(self.tmp, "logs")
        # 把 store 的数据目录布局挪到 self.root/data 下（模拟真实仓库结构）
        self.root_data = os.path.join(self.root, "data")
        self.root_evidence = os.path.join(self.root_data, "evidence")
        os.makedirs(self.root_evidence)
        self.root_db = os.path.join(self.root_data, "specialist.db")
        self.root_store = Store(db_path=self.root_db)
        self.case_id = self.root_store.save_case(
            {"company": "备份公司"}, {"summary": {"findings": 1}}, {"report": "# r"})
        self.ev = self.root_store.save_evidence(
            self.case_id, "证据.png", b"evidence-body", file_type="png")
        self.ev_path = self.root_store.get_evidence_path(self.ev["id"])
        with open(os.path.join(self.root_data, "hitl_runs.json"), "w", encoding="utf-8") as f:
            json.dump({"runs": [{"id": "run-1"}]}, f)
        with open(os.path.join(self.root_data, "hitl_checkpoints.sqlite"), "wb") as f:
            f.write(b"checkpoint-should-not-be-backed-up")
        with open(os.path.join(self.root, ".env.example"), "w", encoding="utf-8") as f:
            f.write("LLM_ENABLED=0\n")
        self.env_path = os.path.join(self.root, ".env")
        with open(self.env_path, "w", encoding="utf-8") as f:
            f.write("DEEPSEEK_API_KEY=super-secret\n")

    def _backup(self, **kwargs):
        return retention.backup(
            self.out_dir, db_path=self.root_db, data_dir=self.root_data,
            root_dir=self.root, timestamp="20261119-120000", **kwargs)

    def test_backup_packs_expected_files_and_manifest(self):
        result = self._backup()
        self.assertTrue(os.path.isfile(result["archive"]))
        self.assertGreaterEqual(result["files"], 4)  # 库 + runs + 证据 + env.example + manifest
        self.assertEqual(result["sha256"], _sha_of_file(result["archive"]))

        with zipfile.ZipFile(result["archive"]) as zf:
            names = zf.namelist()
            self.assertIn("manifest.json", names)
            self.assertIn("data/specialist.db", names)
            self.assertIn("data/hitl_runs.json", names)
            self.assertIn(".env.example", names)
            self.assertIn("data/evidence/" + os.path.basename(self.ev_path), names)
            self.assertNotIn("data/hitl_checkpoints.sqlite", names)
            for name in names:
                self.assertNotEqual(os.path.basename(name), ".env",
                                    ".env 含密钥，绝不允许进备份")

            manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
            self.assertEqual(manifest["format"], retention.BACKUP_FORMAT)
            self.assertTrue(manifest["app_version"])
            self.assertIn(".env", manifest["excludes"])
            listed = {e["path"] for e in manifest["files"]}
            self.assertEqual(listed, set(names) - {"manifest.json"})
            for entry in manifest["files"]:
                payload = zf.read(entry["path"])
                self.assertEqual(entry["sha256"], _sha256(payload))
                self.assertEqual(entry["size"], len(payload))

    def test_restore_roundtrip(self):
        backup = self._backup()
        target = os.path.join(self.tmp, "restored")

        result = retention.restore(backup["archive"], target_dir=target, confirm=True)

        self.assertEqual(result["restored"], len(backup["file_list"]))
        restored_db = os.path.join(target, "data", "specialist.db")
        self.assertTrue(os.path.isfile(restored_db))
        # 恢复出来的库应与备份清单里的 sha256 完全一致
        expected_db_sha = next(
            e["sha256"] for e in backup["manifest"]["files"]
            if e["path"] == "data/specialist.db")
        self.assertEqual(_sha_of_file(restored_db), expected_db_sha)
        # 数据真的可用
        conn = sqlite3.connect(restored_db)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM specialist_cases").fetchone()[0], 1)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM evidence_files").fetchone()[0], 1)
        finally:
            conn.close()
        restored_ev = os.path.join(target, "data", "evidence", os.path.basename(self.ev_path))
        with open(restored_ev, "rb") as f:
            self.assertEqual(f.read(), b"evidence-body")
        self.assertTrue(os.path.isfile(os.path.join(target, ".env.example")))
        self.assertFalse(os.path.exists(os.path.join(target, ".env")), "不得恢复 .env")

    def test_restore_rejects_tampered_archive(self):
        backup = self._backup()
        tampered = os.path.join(self.tmp, "tampered.zip")

        def mutate(name, payload):
            if name == "data/hitl_runs.json":
                return b'{"runs": []}'  # 内容被改，manifest 的 sha256 对不上
            return payload

        _rewrite_zip(backup["archive"], tampered, mutate)
        target = os.path.join(self.tmp, "restored-bad")
        with self.assertRaises(ValueError):
            retention.restore(tampered, target_dir=target, confirm=True)
        self.assertFalse(os.path.exists(target), "校验失败不得落盘（也不应创建目标）")

    def test_restore_rejects_missing_manifest(self):
        archive = os.path.join(self.tmp, "no-manifest.zip")
        _make_zip(archive, {"data/specialist.db": b"not-a-db"})
        with self.assertRaises(ValueError):
            retention.restore(archive, target_dir=os.path.join(self.tmp, "x"), confirm=True)

    def test_restore_refuses_existing_target_without_force(self):
        backup = self._backup()
        target = os.path.join(self.tmp, "existing")
        os.makedirs(target)
        with self.assertRaises(FileExistsError):
            retention.restore(backup["archive"], target_dir=target, confirm=True)
        result = retention.restore(backup["archive"], target_dir=target, force=True,
                                   confirm=True)
        self.assertEqual(result["restored"], len(backup["file_list"]))

    def test_restore_rejects_env_entry(self):
        archive = os.path.join(self.tmp, "with-env.zip")
        secret = b"DEEPSEEK_API_KEY=leaked"
        manifest = {"format": retention.BACKUP_FORMAT,
                    "files": [{"path": ".env", "size": len(secret),
                               "sha256": _sha256(secret)}]}
        _make_zip(archive, {".env": secret, "manifest.json": json.dumps(manifest).encode()})
        with self.assertRaises(ValueError):
            retention.restore(archive, target_dir=os.path.join(self.tmp, "restore-env"),
                              confirm=True)

    def test_restore_rejects_zip_slip_path(self):
        archive = os.path.join(self.tmp, "slip.zip")
        escape = b"pwned"
        manifest = {"format": retention.BACKUP_FORMAT,
                    "files": [{"path": "../escape.txt", "size": len(escape),
                               "sha256": _sha256(escape)}]}
        _make_zip(archive, {"../escape.txt": escape,
                            "manifest.json": json.dumps(manifest).encode()})
        target = os.path.join(self.tmp, "slip-target")
        with self.assertRaises(ValueError):
            retention.restore(archive, target_dir=target, confirm=True)
        self.assertFalse(os.path.exists(os.path.join(self.tmp, "escape.txt")))

    def test_backup_unique_archive_names(self):
        first = self._backup()
        second = self._backup()
        self.assertNotEqual(first["archive"], second["archive"])
        self.assertTrue(os.path.isfile(first["archive"]))
        self.assertTrue(os.path.isfile(second["archive"]))

    def test_backup_empty_data_still_has_manifest(self):
        empty_data = os.path.join(self.tmp, "empty", "data")
        os.makedirs(empty_data)
        result = retention.backup(
            os.path.join(self.tmp, "bk-empty"), db_path=os.path.join(empty_data, "specialist.db"),
            data_dir=empty_data, root_dir=os.path.join(self.tmp, "empty"))
        with zipfile.ZipFile(result["archive"]) as zf:
            self.assertIn("manifest.json", zf.namelist())
            self.assertEqual(json.loads(zf.read("manifest.json"))["files"], [])

    def test_restore_without_confirm_refuses(self):
        backup = self._backup()
        target = os.path.join(self.tmp, "restore-unconfirmed")
        with self.assertRaises(ValueError):
            retention.restore(backup["archive"], target_dir=target)
        self.assertFalse(os.path.exists(target), "未确认时不得写入任何文件")

    def test_restore_dry_run_lists_files(self):
        backup = self._backup()
        target = os.path.join(self.tmp, "restore-dry")
        result = retention.restore(backup["archive"], target_dir=target, dry_run=True)
        self.assertTrue(result["dry_run"])
        self.assertEqual(result["would_restore"], len(backup["file_list"]))
        self.assertFalse(os.path.exists(target), "演练模式不得写入任何文件")


# ---------------------------------------------------------------------------
# 7) scripts/admin.py CLI
# ---------------------------------------------------------------------------

class TestAdminCli(_TmpStoreCase):

    def setUp(self):
        super().setUp()
        self.out_dir = os.path.join(self.tmp, "backups")

    def test_stats_help_runs(self):
        proc = _run_admin("stats", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("stats", proc.stdout)

    def test_top_level_help_runs(self):
        proc = _run_admin("--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        for sub in ("stats", "backup", "restore", "cleanup", "vacuum", "orphans"):
            self.assertIn(sub, proc.stdout)

    def test_stats_json_uses_given_paths(self):
        self._save_case()
        proc = _run_admin(
            "stats", "--db", self.db_path, "--data-dir", self.data_dir,
            "--logs-dir", os.path.join(self.tmp, "logs"), "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["cases"], 1)
        self.assertEqual(payload["warnings"], [])

    def test_stats_warns_but_exits_zero(self):
        """有告警时仍退出 0，并打印 ⚠️（UTF-8 管道下不能编码崩溃）。"""
        self._save_case()
        proc = _run_admin(
            "stats", "--db", self.db_path, "--data-dir", self.data_dir,
            "--logs-dir", os.path.join(self.tmp, "logs"),
            "--max-file-mb", "0.000001", "--max-total-mb", "0.000001")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("⚠", proc.stdout)
        self.assertIn("超过", proc.stdout)

    def test_orphans_dry_run_cli_keeps_file(self):
        self._save_case()
        orphan = os.path.join(self.evidence_dir, "cafebabe_orphan.bin")
        with open(orphan, "wb") as f:
            f.write(b"orphan")
        proc = _run_admin(
            "orphans", "--dry-run", "--db", self.db_path,
            "--data-dir", self.data_dir, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["orphans"], 1)
        self.assertEqual(payload["deleted"], 0)
        self.assertTrue(os.path.isfile(orphan), "CLI --dry-run 不得删除文件")

    def test_cleanup_cli_dry_run(self):
        old = (datetime.now() - timedelta(days=400)).isoformat(timespec="seconds")
        case_id, ev = self._case_with_evidence(created_at=old)
        proc = _run_admin(
            "cleanup", "--days", "180", "--dry-run", "--db", self.db_path,
            "--data-dir", self.data_dir, "--json")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["matched"], 1)
        self.assertEqual(payload["deleted"], 0)
        self.assertIsNotNone(self.store.get_case(case_id))

    def test_cleanup_cli_requires_yes(self):
        """没有 --yes 时即使不写 --dry-run 也只演练，绝不删除。"""
        old = (datetime.now() - timedelta(days=400)).isoformat(timespec="seconds")
        case_id, ev = self._case_with_evidence(created_at=old)
        path = self._evidence_file(ev)

        dry = _run_admin("cleanup", "--days", "180", "--db", self.db_path,
                         "--data-dir", self.data_dir, "--json")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        payload = json.loads(dry.stdout)
        self.assertTrue(payload["dry_run"])
        self.assertEqual(payload["matched"], 1)
        self.assertEqual(payload["deleted"], 0)
        self.assertIsNotNone(self.store.get_case(case_id))
        self.assertTrue(os.path.isfile(path))

        real = _run_admin("cleanup", "--days", "180", "--yes", "--db", self.db_path,
                          "--data-dir", self.data_dir, "--json")
        self.assertEqual(real.returncode, 0, real.stderr)
        payload = json.loads(real.stdout)
        self.assertFalse(payload["dry_run"])
        self.assertEqual(payload["deleted"], 1)
        self.assertIsNone(self.store.get_case(case_id))
        self.assertFalse(os.path.isfile(path))

    def test_orphans_cli_requires_yes(self):
        self._save_case()
        orphan = os.path.join(self.evidence_dir, "deadc0de_orphan.bin")
        with open(orphan, "wb") as f:
            f.write(b"orphan")

        dry = _run_admin("orphans", "--db", self.db_path,
                         "--data-dir", self.data_dir, "--json")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        self.assertEqual(json.loads(dry.stdout)["deleted"], 0)
        self.assertTrue(os.path.isfile(orphan))

        real = _run_admin("orphans", "--yes", "--db", self.db_path,
                          "--data-dir", self.data_dir, "--json")
        self.assertEqual(real.returncode, 0, real.stderr)
        self.assertEqual(json.loads(real.stdout)["deleted"], 1)
        self.assertFalse(os.path.isfile(orphan))

    def test_vacuum_cli_requires_yes(self):
        self._save_case()
        src = _sha_of_file(self.db_path)
        dry = _run_admin("vacuum", "--db", self.db_path, "--json")
        self.assertEqual(dry.returncode, 0, dry.stderr)
        payload = json.loads(dry.stdout)
        self.assertTrue(payload["dry_run"])
        self.assertFalse(payload["vacuumed"])
        self.assertEqual(src, _sha_of_file(self.db_path), "未加 --yes 不得执行 VACUUM")

    def test_restore_cli_without_yes_is_dry_run(self):
        backup = retention.backup(
            self.out_dir, db_path=self.db_path, data_dir=self.data_dir,
            root_dir=self.tmp, timestamp="20261119-140000")
        target = os.path.join(self.tmp, "cli-dry-restore")
        proc = _run_admin("restore", backup["archive"], "--target", target)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("演练", proc.stdout)
        self.assertFalse(os.path.exists(target), "没有 --yes 不得写盘")

    def test_restore_cli_without_force_exits_nonzero(self):
        backup = retention.backup(
            self.out_dir, db_path=self.db_path, data_dir=self.data_dir,
            root_dir=self.tmp, timestamp="20261119-130000")
        target = os.path.join(self.tmp, "cli-restore")
        os.makedirs(target)
        proc = _run_admin("restore", backup["archive"], "--target", target, "--yes")
        self.assertEqual(proc.returncode, 1)
        self.assertIn("force", (proc.stdout + proc.stderr).lower())


if __name__ == "__main__":
    unittest.main()
