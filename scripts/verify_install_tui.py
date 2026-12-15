"""Drive the real Bash installer and native CLI in a Linux PTY (CI only)."""

import errno
import hashlib
import json
import os
import platform
import pty
import select
import subprocess
import sys
import tempfile
import time
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[1] / "deploy/install.sh"
ARCH = {"x86_64": "amd64", "aarch64": "arm64"}[platform.machine()]
SITES = ["banira.school.test", "files.school.test"]
ENTER = "\r"
MENU = "核对安装配置"
CONFIRM = "输入 y 开始安装"


def terminal(command, steps, *, status=0, term="xterm", timeout=35):
    """Wait for the actual prompt before sending input. Never use a pipe as a TTY."""
    master, slave = pty.openpty()
    env = dict(os.environ, TERM=term, NO_COLOR="1", INPUTRC="/dev/null")
    process = subprocess.Popen(
        command, stdin=slave, stdout=slave, stderr=slave, env=env
    )
    os.close(slave)
    transcript = b""
    offset = 0
    deadline = time.monotonic() + timeout
    try:
        for prompt, keys in [*steps, (None, None)]:
            while prompt is None or prompt.encode() not in transcript[offset:]:
                remaining = deadline - time.monotonic()
                if remaining <= 0 or not select.select([master], [], [], remaining)[0]:
                    raise AssertionError(
                        f"timeout waiting for {prompt!r}: {transcript.decode(errors='replace')}"
                    )
                try:
                    chunk = os.read(master, 65536)
                except OSError as error:
                    if error.errno != errno.EIO:
                        raise
                    chunk = b""
                if not chunk:
                    assert prompt is None, (prompt, transcript.decode(errors="replace"))
                    break
                transcript += chunk
            if keys is not None:
                offset = len(transcript)
                os.write(master, keys.encode())
        text = transcript.decode()
        assert process.wait(timeout=5) == status, text
        if "\x1b[?1049h" in text:
            assert text.count("\x1b[?1049l") == 1, text
        return text
    finally:
        os.close(master)
        if process.poll() is None:
            process.kill()
            process.wait()


