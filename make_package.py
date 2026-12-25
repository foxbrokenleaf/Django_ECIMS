"""生成 ECIMS 部署包。

在项目根目录执行：

    python make_package.py

会在 ``dist/`` 下生成当前日期的 full / clean 两个 tar.gz 和 zip 包，并更新
``dist/SHA256SUMS.txt``。full 包含当前数据库与 media；clean 不包含数据库和
media 文件。
"""

import hashlib
import tarfile
import time
import zipfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST = ROOT / "dist"
STAMP = datetime.now().strftime("%Y%m%d")

EXCLUDE_DIRS = {
    ".git", ".vscode", "django", "venv", ".venv", "tmp_download", "_package",
    "dist", "vendor", ".sync_temp_dir", "certs", "update_backups",
}
EXCLUDE_NAMES = {"__pycache__", ".ecims_secret_key", ".env"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".log", ".crt", ".key", ".pem"}


def included(path):
    rel = path.relative_to(ROOT)
    if set(rel.parts) & EXCLUDE_DIRS:
        return False
    if any(part in EXCLUDE_NAMES for part in rel.parts):
        return False
    if "冲突副本" in path.name:
        return False
    if path.suffix.lower() in EXCLUDE_SUFFIXES:
        return False
    if path.name.startswith("db.sqlite3-"):
        return False
    return True


def files(clean):
    for path in sorted(ROOT.rglob("*")):
        if not path.is_file() or not included(path):
            continue
        rel = path.relative_to(ROOT)
        posix = rel.as_posix()
        if clean and (
            posix == "ECIMS/db.sqlite3" or posix.startswith("ECIMS/media/")
        ):
            continue
        yield path, rel


def make_tar(archive, clean):
    target = DIST / archive
    with tarfile.open(target, "w:gz") as tf:
        for path, rel in files(clean):
            arcname = (Path("Django_ECIMS") / rel).as_posix()
            info = tf.gettarinfo(str(path), arcname=arcname)
            if rel.as_posix() == "start.sh":
                info.mode = 0o755
            with path.open("rb") as handle:
                tf.addfile(info, handle)
        if clean:
            info = tarfile.TarInfo("Django_ECIMS/ECIMS/media")
            info.type = tarfile.DIRTYPE
            info.mode = 0o755
            tf.addfile(info)
    return target


def make_zip(archive, clean):
    target = DIST / archive
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, rel in files(clean):
            arcname = (Path("Django_ECIMS") / rel).as_posix()
            if rel.as_posix() == "start.sh":
                date_time = time.localtime(path.stat().st_mtime)[:6]
                info = zipfile.ZipInfo(arcname, date_time=date_time)
                info.external_attr = 0o100755 << 16
                info.compress_type = zipfile.ZIP_DEFLATED
                zf.writestr(info, path.read_bytes())
            else:
                zf.write(path, arcname)
        if clean:
            zf.writestr("Django_ECIMS/ECIMS/media/", "")
    return target


def checksums():
    lines = []
    for path in sorted(DIST.glob("ECIMS-fnOS-*")):
        if path.is_file() and path.suffix in {".gz", ".zip"}:
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            lines.append(f"{digest}  {path.name}")
    (DIST / "SHA256SUMS.txt").write_text(
        "\n".join(lines) + ("\n" if lines else ""), encoding="utf-8",
    )


def main():
    DIST.mkdir(exist_ok=True)
    paths = [
        make_tar(f"ECIMS-fnOS-full-{STAMP}.tar.gz", clean=False),
        make_zip(f"ECIMS-fnOS-full-{STAMP}.zip", clean=False),
        make_tar(f"ECIMS-fnOS-clean-{STAMP}.tar.gz", clean=True),
        make_zip(f"ECIMS-fnOS-clean-{STAMP}.zip", clean=True),
    ]
    checksums()
    for path in paths:
        print(f"{path.name}  {path.stat().st_size} bytes")


if __name__ == "__main__":
    main()
