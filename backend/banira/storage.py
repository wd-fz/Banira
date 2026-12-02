import base64
import http.client
import ipaddress
import socket
import ssl
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import PurePosixPath
from time import monotonic
from typing import BinaryIO, ContextManager, Protocol
from urllib.parse import quote, unquote, urlsplit
from xml.etree.ElementTree import ParseError

from defusedxml.common import DefusedXmlException
from defusedxml.ElementTree import fromstring
from flask import current_app

from .common import ApiError, not_found

DAV = "{DAV:}"
SUFFIXES = {".json", ".zip"}


@dataclass(frozen=True)
class FileInfo:
    id: str
    name: str
    directory: bool
    size: int | None = None


@dataclass(frozen=True)
class FilePage:
    files: list[FileInfo]
    next_cursor: str | None


class StorageProvider(Protocol):
    def list_files(self, path: str, cursor: str | None = None) -> FilePage: ...
    def stat(self, file_id: str) -> FileInfo: ...
    def open_stream(self, file_id: str) -> ContextManager[BinaryIO]: ...


def relative_path(value, *, empty=False):
    if not value and empty:
        return ""
    parts = value.split("/")
    if (
        not value
        or len(value) > 900
        or any(part in {"", ".", ".."} for part in parts)
        or any(char in value for char in "\\:%?#")
        or any(not char.isprintable() for char in value)
    ):
        raise ApiError(422, "INVALID_STORAGE_PATH", "目录或文件标识无效。")
    return value


def inspect_settings(settings):
    if not settings["WEBDAV_URL"]:
        return
    endpoint = urlsplit(settings["WEBDAV_URL"])
    trusted = set(settings["WEBDAV_HOSTS"].lower().replace(" ", "").split(","))
    if (
        endpoint.scheme not in {"https", "http"}
        or not endpoint.hostname
        or endpoint.hostname not in trusted
        or endpoint.username
        or endpoint.password
        or endpoint.fragment
        or endpoint.query
        or (settings["PRODUCTION"] and endpoint.scheme != "https")
    ):
        raise RuntimeError("Configure a fixed allowed WebDAV origin in BANIRA_WEBDAV_HOSTS")
    for path in (unquote(endpoint.path).strip("/"), settings["WEBDAV_ROOT"].strip("/")):
        try:
            relative_path(path, empty=True)
        except ApiError as exc:
            raise RuntimeError("Invalid WebDAV root path") from exc
    for name in settings["WEBDAV_IPS"].split(","):
        if name.strip():
            ipaddress.ip_address(name.strip())
    _ = endpoint.port


def failure(message="无法访问已配置的云端导入来源。"):
    return ApiError(503, "STORAGE_UNAVAILABLE", message)


