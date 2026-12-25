"""系统更新（更新固件）核心逻辑。

更新包使用项目生成的 clean 部署包（zip / tar.gz）。更新过程：
1. 校验并安全解压更新包；
2. 备份当前程序文件与数据库到 ECIMS/update_backups/<时间>/；
3. 只替换程序文件，跳过数据库、media、证书、虚拟环境等受保护路径；
4. 可选安装 requirements.txt 依赖、执行数据库迁移、执行 Django check；
5. 可选在 Linux + serve.py 环境下延迟自动重启当前服务进程。
"""

from __future__ import annotations

import logging
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile
import tempfile
import threading
import zipfile
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path, PurePosixPath

from django.conf import settings

logger = logging.getLogger(__name__)

MAX_UPDATE_BYTES = 100 * 1024 * 1024
MAX_UPDATE_FILES = 5000
UPDATE_SUFFIXES = (".zip", ".tar.gz", ".tgz")

PROTECTED_TOP_LEVEL = {
    ".env", ".git", ".vscode", ".venv", "venv", "django", "dist", "vendor",
    "tmp_download", "_package", ".sync_temp_dir", "certs",
}
PROTECTED_PREFIXES = (
    "ECIMS/media", "ECIMS/certs", "ECIMS/update_backups",
)


class UpdateError(Exception):
    """更新失败，message 可直接展示给管理员。"""

    def __init__(self, message, backup_dir=None):
        self.message = message
        self.backup_dir = backup_dir
        super().__init__(message)


@dataclass
class UpdateResult:
    backup_dir: str
    applied: list = field(default_factory=list)
    skipped: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    requirements_output: str = ""
    migrate_output: str = ""
    check_output: str = ""
    auto_restart: bool = False


def default_project_root():
    """Django 项目外层目录（包含 ECIMS/、requirements.txt、start.sh）。"""
    return Path(settings.BASE_DIR).resolve().parent


def is_protected(rel):
    """判断相对路径是否属于更新时绝对不能覆盖的数据/环境路径。"""
    rel = Path(rel)
    posix = rel.as_posix()
    parts = rel.parts
    if not parts:
        return False
    if parts[0] in PROTECTED_TOP_LEVEL:
        return True
    if posix in {".ecims_secret_key", "ECIMS/db.sqlite3"}:
        return True
    for prefix in PROTECTED_PREFIXES:
        if posix == prefix or posix.startswith(prefix + "/"):
            return True
    if posix.startswith("ECIMS/db.sqlite3-"):
        return True
    return False


def _is_ignored_file(rel):
    if "__pycache__" in rel.parts:
        return True
    if rel.suffix.lower() in {".pyc", ".pyo", ".log"}:
        return True
    return rel.name.startswith("db.sqlite3-")


def _safe_relative_path(raw_name):
    name = str(raw_name or "").replace("\\", "/")
    if not name or name.startswith("/") or name.startswith("~"):
        raise UpdateError("更新包包含非法路径。")
    raw_parts = name.split("/")
    if any(part in ("", ".", "..") for part in raw_parts):
        raise UpdateError("更新包包含非法路径（可能试图跳出目录）。")
    pure = PurePosixPath(name)
    if ":" in name:
        raise UpdateError("更新包包含非法路径。")
    return Path(*pure.parts)


