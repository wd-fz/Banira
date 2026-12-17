"""Private, user-scoped state. The model only sees random handles."""

import json
import os
import re
import secrets
from pathlib import Path


class Problem(Exception):
    pass


def handle():
    return secrets.token_hex(16)


def check_id(value):
    if not re.fullmatch("[a-f0-9]{32}", value):
        raise Problem("无效的本地编号。")
    return value


def folder(name=""):
    path = Path.home() / ".banira-mcp"
    for part in ("", name):
        path = path / part
        path.mkdir(mode=0o700, exist_ok=True)
        if path.is_symlink() or not path.is_dir():
            raise Problem("请使用独立的本地数据目录。")
        if os.name != "nt" and (path.stat().st_uid != os.getuid() or path.stat().st_mode & 0o077):
            raise Problem("本地数据目录必须仅允许当前用户读写，请检查 ~/.banira-mcp 权限。")
    return path


def create(path, data):
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        stream.write(data)


def store(path, value):
    data = json.dumps(value, ensure_ascii=False).encode()
    if os.name == "nt":
        import win32crypt

        data = win32crypt.CryptProtectData(data, "Banira", None, None, None, 1)
    temp = folder() / handle()
    create(temp, data)
    temp.replace(path)


def read(path):
    if path.is_symlink() or not path.is_file():
        raise Problem("未找到本地记录。请在自己的终端运行 banira-mcp login 或核对编号。")
    data = path.read_bytes()
    if os.name == "nt":
        import win32crypt

        data = win32crypt.CryptUnprotectData(data, None, None, None, 1)[1]
    return json.loads(data)


def session_file():
    return folder() / "session"


def save_record(kind, session, value):
    key = handle()
    store(folder(kind) / key, {"owner": session["owner"], "value": value})
    return key


def record(kind, session, key, consume=False):
    path = folder(kind) / check_id(key)
    data = read(path)
    if data["owner"] != session["owner"]:
        raise Problem("本地记录不属于当前教师。")
    if consume:
        path.unlink()
    return data["value"]


def stage(session, source):
    if source.suffix.lower() not in {".json", ".html", ".zip", ".csv", ".xlsx"}:
        raise Problem("只接受 Banira 导入文件。")
    if source.is_symlink() or not source.is_file() or source.stat().st_size > 20 * 1024**2:
        raise Problem("请选择不超过 20 MiB 的常规文件。")
    # Copy immediately. A later tool call cannot choose a path or follow a replaced source.
    key = handle()
    create(folder("uploads") / key, source.read_bytes())
    store(
        folder("uploads") / (key + ".meta"),
        {
            "owner": session["owner"],
            "name": source.name,
            "session": session["nonce"],
        },
    )
    return key


def upload(session, key):
    path = folder("uploads") / check_id(key)
    meta = read(path.with_suffix(".meta"))
    if meta["owner"] != session["owner"] or meta["session"] != session["nonce"] or path.is_symlink():
        raise Problem("请在当前教师会话中重新选择文件。")
    return ("upload" + Path(meta["name"]).suffix.lower(), path.read_bytes(), "application/octet-stream")
