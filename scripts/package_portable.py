"""便携运行包构建脚本（W8-B）—— 把\"能跑起来所需\"的文件打成 zip + manifest。

为什么需要它
------------
客户现场通常拿不到 git、也说不清该拷哪些文件；直接把仓库目录整个打包又会把
``.env``（密钥）、``data/``（真实案例/证据）、``logs/``、``archives/``、
``reference_thesis/``、``.git`` 甚至 ``tests/`` 一起带出去 —— 既泄密又臃肿。

本脚本按**白名单**收集运行所需文件，逐文件计算 sha256 写入 ``manifest.json``，
并在 zip 内附 ``安装说明.txt``。安全红线：一旦发现会收集到 ``.env`` 文件，
**直接抛错终止**（绝不静默跳过），避免密钥进包。

用法::

    # 构建（默认输出到 dist/内控智能体便携包_v<版本>_<时间戳>.zip）
    python scripts/package_portable.py
    python scripts/package_portable.py --out D:\\交付\\portable.zip

    # 只校验（不写任何文件；校验白名单、安全红线、必带文件与体积）
    python scripts/package_portable.py --check --out D:\\交付\\portable.zip

口径
----
- **不打包 Python 运行时**：客户需自备 **Python 3.11+**（安装说明与 manifest 都会写明）。
- 输入目录可被覆盖（``build_portable(..., root=...)``，供测试模拟"伪造输入"）；
  命令行只面向仓库自身构建。
- 排除项见 ``EXCLUDES``；即使排除目录存在也不会被遍历收集。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import zipfile
from datetime import datetime
from typing import Any, Dict, List, Optional, Sequence, Tuple

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

MANIFEST_NAME = "manifest.json"
INSTALL_GUIDE_NAME = "安装说明.txt"
PACKAGE_FORMAT = "portable-package/1"
PYTHON_REQUIRES = ">=3.11"

# 白名单：运行所需的目录（递归收集，命中排除规则的跳过）
INCLUDE_DIRS: Tuple[str, ...] = ("src", "schemas", "scripts", "templates", "static")

# 白名单：根目录文件（必带）
ROOT_FILES: Tuple[str, ...] = (
    "requirements.txt",
    ".env.example",
    "README.md",
    "RUN.md",
    "使用说明.md",
    "DEPLOYMENT_GUIDE.md",
    "LICENSE",
)
# 可选文档：存在才带（没有不报错）
OPTIONAL_ROOT_FILES: Tuple[str, ...] = (
    "用户手册.md",
    "管理员手册.md",
    "FAQ.md",
    "验收单.md",
    "真实案例试跑记录.md",
    "报名材料.md",
    "部署说明.md",
    "THIRD_PARTY_NOTICES.md",
    "支持与数据保密说明.md",
)

# 排除规则（相对仓库根的通配语义，写进 manifest 供审计）
EXCLUDES: Tuple[str, ...] = (
    ".env",
    "data/**",
    "logs/**",
    "output/**",
    "archives/**",
    "reference_thesis/**",
    ".git/**",
    "tests/**",
    "__pycache__/**",
    "*.pyc",
    "*.pyo",
    ".pytest_cache/**",
    ".meoo/**",
    ".trae/**",
    ".workbuddy/**",
)

# 目录名级排除（os.walk 直接剪枝，连遍历都不进去）
_EXCLUDE_DIR_NAMES = frozenset({
    ".git", "data", "logs", "output", "archives", "reference_thesis", "tests",
    "档案",  # 项目档案：历史记录/参赛原件/参考文献，不进便携包
    "__pycache__", ".pytest_cache", ".meoo", ".trae", ".workbuddy", ".idea",
    ".vscode", "node_modules", ".venv", "venv",
})
# 文件级排除
_EXCLUDE_FILE_SUFFIXES = (".pyc", ".pyo")
_EXCLUDE_FILE_NAMES = frozenset({".DS_Store", "Thumbs.db"})
# 构建产物自身
_DEFAULT_OUT_DIRNAME = "dist"


# ---------------------------------------------------------------------------
# 基础工具
# ---------------------------------------------------------------------------

def _app_version() -> str:
    """打包版本 = 应用版本（src.config.APP_VERSION，唯一口径）。"""
    try:
        from src.config import APP_VERSION
        return str(APP_VERSION)
    except Exception:  # pragma: no cover - 仅极端环境（如 config 损坏）
        return "unknown"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _default_archive_name(version: str) -> str:
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    return f"内控智能体便携包_v{version}_{stamp}.zip"


def _resolve_archive_path(out_path: Optional[str], version: str) -> str:
    """--out 可以是 zip 文件路径，也可以是目录（目录时自动生成文件名）。"""
    name = _default_archive_name(version)
    if not out_path:
        return os.path.join(_REPO_ROOT, _DEFAULT_OUT_DIRNAME, name)
    out_path = os.path.abspath(out_path)
    if os.path.isdir(out_path) or out_path.endswith((os.sep, "/")):
        return os.path.join(out_path, name)
    if out_path.lower().endswith(".zip"):
        return out_path
    return os.path.join(out_path, name)


# ---------------------------------------------------------------------------
# 白名单收集
# ---------------------------------------------------------------------------

def _collect_files(root: str) -> List[Tuple[str, str]]:
    """返回 [(绝对路径, zip 内相对路径/ZIP 分隔符)]，按相对路径排序。

    只遍历白名单目录；排除目录在 ``os.walk`` 层剪枝（不进入），排除文件按名字/后缀跳过。
    """
    root = os.path.abspath(root)
    files: List[Tuple[str, str]] = []

    for dirname in INCLUDE_DIRS:
        base = os.path.join(root, dirname)
        if not os.path.isdir(base):
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            # 剪枝：排除目录与隐藏缓存目录
            dirnames[:] = sorted(
                d for d in dirnames
                if d not in _EXCLUDE_DIR_NAMES and not d.startswith("__pycache__"))
            for filename in sorted(filenames):
                if filename in _EXCLUDE_FILE_NAMES:
                    continue
                if filename.endswith(_EXCLUDE_FILE_SUFFIXES):
                    continue
                abs_path = os.path.join(dirpath, filename)
                if not os.path.isfile(abs_path):
                    continue
                rel = os.path.relpath(abs_path, root).replace(os.sep, "/")
                files.append((abs_path, rel))

    # 根目录白名单文件（必带缺失则报错，可选存在才带）
    for filename in ROOT_FILES:
        abs_path = os.path.join(root, filename)
        if not os.path.isfile(abs_path):
            raise FileNotFoundError(f"便携包缺少必带文件：{filename}（root={root}）")
        files.append((abs_path, filename))
    for filename in OPTIONAL_ROOT_FILES:
        abs_path = os.path.join(root, filename)
        if os.path.isfile(abs_path):
            files.append((abs_path, filename))

    files.sort(key=lambda item: item[1])
    return files


def _assert_no_secrets(files: Sequence[Tuple[str, str]]) -> None:
    """安全红线：一旦会收集到 .env（或 .env.* 私密文件）就直接抛错，绝不静默跳过。"""
    for _abs_path, rel in files:
        base = os.path.basename(rel)
        if rel == ".env" or base == ".env":
            raise RuntimeError(
                f"拒绝打包 .env（含密钥）：{rel}。请移出白名单目录或改用 .env.example。")
        if base.startswith(".env.") and base != ".env.example":
            raise RuntimeError(
                f"拒绝打包私密环境文件 {rel}（只允许 .env.example）。")


def _assert_paths_safe(files: Sequence[Tuple[str, str]]) -> None:
    """防目录穿越 / 绝对路径混入 zip。"""
    for _abs_path, rel in files:
        if rel.startswith("/") or rel.startswith("../") or "/../" in rel or "..\\" in rel:
            raise RuntimeError(f"非法打包路径（越界）：{rel}")


def _assert_required(files: Sequence[Tuple[str, str]]) -> None:
    rels = {rel for _abs, rel in files}
    for must in ("src/specialist_web.py", "requirements.txt", ".env.example"):
        if must not in rels:
            raise FileNotFoundError(f"便携包缺少运行必需文件：{must}")


# ---------------------------------------------------------------------------
# manifest / 安装说明
# ---------------------------------------------------------------------------

def _build_entries_and_manifest(files: Sequence[Tuple[str, str]], version: str
                                ) -> Tuple[List[Dict[str, Any]], Dict[str, Any], int]:
    entries: List[Dict[str, Any]] = []
    total = 0
    for abs_path, rel in files:
        data = open(abs_path, "rb").read()
        entries.append({
            "path": rel,
            "size": len(data),
            "sha256": _sha256_bytes(data),
        })
        total += len(data)
    manifest = {
        "format": PACKAGE_FORMAT,
        "name": "内控智能体便携运行包",
        "version": version,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "entrypoint": "python -m src.specialist_web",
        "python_requires": PYTHON_REQUIRES,
        "note": "本便携包不包含 Python 运行时；客户需自备 Python 3.11+ 并安装 requirements.txt。",
        "install_guide": INSTALL_GUIDE_NAME,
        "files": entries,
        "total_bytes": total,
        "excludes": list(EXCLUDES),
    }
    return entries, manifest, total


def _render_install_guide(version: str) -> str:
    return f"""内控智能体 —— 便携运行包 v{version}