def verify(command, work):
    root = work / "instance with spaces"
    base = [*command, "--directory", root]
    preview = [*base, "--dry-run"]
    preset = [*preview, "--tui", "--app-host", SITES[0], "--resource-host", SITES[1]]
    start = "怎样访问 Banira"
    text = terminal(
        preview,
        [
            (start, "\x1b[B\r"),
            ("主站域名", "https://bad.test\r"),
            ("只填域名", SITES[0] + ENTER),
            ("资源站域名", SITES[0].upper() + ".\r"),
            ("不能与主站相同", SITES[1] + ENTER),
            (MENU, "4\r\r99999\r"),
            ("端口范围", "8443\roff\r"),
            ("仅 HTTPS 8443", ENTER),
        ],
    )
    assert "配置预览（未安装）" in text and "校园内网证书" in text
    assert all("https://" + site + ":8443" in text for site in SITES)
    assert (
        "本机端口" in text
        and "备份策略" in text
        and "主站 DNS" in text
        and str(root) in text
        and CONFIRM not in text
    )
    assert "\x1b[1;36m" not in text

    # A fast paste can span Readline inputs and the single-key menu.
    terminal(
        preset,
        [(start, "2\r"), ("主站域名", "\r\r4\r"), ("监听设置", ":q\r")],
        status=130,
    )

    text = terminal(
        preset,
        [
            (start, "3\r"),
            ("证书链 PEM", ":b\r"),
            (start, "4\r\r\r\r"),
            (MENU, "4\r\r\r15000\r\r"),
            ("INGRESS_PORT_CONFLICT", ENTER),
            (MENU, "4\r\r\r15002\r\r"),
        ],
    )
    assert "15000 / 15002" in text and "配置预览（未安装）" in text

    # A synthetic canary, never a real token or connection string. Keep both
    # fixtures private from creation, including when the runner uses umask 022.
    canary = "TUI-REDACTION-TEST".ljust(40, "0")
    with tempfile.NamedTemporaryFile(dir=work, mode="w", delete=False) as dns:
        dns.write(f"CF_API_TOKEN={canary}\n")
    with tempfile.NamedTemporaryFile(dir=work, mode="w", delete=False) as pg:
        pg.write(
            f"BANIRA_DATABASE_URL=postgresql://user:{canary}@pg.school.test/banira\n"
        )
    text = terminal(
        preset,
        [
            (start, "5\r\r"),
            ("DNS 凭据文件", f"{dns.name}\r\r\r"),
            (MENU, "5\r2\r"),
            ("BANIRA_DATABASE_URL", f"{pg.name}\r"),
            (MENU, "6\r2\rv0.5.0\r\r"),
            ("OFFLINE_ACME_UNAVAILABLE", ENTER),
            (MENU, "3\r2\r\r"),
        ],
    )
    assert "PostgreSQL 18" in text and "离线 · v0.5.0" in text and "cloudflare" in text
    assert canary not in text and "配置预览（未安装）" in text

    text = terminal(preset, [(start, "\r\r\r\r")], term="dumb")
    assert (
        "公网自动证书" in text and "配置预览（未安装）" in text and "\x1b" not in text
    )
    text = terminal(
        base,
        [
            (start, "2\r" + "\r".join(SITES) + "\r\r"),
            (CONFIRM, ENTER),
            (MENU, "q"),
        ],
        status=130,
    )
    assert "未开始安装" in text
    # Explicit confirmation invokes the real installer. No bundle exists here.
    text = terminal(
        [*base, "--offline", "--version", "v0.5.0"],
        [
            (start, "2\r" + "\r".join(SITES) + "\r\r"),
            (CONFIRM, "y\r"),
        ],
        status=3,
    )
    assert "OFFLINE_BUNDLE_REQUIRED" in text and "安装完成" not in text
    for flags in ([], ["--no-tui"], ["--json"], ["--yes"]):
        text = terminal(
            [*preview, "--app-host", SITES[0], "--resource-host", SITES[1], *flags], []
        )
        assert json.loads(text)["appOrigin"] == "https://" + SITES[0]
    refused = subprocess.run(
        [*preview, "--tui"], capture_output=True, stdin=subprocess.DEVNULL, check=False
    )
    assert refused.returncode == 3 and not refused.stdout
    assert not root.exists()
    print(
        f"Installer TUI, native planning, cancellation and unattended options passed ({ARCH})"
    )


def main():
    if sys.argv[1] == "--prebuilt":
        package, root, app, resources, variant = sys.argv[2:]
        answers = "\r" + app + ENTER + resources + ENTER
        if variant == "pg18":
            answers += str(Path(root).parent / "fresh.env") + ENTER
        preview = terminal(
            ["bash", Path(package) / "install.sh", "--directory", root, "--dry-run"],
            [("怎样访问 Banira", answers + ENTER)], timeout=120,
        )
        assert "配置预览（未安装）" in preview and "校园内网证书" in preview
        assert "DNS-01 自动证书" not in preview and "公网自动证书" not in preview
        assert all("https://" + name in preview for name in (app, resources))
        assert ("PostgreSQL 18" if variant == "pg18" else "SQLite") in preview
        mixed = terminal(
            ["bash", Path(package) / "install.sh", "--directory", root,
             "--network-policy", "restricted", "--tls-mode", "dns", "--dry-run"],
            [("怎样访问 Banira", ENTER), ("域名托管商", "q")], status=130,
        )
        assert "DNS-01 自动证书" in mixed and "公网自动证书" in mixed
        assert not Path(root).exists()
        return
    cli = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        checksum = work / "cli.sha256"
        checksum.write_text(
            f"{hashlib.sha256(cli.read_bytes()).hexdigest()}  banira-linux-{ARCH}\n"
        )
        command = ["bash", INSTALL, "--cli", cli, "--cli-checksum", checksum]
        if len(sys.argv) == 2:
            verify(command, work)
            return
        # Called only by verify_experience_tls.sh with its disposable Compose project.
        live, *options = sys.argv[2:]
        assert live == "--live"
        text = terminal(
            [*command, "--tui", "--tls-mode", "internal", *options],
            [
                ("怎样访问 Banira", "\r\r\r\r"),
                (CONFIRM, "y\r"),
            ],
            timeout=360,
        )
        assert "安装完成" in text and "tls export-ca" in text, text
        print("Interactive deployment confirmed and completed")


if __name__ == "__main__":
    main()
