from datetime import timedelta
from pathlib import Path
from sqlite3 import DatabaseError

import click
from sqlalchemy import delete, select

from .auth import hash_password, normalize_username, revoke_sessions
from .common import ApiError, begin_write, now
from .maintenance import backup, check_data, restore
from .models import AuditLog, AuthSession, ClassMember, ClassRoom, SpreadsheetImport, User, db, identifier


def username_key(value):
    key = normalize_username(value)
    if (
        not key
        or len(key) > 100
        or any(character.isspace() or not character.isprintable() for character in key)
    ):
        raise click.ClickException("请输入有效账号。")
    return key


def require_user(username):
    user = db.session.scalar(select(User).where(User.username_key == username_key(username)))
    if not user:
        raise click.ClickException("找不到该账号。")
    return user


def cli_password(password):
    try:
        return hash_password(password)
    except ApiError as exc:
        raise click.ClickException(exc.message) from None


def register_cli(app):
    @app.cli.group("teacher")
    def teacher():
        """Manage teacher accounts."""

    def create_staff(username, name, password, role):
        key = username_key(username)
        if not name.strip() or len(name) > 80:
            raise click.ClickException("姓名应包含 1 至 80 个字符。")
        hashed = cli_password(password)
        begin_write()
        if db.session.scalar(select(User.id).where(User.username_key == key)):
            raise click.ClickException("账号已存在。")
        db.session.add(
            User(
                id=identifier(),
                username=username.strip(),
                username_key=key,
                role=role,
                display_name=name.strip(),
                password_hash=hashed,
            )
        )
        db.session.commit()
        click.echo("账号已创建。首次登录须修改密码。")

    @teacher.command("create")
    @click.argument("username")
    @click.option("--name", prompt="教师姓名")
    @click.password_option(prompt="教师初始密码")
    def teacher_create(username, name, password):
        create_staff(username, name, password, "teacher")

    @app.cli.group("admin")
    def admin():
        """Bootstrap administrator accounts."""

    @admin.command("create")
    @click.argument("username")
    @click.option("--name", prompt="管理员姓名")
    @click.password_option(prompt="管理员初始密码")
    def admin_create(username, name, password):
        create_staff(username, name, password, "admin")

    @teacher.command("deactivate")
    @click.argument("username")
    def teacher_deactivate(username):
        begin_write()
        user = require_user(username)
        if user.role != "teacher":
            raise click.ClickException("该账号不是教师。")
        user.active = False
        revoke_sessions(user)
        db.session.commit()
        click.echo("教师账号已停用。")

    @app.cli.command("reset-password")
    @click.argument("username")
    @click.password_option(prompt="临时密码")
    def recover(username, password):
        hashed = cli_password(password)
        begin_write()
        user = require_user(username)
        if not user.active:
            raise click.ClickException("该账号已停用。")
        user.password_hash = hashed
        user.must_change_password = True
        revoke_sessions(user)
        db.session.commit()
        click.echo("密码已重置，既有会话已撤销。")

    @app.cli.command("add-class-member")
    @click.argument("class_id")
    @click.argument("username")
    def add_member(class_id, username):
        begin_write()
        classroom = db.session.get(ClassRoom, class_id)
        student = require_user(username)
        if not classroom or classroom.archived_at or student.role != "student" or not student.active:
            raise click.ClickException("班级或学生当前无法加入。")
        if not db.session.get(ClassMember, (class_id, student.id)):
            db.session.add(ClassMember(class_id=class_id, student_id=student.id))
        db.session.commit()
        click.echo("班级成员已更新。历史发布名单保持不变。")

    @app.cli.command("check-data")
    def check():
        try:
            amount = check_data()
        except (ValueError, OSError, DatabaseError) as exc:
            raise click.ClickException(str(exc)) from None
        kind = "PostgreSQL" if app.config["DATABASE_KIND"] == "postgresql" else "SQLite"
        click.echo(f"已检查 {kind} 数据库与 {amount} 个附件。")

    @app.cli.command("backup")
    @click.argument("output", type=click.Path(path_type=Path))
    @click.option("--key-file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    def backup_data(output, key_file):
        try:
            count = backup(output.absolute(), key_file=key_file)
        except (ValueError, OSError, DatabaseError) as exc:
            raise click.ClickException(str(exc)) from None
        click.echo(f"备份完成，共 {count} 个文件。")

    @app.cli.command("restore")
    @click.argument("archive", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    @click.confirmation_option(prompt="已停止主站、资源端和后台任务进程，确认从此备份恢复？")
    @click.option("--key-file", type=click.Path(exists=True, dir_okay=False, path_type=Path))
    def restore_data(archive, key_file):
        from .api.ai import suspend_after_restore
        from .jobs import heartbeat_path

        try:
            previous = restore(archive.resolve(), key_file=key_file)
            heartbeat_path().unlink(missing_ok=True)
            suspend_after_restore()
        except (ValueError, OSError, DatabaseError) as exc:
            raise click.ClickException(str(exc)) from None
        kept = "数据库和附件" if app.config["DATABASE_KIND"] == "postgresql" else "附件"
        click.echo(f"已恢复。恢复前的{kept}保存在 {previous}。")

    @app.cli.command("prune-audit")
    def prune_audit():
        begin_write()
        cutoff = now() - timedelta(days=app.config["AUDIT_RETENTION_DAYS"])
        logs = db.session.execute(delete(AuditLog).where(AuditLog.created_at < cutoff)).rowcount
        db.session.execute(delete(AuthSession).where(AuthSession.expires_at < now()))
        db.session.execute(delete(SpreadsheetImport).where(SpreadsheetImport.expires_at < now()))
        db.session.commit()
        click.echo(f"已清理 {logs} 条超期操作日志和过期会话。")

    @app.cli.group("python")
    def python_runtime():
        """Manage the sandboxed Python that grades programming questions."""

    @python_runtime.command("install")
    def python_install():
        from .sandbox import install, run

        path = app.config["PYTHON_WASM"]
        if not path.is_file():
            click.echo("正在下载固定版本的 Python 运行时（约 26 MB）…")
            try:
                install(path)
            except (OSError, RuntimeError) as exc:
                raise click.ClickException(str(exc)) from None
        result = run("print(sum(range(10)))")
        if result.status != "ok" or result.stdout.strip() != "45":
            raise click.ClickException("Python 运行时无法启动：" + (result.stderr or result.status))
        click.echo(f"Python 运行时已就绪：{path}")