================================================================
生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
入口：python -m src.specialist_web

【环境要求】
- 需要 Python 3.11 或更高版本（本包**不包含 Python 运行时**，请先自行安装并加入 PATH）。
- 依赖见 requirements.txt（全程离线可运行；外部大模型默认关闭，无需任何密钥）。

【安装步骤（Windows）】
1. 将本 zip 解压到任意目录（路径不要含特殊字符，建议短路径）。
2. 打开命令提示符，进入解压后的目录：
       cd /d <解压目录>
3. 创建并激活虚拟环境：
       python -m venv .venv
       .venv\\Scripts\\activate
4. 安装依赖：
       pip install -r requirements.txt
5. 复制配置文件模板（按需修改；不填也能离线运行）：
       copy .env.example .env
6. 启动：
       双击 scripts\\start_web.bat
       或  python -m src.specialist_web
7. 浏览器打开脚本提示的地址（默认 http://127.0.0.1:8501）。

【安装步骤（macOS / Linux）】
1. 解压：unzip 内控智能体便携包_*.zip -d agent && cd agent
2. python3 -m venv .venv && source .venv/bin/activate
3. pip install -r requirements.txt
4. cp .env.example .env   # 可选
5. bash scripts/start.sh

【首次运行会发生什么】
- 程序会在当前目录自动创建 data/（案例与证据）与 logs/（调用审计日志）；
  这些是本机运行数据，不在安装包内，也不会回传。
