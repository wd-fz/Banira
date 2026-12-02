"""Limit inline script permission to the exact scripts shipped in a public HTML asset."""

from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser


class InlineScripts(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.inline = False
        self.parts = []
        self.hashes = set()

    def handle_starttag(self, tag, attrs):
        if tag != "script":
            return
        attributes = dict(attrs)
        kind = (attributes.get("type") or "").strip().lower()
        self.inline = "src" not in attributes and kind in {"", "text/javascript", "application/javascript"}
        self.parts = []

    def handle_data(self, data):
        if self.inline:
            self.parts.append(data)

    def handle_endtag(self, tag):
        if tag != "script" or not self.inline:
            return
        data = "".join(self.parts).encode("utf-8")
        if data.strip():
            self.hashes.add(f"'sha256-{b64encode(sha256(data).digest()).decode('ascii')}'")
        self.inline = False
        self.parts = []


def inline_sources(path):
    # The first two MiB also bound the HTML body inspected to build the CSP header.
    if path.stat().st_size > 2 * 1024 * 1024:
        return ""
    try:
        document = path.read_text(encoding="utf-8-sig")
    except UnicodeError:
        return ""
    parser = InlineScripts()
    try:
        parser.feed(document.replace("\x00", "\ufffd"))
        parser.close()
    except (AssertionError, ValueError):
        return ""
    return "".join(f" {digest}" for digest in sorted(parser.hashes)[:48])
