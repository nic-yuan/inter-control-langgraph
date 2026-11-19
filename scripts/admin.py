"""数据治理运维 CLI（W2-A）—— 统计 / 备份 / 恢复 / 清理 / 压库 / 孤儿证据。

用法::

    # 仓库根目录下（Linux/macOS 或 PowerShell）
    $env:PYTHONPATH="."; python scripts/admin.py stats
    python scripts/admin.py stats --json

    python scripts/admin.py backup --out D:\\backups
    # 恢复：先演练（只校验 manifest + 列文件），确认后加 --yes；
    # 恢复到已存在目录还需 --force（默认目标是仓库根目录）
    python scripts/admin.py restore D:\\backups\\specialist-backup-20261119-150000.zip --target D:\\restore-verify
    python scripts/admin.py restore D:\\backups\\specialist-backup-20261119-150000.zip --target D:\\restore-verify --yes
    python scripts/admin.py restore D:\\backups\\specialist-backup-20261119-150000.zip --target . --force --yes

    # 破坏性操作：不加 --yes 只演练，不会删除任何东西
    python scripts/admin.py cleanup --days 180
    python scripts/admin.py cleanup --days 180 --yes
    python scripts/admin.py orphans --yes
    python scripts/admin.py vacuum --yes

约定：
- 所有子命令都支持 ``--db`` / ``--data-dir`` 覆盖默认路径（默认 agent/data）。
- **破坏性子命令必须加 ``--yes`` 才真正执行**（restore / cleanup / vacuum /
  orphans）；不加 ``--yes`` 时一律只做演练（只打印"将删除/将恢复 N 项"），
  显式 ``--dry-run`` 同样是演练。这是 2026-11-19 误清理事故后的硬性防护。
- ``stats`` 发现容量告警时仍以退出码 0 结束，但会打印 ``⚠️`` 开头的提示行；
  退出码非 0 只代表命令本身失败（路径错误、备份校验失败等）。
- 中文输出：stdout 被重定向（管道/CI）时统一改 UTF-8，避免 Windows 控制台
  gbk 编码遇到 ``⚠️`` 直接抛 UnicodeEncodeError；无法编码时降级为 ``!!``。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import unicodedata

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from src.persistence import retention  # noqa: E402


# ---------------------------------------------------------------------------
# 输出辅助
# ---------------------------------------------------------------------------

def _setup_io() -> None:
    """管道/CI 场景把 stdout/stderr 统一成 UTF-8，避免中文与 ⚠️ 编码崩溃。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if not stream.isatty():
                stream.reconfigure(encoding="utf-8", errors="replace")
            else:
                stream.reconfigure(errors="replace")
        except (AttributeError, OSError, ValueError):
            pass


def _warn_icon() -> str:
    """返回当前 stdout 能编码的告警符号（UTF-8 下就是 ⚠️）。"""
    enc = getattr(sys.stdout, "encoding", None) or "utf-8"
    for icon in ("⚠️", "⚠", "!!"):
        try:
            icon.encode(enc)
            return icon
        except (UnicodeEncodeError, LookupError):
            continue
    return "!!"


def _emit_json(payload) -> None:
    print(json.dumps(payload, ensure_ascii=False, indent=2, default=str))


def _display_width(text: str) -> int:
    """按终端显示宽度计数（中文/全角算 2 列），保证中文标签对齐。"""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in str(text))


def _row(label: str, value: str) -> None:
    pad = max(0, 20 - _display_width(label))
    print(f"{label}{' ' * pad}: {value}")


def _destructive_mode(args) -> tuple:
    """返回 (dry_run, confirm)：破坏性子命令只有 ``--yes`` 才真执行。

    规则：
      - 显式 ``--dry-run``          -> 只读演练（无论有没有 --yes）
      - 没有 ``--yes``              -> 只读演练
      - ``--yes`` 且无 ``--dry-run`` -> 真执行（confirm=True）
    """
    has_yes = bool(getattr(args, "yes", False))
    wants_dry = bool(getattr(args, "dry_run", False))
    dry_run = wants_dry or not has_yes
    confirm = has_yes and not wants_dry
    return dry_run, confirm