class WebDav:
    timeout = 5
    host_limit = 1000
    list_limit = 1024 * 1024

    def __init__(self, settings):
        self.endpoint = urlsplit(settings["WEBDAV_URL"])
        self.host = self.endpoint.hostname
        self.secure = self.endpoint.scheme == "https"
        self.port = self.endpoint.port or (443 if self.secure else 80)
        self.root = "/".join(
            item
            for item in (unquote(self.endpoint.path).strip("/"), settings["WEBDAV_ROOT"].strip("/"))
            if item
        )
        self.ip_allow = {
            ipaddress.ip_address(value.strip())
            for value in settings["WEBDAV_IPS"].split(",")
            if value.strip()
        }
        username = settings["WEBDAV_USERNAME"]
        password = settings["WEBDAV_PASSWORD"]
        self.auth = base64.b64encode(f"{username}:{password or ''}".encode()).decode() if username else None
        self.ca_file = settings["WEBDAV_CA"]

    def resolve(self):
        providers = socket.getaddrinfo(self.host, self.port, type=socket.SOCK_STREAM)
        approved = []
        for provider in providers:
            address = ipaddress.ip_address(provider[4][0])
            if (
                (not address.is_global and address not in self.ip_allow)
                or address.is_multicast
                or address.is_unspecified
            ):
                raise failure()
            approved.append(str(address))
        if not approved:
            raise failure()
        return approved[0]

    def path(self, value, *, directory=False):
        value = relative_path(value, empty=directory)
        scoped = "/".join(item for item in (self.root, value) if item)
        return "/" + quote(scoped, safe="/") + ("/" if directory and scoped else "")

    @contextmanager
    def request(self, method, path, expected, headers=None):
        connection = None
        try:
            address = self.resolve()

            def connect(_target, timeout, source_address=None):
                return socket.create_connection((address, self.port), timeout, source_address)

            if self.secure:
                context = ssl.create_default_context(cafile=self.ca_file)
                connection = http.client.HTTPSConnection(
                    self.host, self.port, timeout=self.timeout, context=context
                )
            else:
                connection = http.client.HTTPConnection(self.host, self.port, timeout=self.timeout)
            # The original DNS name remains in Host and TLS SNI. The TCP socket uses the approved address.
            connection._create_connection = connect
            options = dict(headers or {})
            if self.auth:
                options["Authorization"] = f"Basic {self.auth}"
            connection.request(method, path, headers=options)
            response = connection.getresponse()
            if response.status not in expected:
                raise failure()
            yield response
        except (OSError, http.client.HTTPException, ValueError):
            raise failure() from None
        finally:
            if connection:
                connection.close()

    @staticmethod
    def read(response, limit):
        data = bytearray()
        deadline = monotonic() + 20
        while chunk := response.read1(min(65536, limit + 1 - len(data))):
            data.extend(chunk)
            if len(data) > limit:
                raise ApiError(413, "FILE_TOO_LARGE", "云端文件超过导入大小限制。")
            if monotonic() > deadline:
                raise failure()
        return bytes(data)

    def list_files(self, path, cursor=None):
        folder = self.path(path, directory=True)
        try:
            with self.request("PROPFIND", folder, {207}, {"Depth": "1"}) as response:
                document = fromstring(self.read(response, self.list_limit))
        except (DefusedXmlException, ParseError):
            raise failure("云端目录响应格式无效。") from None
        root_path = unquote(folder)
        files = {}
        for row in document.findall(f"{DAV}response"):
            if len(files) >= self.host_limit:
                raise failure("云端目录文件过多，请选择更小的目录。")
            href = urlsplit(row.findtext(f"{DAV}href", ""))
            if href.netloc and (
                href.hostname != self.host or (href.port or (443 if self.secure else 80)) != self.port
            ):
                continue
            full = unquote(href.path)
            if not full.startswith(root_path):
                continue
            name = full[len(root_path) :].strip("/")
            if not name or "/" in name:
                continue
            try:
                file_id = relative_path("/".join(filter(None, [path, name])))
            except ApiError:
                continue
            directory = row.find(f".//{DAV}collection") is not None
            if directory or PurePosixPath(name).suffix.lower() in SUFFIXES:
                files[file_id] = FileInfo(file_id, name, directory)
        offset = (
            int(cursor) if cursor and cursor.isascii() and cursor.isdecimal() and len(cursor) <= 4 else 0
        )
        entries = sorted(
            files.values(), key=lambda file: (not file.directory, file.name.casefold(), file.id)
        )
        end = offset + 40
        return FilePage(entries[offset:end], str(end) if end < len(entries) else None)

    def stat(self, file_id):
        name = PurePosixPath(relative_path(file_id)).name
        if PurePosixPath(name).suffix.lower() not in SUFFIXES:
            not_found()
        with self.request("HEAD", self.path(file_id), {200}) as response:
            size = response.getheader("Content-Length")
        return FileInfo(
            file_id, name, False, int(size) if size and size.isdigit() and len(size) < 16 else None
        )

    @contextmanager
    def open_stream(self, file_id):
        with self.request("GET", self.path(file_id), {200}) as response:
            yield response


def source_options():
    return [{"id": "webdav", "name": "学校 WebDAV"}] if current_app.config["WEBDAV_URL"] else []


def provider(source_id):
    if source_id != "webdav" or not current_app.config["WEBDAV_URL"]:
        not_found()
    return WebDav(current_app.config)
