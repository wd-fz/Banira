import json
import os
import re
import shutil
import sqlite3
import stat
import subprocess
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from flask import current_app
from sqlalchemy import text
from sqlalchemy.engine import make_url

from .common import begin_write, now
from .models import db


def hash_file(path):
    with path.open("rb") as stream:
        from hashlib import file_digest

        return file_digest(stream, "sha256").hexdigest()


def referenced_files(connection):
    # A sqlite3 connection for a snapshot file, or SQLAlchemy's for the live PostgreSQL database.
    def rows(sql):
        return connection.execute(sql if isinstance(connection, sqlite3.Connection) else text(sql))

    files = []
    for version, path, digest in rows("select version_id, path, sha256 from assets"):
        files.append((f"homeworks/public/{version}/{path}", digest))
    for (avatar,) in rows("select avatar_id from users where avatar_id is not null"):
        files.append((f"avatars/{avatar}.webp", None))
    return files


def postgres():
    return current_app.config["DATABASE_KIND"] == "postgresql"


def check_versions(versions):
    from alembic.script import ScriptDirectory

    migrate = current_app.extensions["migrate"].migrate
    if set(versions) != set(ScriptDirectory.from_config(migrate.get_config()).get_heads()):
        raise ValueError("数据库的迁移版本与当前应用不一致。")


def pg_program(program):
    folder = current_app.config.get("PG_BIN")
    return str(Path(folder, program)) if folder else program


def pg_matching(program):
    """pg_dump and pg_restore must be the server's major version: a newer one writes settings an older server rejects."""
    try:
        reported = subprocess.run(
            [pg_program(program), "--version"], check=True, capture_output=True, text=True, timeout=30
        ).stdout
    except FileNotFoundError:
        raise ValueError(f"找不到 {program}，请安装与数据库服务器同一主版本的 PostgreSQL 客户端。") from None
    found = re.search(r"\) (\d+)", reported)
    client = int(found.group(1)) if found else None
    server = int(db.session.scalar(text("SHOW server_version_num"))) // 10000
    db.session.rollback()
    if client != server:
        raise ValueError(
            f"{program} 的版本（{client}）与数据库服务器（{server}）不一致。请安装 PostgreSQL {server} 的客户端，"
            f"或用 BANIRA_PG_BIN 指向它所在的目录（如 /usr/lib/postgresql/{server}/bin）。"
        )


def pg_tool(program, *args):
    """Runs pg_dump or pg_restore against the configured database; the password goes in the environment."""
    url = make_url(current_app.config["SQLALCHEMY_DATABASE_URI"])
    environment = {
        name: value for name, value in os.environ.items()
        if name in {"PATH", "HOME", "SYSTEMROOT", "TMPDIR", "LANG", "LC_ALL", "PGPASSFILE",
                    "PGSSLMODE", "PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY", "PGSERVICEFILE", "PGPASSWORD"}
    }
    if url.password:
        environment["PGPASSWORD"] = url.password
    if "password" in url.query:
        environment["PGPASSWORD"] = url.query["password"]
    target = url._replace(drivername="postgresql", password=None).difference_update_query(
        ["password"]
    ).render_as_string(hide_password=False)
    try:
        subprocess.run(
            [pg_program(program), *args, "--dbname", target],
            env=environment,
            check=True,
            capture_output=True,
            text=True,
            timeout=3600,
        )
    except FileNotFoundError:
        raise ValueError(f"找不到 {program}，请安装与数据库服务器同一主版本的 PostgreSQL 客户端。") from None
    except subprocess.CalledProcessError as exc:
        raise ValueError(f"{program} 失败，退出状态 {exc.returncode}。") from None


def inspect_live(assets):
    """PostgreSQL: the running database, checked through the app's own session."""
    connection = db.session.connection()
    check_versions([row[0] for row in connection.execute(text("select version_num from alembic_version"))])
    files = referenced_files(connection)
    for relative, digest in files:
        verified(relative, assets, digest)
    return files


def safe_relative(name):
    return (
        isinstance(name, str)
        and len(name) <= 330
        and not any(part in {"", ".", ".."} for part in name.split("/"))
        and not any(char in name for char in ("\\", ":"))
        and (
            name in ("db.sqlite3", "db.pgdump")
            or re.fullmatch(r"avatars/[a-f0-9]{32}\.webp", name)
            or re.fullmatch(r"homeworks/public/[a-f0-9]{32}/.+", name)
        )
    )