def _dry_tag(args) -> str:
    if getattr(args, "dry_run", False):
        return "（--dry-run 演练：不改动任何数据）"
    if not getattr(args, "yes", False):
        return "（未加 --yes：仅演练，不改动任何数据）"
    return ""


def _dry_hint(args, action: str) -> str:
    if getattr(args, "dry_run", False):
        return f"\n演练结束：未{action}。确认无误后去掉 --dry-run 并加 --yes 再执行。"
    return f"\n未加 --yes：仅演练，未{action}。确认无误后加 --yes 再执行。"


# ---------------------------------------------------------------------------
# 子命令实现
# ---------------------------------------------------------------------------

def cmd_stats(args) -> int:
    overrides = {}
    if getattr(args, "max_file_mb", None) is not None:
        overrides["max_file_bytes"] = int(args.max_file_mb * 1024 * 1024)
    if getattr(args, "max_total_mb", None) is not None:
        overrides["max_total_bytes"] = int(args.max_total_mb * 1024 * 1024)
    result = retention.data_stats(
        db_path=args.db, data_dir=args.data_dir, logs_dir=args.logs_dir, **overrides)
    if args.json:
        _emit_json(result)
        return 0

    print("== 数据容量统计 ==")
    _row("数据目录", result["data_dir"])
    _row("案例数", str(result["cases"]))
    _row("证据记录 / 文件",
         f"{result['evidence_db_count']} 条 / {result['evidence_files']} 个文件")
    _row("证据占用", f"{retention.format_bytes(result['evidence_dir_bytes'])}"
                     f"（DB 申报 {retention.format_bytes(result['evidence_db_bytes'])}）")
    _row("SQLite 主库", f"{retention.format_bytes(result['db_bytes'])}  {result['db_path']}")
    _row("HITL checkpoint",
         f"{retention.format_bytes(result['checkpoint_bytes'])}  {result['checkpoint_path']}")
    _row("HITL 运行元数据",
         f"{retention.format_bytes(result['hitl_runs_bytes'])}  {result['runs_meta_path']}")
    _row("日志目录", f"{retention.format_bytes(result['logs_bytes'])}  {result['logs_dir']}")
    _row("数据合计（不含日志）", retention.format_bytes(result["data_total_bytes"]))
    _row("总占用", retention.format_bytes(result["total_bytes"]))

    warnings = result.get("warnings") or []
    if warnings:
        print(f"\n容量告警（阈值：单文件 {retention.format_bytes(retention.MAX_FILE_BYTES)}、"
              f"总量 {retention.format_bytes(retention.MAX_TOTAL_BYTES)}）：")
        for w in warnings:
            print(f"{_warn_icon()} {w}")
    else:
        print("\n容量正常，未触发告警。")
    return 0


def cmd_backup(args) -> int:
    result = retention.backup(
        args.out, db_path=args.db, data_dir=args.data_dir, root_dir=args.root_dir)
    if args.json:
        _emit_json(result)
        return 0
    print("== 备份完成 ==")
    _row("归档文件", result["archive"])
    _row("文件数", str(result["files"]))
    _row("打包前大小", retention.format_bytes(result["manifest"]["total_bytes"]))
    _row("归档大小", retention.format_bytes(result["bytes"]))
    _row("归档 sha256", result["sha256"])
    _row("不含", "、".join(result["manifest"].get("excludes", [])))
    print("\n包含文件：")
    for name in result["file_list"]:
        print(f"  - {name}")
    return 0


