"""Streaming authenticated envelope for exports. The inner ZIP remains version 1."""

import hmac
import os
import stat
from pathlib import Path
from tempfile import NamedTemporaryFile

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"BANIRA-BACKUP-1\0"
HEADER = len(MAGIC) + 32 + 8
CHUNK = 1024 * 1024


def read_key(path):
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        metadata = os.fstat(fd)
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1
                or (os.name == "posix" and metadata.st_mode & 0o077)):
            raise ValueError("备份密钥必须是私有文件。")
        key = stream.read(33)
        if len(key) != 32:
            raise ValueError("备份密钥必须为 32 个随机字节。")
        return key


def transform(source, target, key, *, decrypt):
    if decrypt:
        header = source.read(HEADER)
        if len(header) != HEADER or not header.startswith(MAGIC):
            raise ValueError("加密备份头无效。")
        length = int.from_bytes(header[-8:], "big")
    else:
        length = os.fstat(source.fileno()).st_size
        header = MAGIC + os.urandom(32) + length.to_bytes(8, "big")
        target.write(header)
    if length == 0:
        raise ValueError("不允许空备份。")
    # Domain-separated PRF derives a different AES key for every archive.
    cipher = AESGCM(hmac.digest(key, header, "sha256"))
    for counter, offset in enumerate(range(0, length, CHUNK)):
        size = min(CHUNK, length - offset) + (16 if decrypt else 0)
        data = source.read(size)
        if len(data) != size:
            raise ValueError("备份长度不符。")
        nonce = counter.to_bytes(12, "big")
        try:
            target.write((cipher.decrypt if decrypt else cipher.encrypt)(nonce, data, header))
        except InvalidTag:
            raise ValueError("备份密钥或认证标签不正确。") from None
    if source.read(1):
        raise ValueError("备份含多余数据。")


def convert(archive, output, key_file, *, decrypt=False):
    key = read_key(key_file)
    output = Path(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    with Path(archive).open("rb") as source, NamedTemporaryFile(dir=output.parent) as pending:
        transform(source, pending, key, decrypt=decrypt)
        pending.flush()
        os.fsync(pending.fileno())
        # Publish only after the last tag has been verified. No overwrite.
        os.link(pending.name, output)
