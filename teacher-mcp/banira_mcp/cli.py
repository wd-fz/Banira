"""Interactive account and file operations never use the MCP channel."""

import argparse
import getpass
import json
import logging
import re
import sys
import time
from pathlib import Path

import anyio
import httpx

from . import api, local, server
from .catalog import catalog
from .local import Problem


def setup():
    parser = argparse.ArgumentParser(prog="banira-mcp", description="Banira 教师本地客户端")
    subs = parser.add_subparsers(dest="command", required=True)
    login = subs.add_parser("login", help="在本机登录教师账号")
    login.add_argument("site", nargs="?", help="学校 Banira 主站地址")
    login.add_argument("--username")
    login.add_argument("--ca", type=Path, help="学校内网 CA 的 PEM 文件")
    for command, title in [("config", "生成 MCP 客户端配置"), ("serve", "启动 stdio 服务")]:
        sub = subs.add_parser(command, help=title)
        sub.add_argument("--only", help="仅允许列出的教学工具，英文逗号分隔")
        sub.add_argument("--write", action="store_true", help="允许编辑，重要操作仍需教师确认")
        sub.add_argument("--terminal", action="store_true", help="始终使用本地终端确认重要操作")
    subs.add_parser("status", help="核对登录状态")
    subs.add_parser("logout", help="注销教师会话并清除暂存文件")
    subs.add_parser("stage", help="指定可导入的本机文件").add_argument("file", type=Path)
    subs.add_parser("approve", help="查看待办，确认后执行").add_argument("id")
    subs.add_parser("credentials", help="在本机一次性查看学生临时密码").add_argument("id")
    return parser


def private_terminal():
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise Problem("此命令只允许教师本人在本机交互终端中使用。")


def display(value):
    # Never send control sequences from untrusted assignment text to the terminal.
    return "".join(ch if ch.isprintable() or ch == "\n" else repr(ch)[1:-1] for ch in value)


def utf8_output():
    # Isolated Python ignores PYTHONUTF8. Windows pipes can otherwise default to cp1252.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and stream.encoding.lower() != "utf-8":
            stream.reconfigure(encoding="utf-8")


def approve(profile, key):
    utf8_output()
    ticket = local.record("pending", profile, key)
    op = catalog()[ticket["op"]]
    args = ticket["args"]
    if not op.confirm or ticket["nonce"] != profile["nonce"] or ticket["expires"] < time.time():
        raise Problem("确认已过期或登录已变化，请重新发起。")
    api.validate(op, args)
    print(display(server.summary(profile, op, args, api.context(profile, op, args))))
    if input("输入 YES 执行，其他输入取消 → ") != "YES":
        local.record("pending", profile, key, consume=True)
        print("已取消。")
        return
    password = getpass.getpass("教师密码 → ") if op.name == "download_export" else None
    server.session(profile["nonce"])
    if ticket["expires"] < time.time():
        raise Problem("确认已过期，请重新发起。")
    local.record("pending", profile, key, consume=True)
    data = api.execute(profile, op, args, password=password)
    print(display(json.dumps(data, ensure_ascii=False, indent=2)))


def logout():
    path = local.session_file()
    try:
        if path.exists():
            with api.client(local.read(path)) as http:
                request = api.request(http, "GET", "/api/v1/auth/me")
                if request.get("id"):
                    api.request(http, "POST", "/api/v1/auth/logout")
    finally:
        path.unlink(missing_ok=True)
        for kind in ("uploads", "pending"):
            for item in local.folder(kind).iterdir():
                if item.is_file() and re.fullmatch(r"[a-f0-9]{32}(?:\.meta)?", item.name):
                    item.unlink()


def run(options):
    command = options.command
    only = None
    if command in {"config", "serve"} and options.only is not None:
        only = {name.strip() for name in options.only.split(",")}
        allowed = {k for k, op in catalog().items() if options.write or op.read}
        if not only <= allowed:
            raise Problem("工具名称无效或需要 --write，请检查 --only 列表。")
    if command == "config":
        args = ["-I", "-m", "banira_mcp", "serve"]
        if only:
            args.extend(["--only", ",".join(sorted(only))])
        if options.write:
            args.append("--write")
        if options.terminal:
            args.append("--terminal")
        print(
            json.dumps(
                {"mcpServers": {"banira": {"command": sys.executable, "args": args}}},
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    if command == "login":
        private_terminal()
        site = api.origin(options.site or input("学校主站地址 → "))
        username = options.username or input("教师账号 → ")
        if local.session_file().exists():
            logout()
        api.login(site, username, getpass.getpass("教师密码 → "), options.ca)
        print("已登录。运行 banira-mcp config 复制只读配置，或使用 banira-mcp config --write 启用教学操作。")
        return
    if command == "logout":
        logout()
        print("已退出。已下载的文件和未领取的临时密码仍保存在本机。")
        return
    profile = local.read(local.session_file())
    if command == "status":
        with api.client(profile) as http:
            user = api.request(http, "GET", "/api/v1/auth/me")
            api.require_teacher(user)
            print(display(f"{profile['origin']} · {user['username']} · {user['schoolTimeZone']}"))
    if command == "serve":
        anyio.run(server.serve, profile, options.write, options.terminal, only)
    if command == "stage":
        print(local.stage(profile, options.file))
    if command == "approve":
        private_terminal()
        approve(profile, options.id)
    if command == "credentials":
        private_terminal()
        with api.client(profile) as http:
            api.require_teacher(api.request(http, "GET", "/api/v1/auth/me"))
        rows = local.record("credentials", profile, options.id, consume=True)
        print(display(json.dumps(rows, ensure_ascii=False, indent=2)))


def main():
    utf8_output()
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr)
    try:
        run(setup().parse_args())
    except Problem as exc:
        sys.exit(display(str(exc)))
    except (KeyboardInterrupt, EOFError):
        sys.exit("已中断，请在工作台核对是否已生效。")
    except (OSError, httpx.HTTPError, ValueError, KeyError):
        sys.exit("请检查主站连接、受信任证书、本地权限或账号状态，再核对是否已生效。")