def cmd_restore(args) -> int:
    dry_run, confirm = _destructive_mode(args)
    result = retention.restore(
        args.archive, target_dir=args.target, force=args.force,
        dry_run=dry_run, confirm=confirm)
    if args.json:
        _emit_json(result)
        return 0
    if result.get("dry_run"):
        print("== 恢复演练（未写入任何文件）==")
        _row("归档文件", result["archive"])
        _row("恢复目标", result["target_dir"])
        _row("将恢复文件数", str(result["would_restore"]))
        if result.get("requires_force"):
            _row("注意", "目标目录已存在，真实恢复需同时加 --force")
        print("\n将写入：")
        for name in result["files"]:
            print(f"  - {name}")
        print(_dry_hint(args, "恢复任何文件"))
        return 0
    print("== 恢复完成 ==")
    _row("归档文件", result["archive"])
    _row("恢复目标", result["target_dir"])
    _row("已恢复文件", str(result["restored"]))
    _row("恢复字节", retention.format_bytes(result["bytes"]))
    print("\n已写入：")
    for name in result["files"]:
        print(f"  - {name}")
    return 0


def cmd_cleanup(args) -> int:
    dry_run, confirm = _destructive_mode(args)
    result = retention.cleanup_old_cases(
        days=args.days, dry_run=dry_run, confirm=confirm,
        db_path=args.db, data_dir=args.data_dir)
    if args.json:
        _emit_json(result)
        return 0
    print(f"== 过期案例清理{_dry_tag(args)} ==")
    _row("库文件", result["db_path"])
    _row("案例总数", str(result["scanned"]))
    _row("命中条件", f"created_at 早于 {result['cutoff']}（{args.days} 天）")
    _row("命中案例数", str(result["matched"]))
    _row("可释放证据", retention.format_bytes(result["reclaimable_bytes"]))
    if result.get("warning"):
        _row("提示", result["warning"])
    if dry_run:
        print(_dry_hint(args, "删除任何记录或文件"))
        if result["case_ids"]:
            print("将删除的案例：" + "、".join(result["case_ids"]))
    else:
        _row("已删除案例", str(result["deleted"]))
        _row("已释放", retention.format_bytes(result["freed_bytes"]))
    return 0


def cmd_vacuum(args) -> int:
    dry_run, confirm = _destructive_mode(args)
    result = retention.vacuum_db(args.db, dry_run=dry_run, confirm=confirm)
    if args.json:
        _emit_json(result)
        return 0
    print(f"== SQLite VACUUM{_dry_tag(args)} ==")
    _row("库文件", result["db_path"])
    _row("VACUUM 前", retention.format_bytes(result["before_bytes"]))
    if dry_run:
        _row("将执行", "是" if result.get("would_vacuum") else "否（库文件不存在）")
        if result.get("warning"):
            _row("提示", result["warning"])
        print(_dry_hint(args, "执行 VACUUM"))
        return 0
    _row("VACUUM 后", retention.format_bytes(result["after_bytes"]))
    _row("回收", retention.format_bytes(result["reclaimed_bytes"]))
    if result.get("warning"):
        _row("提示", result["warning"])
    if result.get("error"):
        _row("错误", result["error"])
    return 0


def cmd_orphans(args) -> int:
    dry_run, confirm = _destructive_mode(args)
    result = retention.purge_orphan_evidence(
        dry_run=dry_run, confirm=confirm,
        db_path=args.db, data_dir=args.data_dir)
    if args.json:
        _emit_json(result)
        return 0
    print(f"== 孤儿证据清理{_dry_tag(args)} ==")
    _row("证据目录", result["evidence_dir"])
    _row("扫描文件数", str(result["scanned"]))
    _row("孤儿文件数", str(result["orphans"]))
    _row("可释放", retention.format_bytes(result["reclaimable_bytes"]))
    if result.get("warning"):
        _row("提示", result["warning"])
    if result["orphan_files"]:
        print("\n孤儿文件（DB 无记录）：")
        for name in result["orphan_files"]:
            print(f"  - {name}")
    if result.get("missing_records"):
        _row("失效记录", f"{result['missing_records']} 条（有记录但文件已丢失，未删记录）")
    if dry_run:
        print(_dry_hint(args, "删除任何文件"))
    else:
        _row("已删除", f"{result['deleted']} 个")
        _row("已释放", retention.format_bytes(result["freed_bytes"]))
    return 0


# ---------------------------------------------------------------------------
# CLI 装配
# ---------------------------------------------------------------------------