def _extract_zip(archive_path, dest):
    try:
        zf = zipfile.ZipFile(archive_path)
    except (zipfile.BadZipFile, OSError) as exc:
        raise UpdateError(f"无法读取 zip 更新包：{exc}") from exc

    with zf:
        infos = [info for info in zf.infolist() if not info.is_dir()]
        if len(infos) > MAX_UPDATE_FILES:
            raise UpdateError(f"更新包文件数量超过限制（最多 {MAX_UPDATE_FILES} 个）。")
        total = sum(info.file_size for info in infos)
        if total > MAX_UPDATE_BYTES:
            raise UpdateError("更新包解压后超过大小限制。")
        for info in infos:
            rel = _safe_relative_path(info.filename)
            mode = (info.external_attr >> 16) & 0o170000
            if mode == stat.S_IFLNK:
                raise UpdateError("更新包不允许包含符号链接。")
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info) as src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def _extract_tar(archive_path, dest):
    try:
        tf = tarfile.open(archive_path, "r:gz")
    except (tarfile.TarError, OSError) as exc:
        raise UpdateError(f"无法读取 tar.gz 更新包：{exc}") from exc

    with tf:
        members = tf.getmembers()
        files = []
        for member in members:
            if member.isdir():
                continue
            if not member.isfile():
                raise UpdateError("更新包不允许包含符号链接、设备等特殊文件。")
            files.append(member)
        if len(files) > MAX_UPDATE_FILES:
            raise UpdateError(f"更新包文件数量超过限制（最多 {MAX_UPDATE_FILES} 个）。")
        if sum(member.size for member in files) > MAX_UPDATE_BYTES:
            raise UpdateError("更新包解压后超过大小限制。")
        for member in files:
            rel = _safe_relative_path(member.name)
            target = dest / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(member)
            if src is None:
                raise UpdateError("更新包内容读取失败。")
            with src, target.open("wb") as dst:
                shutil.copyfileobj(src, dst)


def extract_archive(archive_path, dest):
    suffix = Path(archive_path).name.lower()
    if suffix.endswith(".zip"):
        _extract_zip(archive_path, dest)
    elif suffix.endswith((".tar.gz", ".tgz")):
        _extract_tar(archive_path, dest)
    else:
        raise UpdateError("仅支持 .zip、.tar.gz、.tgz 格式的更新包。")


def _is_package_root(path):
    return (
        (path / "ECIMS" / "manage.py").is_file()
        and (path / "ECIMS" / "ECIMS" / "settings.py").is_file()
        and (path / "requirements.txt").is_file()
    )


def find_package_root(extract_dir):
    candidates = [extract_dir, extract_dir / "Django_ECIMS"]
    candidates.extend(
        child for child in extract_dir.iterdir() if child.is_dir()
    )
    seen = set()
    for candidate in candidates:
        if candidate in seen:
            continue
        seen.add(candidate)
        if _is_package_root(candidate):
            return candidate
    raise UpdateError(
        "更新包结构不正确：需要包含 ECIMS/manage.py、"
        "ECIMS/ECIMS/settings.py 和 requirements.txt。"
    )