def verified(relative, root, expected=None):
    if not safe_relative(relative):
        raise ValueError("备份包含无效的文件路径。")
    source = root / relative
    if not source.is_file() or not source.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"缺少文件 {relative}")
    digest = hash_file(source)
    if expected and expected != digest:
        raise ValueError(f"文件校验不一致 {relative}")
    return source, digest


def inspect_database(database, assets):
    with closing(sqlite3.connect(database.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.execute("PRAGMA trusted_schema=OFF")
        if (
            conn.execute("PRAGMA integrity_check").fetchone() != ("ok",)
            or conn.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise ValueError("数据库完整性检查失败。")
        check_versions([item[0] for item in conn.execute("select version_num from alembic_version")])
        files = referenced_files(conn)
        for relative, digest in files:
            verified(relative, assets, digest)
        return files


def check_data():
    if postgres():
        try:
            return len(inspect_live(current_app.config["DATA_DIR"]))
        finally:
            db.session.rollback()
    return len(inspect_database(current_app.config["DATABASE"], current_app.config["DATA_DIR"]))


def backup(output, *, key_file=None):
    if key_file:
        from .backup_crypto import convert

        output.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=output.parent) as scratch:
            archive = Path(scratch, "plain.zip")
            count = backup(archive)
            convert(archive, output, key_file)
            return count
    root = current_app.config["DATA_DIR"]
    database = current_app.config["DATABASE"]
    if output.exists():
        raise ValueError("备份目标已存在，请选择新文件。")
    output.parent.mkdir(parents=True, exist_ok=True)
    if postgres():
        pg_matching("pg_dump")
    with TemporaryDirectory(dir=output.parent) as scratch:
        name = "db.pgdump" if postgres() else "db.sqlite3"
        snapshot = Path(scratch, name)
        staged = Path(scratch, "backup.zip")
        # Holding the write lock keeps the database and the attachment files in step.
        begin_write()
        try:
            if postgres():
                pg_tool("pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(snapshot))
                references = inspect_live(root)
            else:
                with (
                    closing(sqlite3.connect(database)) as source,
                    closing(sqlite3.connect(snapshot)) as destination,
                ):
                    source.backup(destination)
                references = inspect_database(snapshot, root)
            files = [{"path": name, "sha256": hash_file(snapshot), "size": snapshot.stat().st_size}]
            with ZipFile(staged, "w", ZIP_DEFLATED) as archive:
                archive.write(snapshot, name)
                for relative, digest in references:
                    asset, file_hash = verified(relative, root, digest)
                    archive.write(asset, relative)
                    files.append({"path": relative, "sha256": file_hash, "size": asset.stat().st_size})
                archive.writestr(
                    "manifest.json",
                    json.dumps(
                        {"format": 1, "createdAt": now().isoformat() + "Z", "files": files},
                        ensure_ascii=False,
                    ),
                )
        finally:
            db.session.rollback()
        fd = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as target, staged.open("rb") as source:
            try:
                shutil.copyfileobj(source, target)
            except Exception:
                target.close()
                output.unlink(missing_ok=True)
                raise
        output.chmod(0o600)
        return len(files)


def unpack(archive_path, root):
    with ZipFile(archive_path) as archive:
        from .http_security import unique_keys

        index = archive.getinfo("manifest.json")
        if index.file_size > 16 * 1024 * 1024 or index.flag_bits & 1 or stat.S_ISLNK(index.external_attr >> 16):
            raise ValueError("备份清单超过大小限制。")
        manifest = json.loads(archive.read("manifest.json"), object_pairs_hook=unique_keys)
        if manifest.get("format") != 1 or not isinstance(manifest.get("files"), list):
            raise ValueError("备份清单版本无效。")
        names = archive.namelist()
        if len(names) != len(set(names)) or len(manifest["files"]) != len(names) - 1:
            raise ValueError("备份包含重复或多余的文件。")
        if sum(item.file_size for item in archive.infolist()) > shutil.disk_usage(root).free:
            raise ValueError("备份展开所需空间不足。")
        extracted = set()
        for entry in manifest["files"]:
            name = entry["path"]
            if (
                not safe_relative(name)
                or name in extracted
                or type(entry["size"]) is not int
                or not re.fullmatch("[0-9a-f]{64}", entry["sha256"])
                or archive.getinfo(name).flag_bits & 1
                or stat.S_ISLNK(archive.getinfo(name).external_attr >> 16)
                or archive.getinfo(name).file_size != entry["size"]
            ):
                raise ValueError("备份文件与清单不符。")
            target = root / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(name) as source, target.open("xb") as destination:
                shutil.copyfileobj(source, destination)
            verified(name, root, entry["sha256"])
            extracted.add(name)
        return extracted


def restore_postgres(archive_path):
    root = current_app.config["DATA_DIR"]
    pg_matching("pg_dump")
    pg_matching("pg_restore")
    db.session.remove()
    db.engine.dispose()
    with TemporaryDirectory(dir=root) as scratch:
        stage = Path(scratch)
        try:
            files = unpack(archive_path, stage)
        except (BadZipFile, KeyError, TypeError, AttributeError, UnicodeError) as exc:
            raise ValueError("无法读取备份或校验清单。") from exc
        if "db.pgdump" not in files:
            raise ValueError("这不是 PostgreSQL 的备份：SQLite 备份只能恢复到 SQLite。")
        stamp = now().strftime("%Y%m%d-%H%M%S-%f")
        previous = root / f"before-restore-{stamp}"
        previous.mkdir(mode=0o700)
        # Keep what is there now, so a bad backup can be undone by restoring this dump and these files.
        pg_tool("pg_dump", "--format=custom", "--no-owner", "--no-privileges", "--file", str(previous / "db.pgdump"))
        moved = []
        try:
            for name in ("homeworks", "avatars"):
                if (root / name).exists():
                    (root / name).replace(previous / name)
                    moved.append(name)
            pg_tool(
                "pg_restore", "--clean", "--if-exists", "--no-owner", "--no-privileges",
                "--single-transaction", "--exit-on-error", str(stage / "db.pgdump"),
            )
        except Exception:
            for name in moved:
                (previous / name).replace(root / name)
            raise
        for name in ("homeworks", "avatars"):
            if (stage / name).exists():
                (stage / name).replace(root / name)
    try:
        required = {name for name, _ in inspect_live(root)}
    finally:
        db.session.rollback()
    if files - {"db.pgdump"} != required:
        raise ValueError(f"备份中的附件与数据库登记不一致；恢复前的数据保存在 {previous}。")
    return previous


def restore(archive_path, *, key_file=None):
    if key_file:
        from .backup_crypto import convert

        with TemporaryDirectory(dir=current_app.config["DATA_DIR"]) as scratch:
            verified_archive = Path(scratch, "verified.zip")
            convert(archive_path, verified_archive, key_file, decrypt=True)
            return restore(verified_archive)
    if postgres():
        return restore_postgres(archive_path)
    root = current_app.config["DATA_DIR"]
    database = current_app.config["DATABASE"]
    # The caller stops the main site, resource site and worker before restoring.
    db.engine.dispose()
    with TemporaryDirectory(dir=root) as scratch, TemporaryDirectory(dir=database.parent) as db_scratch:
        stage = Path(scratch)
        try:
            files = unpack(archive_path, stage)
        except (BadZipFile, KeyError, TypeError, AttributeError, UnicodeError) as exc:
            raise ValueError("无法读取备份或校验清单。") from exc
        if "db.sqlite3" not in files:
            raise ValueError("备份缺少 SQLite 数据库。")
        required = inspect_database(stage / "db.sqlite3", stage)
        if files != {"db.sqlite3", *(name for name, _ in required)}:
            raise ValueError("备份中存在未登记的文件。")

        temporary = Path(db_scratch, "db.sqlite3")
        shutil.copy2(stage / "db.sqlite3", temporary)
        stamp = now().strftime("%Y%m%d-%H%M%S-%f")
        assets_previous = root / f"before-restore-{stamp}"
        db_previous = database.parent / f"{database.name}.before-restore-{stamp}"
        assets_previous.mkdir(mode=0o700)
        old, installed = [], []
        try:
            for path, destination in [
                (database, db_previous),
                *(
                    (
                        database.with_name(database.name + suffix),
                        db_previous.with_name(db_previous.name + suffix),
                    )
                    for suffix in ("-wal", "-shm")
                ),
                *((root / name, assets_previous / name) for name in ("homeworks", "avatars")),
            ]:
                if path.exists():
                    path.replace(destination)
                    old.append((destination, path))
            temporary.replace(database)
            installed.append(database)
            for name in ("homeworks", "avatars"):
                if (stage / name).exists():
                    path = root / name
                    (stage / name).replace(path)
                    installed.append(path)
        except Exception:
            for path in reversed(installed):
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink(missing_ok=True)
            for saved, path in reversed(old):
                saved.replace(path)
            raise
        return assets_previous