def _add_common_paths(sp: argparse.ArgumentParser, *, data_dir: bool = True) -> None:
    sp.add_argument("--db", help="SQLite 主库路径（默认 data/specialist.db）")
    if data_dir:
        sp.add_argument("--data-dir", help="数据目录（默认 agent/data）")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="admin.py",
        description="内控智能体数据治理工具：统计 / 备份 / 恢复 / 过期清理 / 孤儿证据 / VACUUM",
    )
    sub = parser.add_subparsers(dest="command", metavar="<子命令>")

    sp = sub.add_parser("stats", help="查看案例/证据/库文件/日志容量与告警")
    _add_common_paths(sp)
    sp.add_argument("--logs-dir", help="日志目录（默认 agent/logs）")
    sp.add_argument("--max-file-mb", type=float, default=None,
                    help="覆盖单文件告警阈值（MB，默认 200）")
    sp.add_argument("--max-total-mb", type=float, default=None,
                    help="覆盖总量告警阈值（MB，默认 1024）")
    sp.add_argument("--json", action="store_true", help="以 JSON 输出（便于 CI/监控）")
    sp.set_defaults(func=cmd_stats)

    sp = sub.add_parser("backup", help="打包备份（zip + manifest sha256）")
    sp.add_argument("--out", required=True, help="备份输出目录（不存在会自动创建）")
    _add_common_paths(sp)
    sp.add_argument("--root-dir", help="仓库根目录（用于定位 .env.example，默认由数据目录推导）")
    sp.add_argument("--json", action="store_true", help="以 JSON 输出")
    sp.set_defaults(func=cmd_backup)

    sp = sub.add_parser("restore", help="校验 manifest 后从备份恢复（须 --yes 才写盘）")
    sp.add_argument("archive", help="backup 生成的 zip 路径")
    sp.add_argument("--target", help="恢复目标目录（默认仓库根目录；已存在需 --force）")
    sp.add_argument("--force", action="store_true", help="允许覆盖已存在的目标目录")
    sp.add_argument("--dry-run", action="store_true", help="只校验并列出将恢复的文件，不写盘")
    sp.add_argument("--yes", action="store_true", help="确认执行（不加则仅演练）")
    sp.add_argument("--json", action="store_true", help="以 JSON 输出")
    sp.set_defaults(func=cmd_restore)

    sp = sub.add_parser("cleanup", help="按 created_at 删除超过 N 天的案例及其证据文件（须 --yes）")
    sp.add_argument("--days", type=int, default=180, help="保留天数阈值（默认 180）")
    sp.add_argument("--dry-run", action="store_true", help="只报告，不删除")
    sp.add_argument("--yes", action="store_true", help="确认执行（不加则仅演练）")
    _add_common_paths(sp)
    sp.add_argument("--json", action="store_true", help="以 JSON 输出")
    sp.set_defaults(func=cmd_cleanup)

    sp = sub.add_parser("vacuum", help="对 SQLite 执行 VACUUM 并报告回收量（须 --yes）")
    sp.add_argument("--db", help="SQLite 主库路径（默认 data/specialist.db）")
    sp.add_argument("--dry-run", action="store_true", help="只报告库大小，不执行 VACUUM")
    sp.add_argument("--yes", action="store_true", help="确认执行（不加则仅演练）")
    sp.add_argument("--json", action="store_true", help="以 JSON 输出")
    sp.set_defaults(func=cmd_vacuum)

    sp = sub.add_parser("orphans", help="清理 DB 无记录但证据目录仍存在的文件（须 --yes）")
    sp.add_argument("--dry-run", action="store_true", help="只报告，不删除")
    sp.add_argument("--yes", action="store_true", help="确认执行（不加则仅演练）")
    _add_common_paths(sp)
    sp.add_argument("--json", action="store_true", help="以 JSON 输出")
    sp.set_defaults(func=cmd_orphans)

    return parser


def main(argv=None) -> int:
    _setup_io()
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help()
        return 2
    try:
        return args.func(args) or 0
    except (FileNotFoundError, FileExistsError, ValueError, KeyError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