def collect_package_files(package_root):
    files = []
    skipped = []
    for path in sorted(package_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(package_root)
        if is_protected(rel):
            skipped.append(rel.as_posix())
            continue
        if _is_ignored_file(rel):
            continue
        files.append((rel, path))
    return files, skipped


def _iter_project_files(project_root):
    for path in sorted(project_root.rglob("*")):
        if not path.is_file():
            continue
        rel = path.relative_to(project_root)
        if is_protected(rel) or _is_ignored_file(rel):
            continue
        yield path, rel


def _backup_sqlite(source, target):
    src = sqlite3.connect(str(source))
    dst = sqlite3.connect(str(target))
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def create_backup(project_root):
    base = project_root / "ECIMS" / "update_backups"
    base.mkdir(parents=True, exist_ok=True)
    base_stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_dir = base / base_stamp
    seq = 1
    while backup_dir.exists():
        backup_dir = base / f"{base_stamp}-{seq}"
        seq += 1
    backup_dir.mkdir(parents=True)

    code_zip = backup_dir / "code.zip"
    with zipfile.ZipFile(code_zip, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, rel in _iter_project_files(project_root):
            zf.write(path, rel.as_posix())

    db_path = project_root / "ECIMS" / "db.sqlite3"
    if db_path.is_file():
        _backup_sqlite(db_path, backup_dir / "db.sqlite3")
    return backup_dir


def _tail_output(output, limit=4000):
    output = (output or "").strip()
    if len(output) <= limit:
        return output
    return output[-limit:]


def _run_command(args, cwd, timeout=600):
    env = os.environ.copy()
    env.setdefault("PYTHONIOENCODING", "utf-8")
    try:
        result = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise UpdateError(f"命令执行超时：{' '.join(str(a) for a in args)}") from exc
    except OSError as exc:
        raise UpdateError(f"命令执行失败：{exc}") from exc
    output = "\n".join(
        part for part in (result.stdout, result.stderr) if part and part.strip()
    )
    return result.returncode, _tail_output(output)


def _copy_files(project_root, files):
    applied = []
    for rel, source in files:
        target = project_root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        if rel.as_posix() in {"start.sh"}:
            mode = target.stat().st_mode
            target.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
        applied.append(rel.as_posix())
    return applied


def _can_self_restart():
    if os.name != "posix":
        return False
    if os.environ.get("ECIMS_UPDATE_AUTO_RESTART", "1").strip().lower() in {
        "0", "false", "no", "off",
    }:
        return False
    return any(Path(arg).name == "serve.py" for arg in sys.argv)


def _exec_self():
    try:
        os.execv(sys.executable, [sys.executable, *sys.argv])
    except Exception:  # noqa: BLE001 - 后台线程不能再向页面报错
        logger.exception("自动重启 ECIMS 进程失败")


def schedule_self_restart(delay_seconds=3):
    """在 serve.py 进程内延迟 exec 自身，使新代码生效。"""
    if not _can_self_restart():
        return False
    timer = threading.Timer(delay_seconds, _exec_self)
    timer.daemon = True
    timer.start()
    return True


def apply_update(
    archive_path,
    *,
    project_root=None,
    install_requirements=True,
    run_migrations=True,
    auto_restart=False,
    restart_delay=3,
):
    """应用更新包，返回 UpdateResult；失败抛出 UpdateError。"""
    root = Path(project_root) if project_root else default_project_root()
    root = root.resolve()
    archive_path = Path(archive_path)

    if not root.is_dir():
        raise UpdateError("找不到项目目录。")

    with tempfile.TemporaryDirectory(prefix="ecims-update-") as temp_dir:
        extract_dir = Path(temp_dir)
        extract_archive(archive_path, extract_dir)
        package_root = find_package_root(extract_dir)
        files, skipped = collect_package_files(package_root)
        if not files:
            raise UpdateError("更新包中没有可更新的程序文件。")

        backup_dir = create_backup(root)
        applied = _copy_files(root, files)
        warnings = []
        if skipped:
            warnings.append(
                "更新包中的数据库、media、证书等受保护文件已跳过，"
                "不会覆盖服务器现有数据。"
            )

        requirements_output = ""
        if install_requirements:
            code, output = _run_command(
                [
                    sys.executable, "-m", "pip", "install",
                    "--disable-pip-version-check", "--no-input",
                    "-r", str(root / "requirements.txt"),
                ],
                cwd=root,
            )
            requirements_output = output
            if code != 0:
                raise UpdateError(
                    "依赖安装失败；程序文件已替换，备份在 "
                    f"{backup_dir}。\n{output}",
                    backup_dir=backup_dir,
                )

        migrate_output = ""
        if run_migrations:
            code, output = _run_command(
                [sys.executable, str(root / "ECIMS" / "manage.py"), "migrate", "--noinput"],
                cwd=root / "ECIMS",
            )
            migrate_output = output
            if code != 0:
                raise UpdateError(
                    "数据库迁移失败；备份在 "
                    f"{backup_dir}。\n{output}",
                    backup_dir=backup_dir,
                )

        check_code, check_output = _run_command(
            [sys.executable, str(root / "ECIMS" / "manage.py"), "check"],
            cwd=root / "ECIMS",
        )
        if check_code != 0:
            raise UpdateError(
                "新版本检查失败，未自动重启；备份在 "
                f"{backup_dir}。\n{check_output}",
                backup_dir=backup_dir,
            )

        restarted = schedule_self_restart(restart_delay) if auto_restart else False
        return UpdateResult(
            backup_dir=str(backup_dir),
            applied=applied,
            skipped=skipped,
            warnings=warnings,
            requirements_output=requirements_output,
            migrate_output=migrate_output,
            check_output=check_output,
            auto_restart=restarted,
        )