- 外部模型默认关闭（LLM_ENABLED=0）；不配置密钥也能完成确定性内控检查。

【安全提示】
- 安装包**不含** .env / data / logs / output / archives / .git / tests；
  若发现包内出现 .env，请立即停止使用并联系交付方。
- 本包所有文件及 sha256 见 manifest.json，可用 `python scripts/package_portable.py --check`
  在交付前复核白名单与体积。

【常见问题】
- 提示 python 不是内部命令：安装 Python 3.11+ 并勾选 “Add Python to PATH”。
- pip 安装失败：检查网络/内网镜像；依赖均在 requirements.txt 中列出（无 GPU 依赖）。
- 端口被占用：设置环境变量 PORT=其他端口后重新启动。
"""


# ---------------------------------------------------------------------------
# 公开接口
# ---------------------------------------------------------------------------

def check_package(root: Optional[str] = None) -> Dict[str, Any]:
    """只校验不写盘：白名单收集、安全红线、必带文件、体积。

    Returns:
        ``{"check": True, "archive": None, "files", "bytes", "sha256": None, "version"}``
    """
    return build_portable(None, root=root, check=True)


def build_portable(out_path: Optional[str] = None, *, root: Optional[str] = None,
                   check: bool = False) -> Dict[str, Any]:
    """构建便携运行包 zip；``check=True`` 时只校验、不写任何文件。

    Args:
        out_path: 目标 zip 路径或目录（目录自动生成文件名）；省略时写 ``dist/``。
        root: 打包源目录（默认本仓库根；测试可传临时目录模拟伪造输入）。
        check: True = 只校验（不创建 zip，也不创建输出目录）。

    Returns:
        ``{"archive", "files", "bytes", "sha256", "version", "check", "total_bytes"}``
        - archive: zip 路径（check 模式为 None）
        - files: zip 内文件数（含 manifest.json 与 安装说明.txt）
        - bytes: zip 文件字节数（check 模式为未压缩总字节）
        - sha256: zip 整体 sha256（check 模式为 None）

    Raises:
        RuntimeError: 会收集到 .env / 非法路径（安全红线，绝不静默跳过）。
        FileNotFoundError: 缺少必带文件（如 requirements.txt / src/specialist_web.py）。
    """
    source_root = os.path.abspath(root or _REPO_ROOT)
    if not os.path.isdir(source_root):
        raise FileNotFoundError(f"打包源目录不存在：{source_root}")

    version = _app_version()
    files = _collect_files(source_root)
    _assert_paths_safe(files)
    _assert_no_secrets(files)          # 安全红线：先于任何写盘动作
    _assert_required(files)
    entries, manifest, total_bytes = _build_entries_and_manifest(files, version)
    install_guide = _render_install_guide(version).encode("utf-8")
    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=1,
                                sort_keys=False).encode("utf-8")

    if check:
        return {
            "check": True,
            "archive": None,
            "files": len(entries) + 2,
            "bytes": total_bytes,
            "total_bytes": total_bytes,
            "sha256": None,
            "version": version,
            "excludes": list(EXCLUDES),
        }

    archive = _resolve_archive_path(out_path, version)
    os.makedirs(os.path.dirname(os.path.abspath(archive)) or ".", exist_ok=True)
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for (abs_path, rel), entry in zip(files, entries):
            with open(abs_path, "rb") as f:
                zf.writestr(entry["path"], f.read())
        zf.writestr(MANIFEST_NAME, manifest_bytes)
        zf.writestr(INSTALL_GUIDE_NAME, install_guide)

    return {
        "check": False,
        "archive": archive,
        "files": len(entries) + 2,
        "bytes": os.path.getsize(archive),
        "total_bytes": total_bytes,
        "sha256": _sha256_file(archive),
        "version": version,
        "excludes": list(EXCLUDES),
    }


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="构建内控智能体便携运行包（不含 Python 运行时；客户需自备 Python 3.11+）")
    parser.add_argument("--out", help="输出 zip 路径或目录（默认 dist/内控智能体便携包_v<版本>_<时间戳>.zip）")
    parser.add_argument("--check", action="store_true",
                        help="只校验白名单/安全红线/必带文件与体积，不写任何文件")
    args = parser.parse_args(argv)

    try:
        info = build_portable(args.out, check=args.check)
    except (RuntimeError, FileNotFoundError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 2

    if args.check:
        print(f"校验通过：将打包 {info['files']} 个文件，未压缩共 {info['bytes']} 字节"
              f"（版本 {info['version']}；未写任何文件）")
        print("排除项：" + "、".join(info["excludes"]))
        return 0

    print(f"便携包已生成：{info['archive']}")
    print(f"版本 {info['version']}｜文件 {info['files']} 个｜"
          f"压缩后 {info['bytes']} 字节｜sha256 {info['sha256']}")
    print(f"未压缩共 {info['total_bytes']} 字节。客户需自备 Python {PYTHON_REQUIRES}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
