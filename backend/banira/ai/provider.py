"""OpenAI-compatible transport. Direct by default, with optional explicit CONNECT tunnels."""

import base64
import http.client
import ipaddress
import json
import re
import socket
import ssl
from dataclasses import dataclass
from time import monotonic
from typing import Protocol
from urllib.parse import urlsplit

from flask import current_app
from urllib3.connection import HTTPConnection, HTTPSConnection, ProxyConfig
from urllib3.exceptions import HTTPError
from urllib3.util import Url

from ..jobs import JobError

MAX_RESPONSE_BYTES = 256 * 1024


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    metered: bool = True


class Provider(Protocol):
    def complete(self, system: str, content: dict, *, structured: bool) -> Completion: ...
    def flagged(self, text: str) -> bool: ...


@dataclass(frozen=True)
class Endpoint:
    host: str
    port: int | None
    scheme: str
    path: str
    local: bool


def parse_address(value, *, local, proxy=False):
    if not value.isascii() or any(ord(c) <= 32 or ord(c) >= 127 or c in "?#@\\%" for c in value):
        return None
    try:
        url = urlsplit(value)
        host = (url.hostname or "").lower().rstrip(".")
        port = url.port
        if ":" in host:
            ipaddress.IPv6Address(host)
        elif not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,252}", host) or ".." in host:
            return None
    except ValueError:
        return None
    if (
        url.scheme not in ({"http", "https"} if local else {"https"})
        or port == 0 or url.netloc.endswith(":")
        or not re.fullmatch(r"/?" if proxy else r"(?:/[a-zA-Z0-9_-]+)*/?", url.path)
    ):
        return None
    return Endpoint(host, port, url.scheme, url.path.rstrip("/"), local)


def configured_endpoint(config):
    endpoint = parse_address(config["AI_BASE_URL"], local=config["AI_LOCAL"])
    hosts = {item.strip().lower().rstrip(".") for item in config["AI_ALLOWED_HOSTS"].split(",")}
    if (endpoint and endpoint.host in hosts and config["AI_MODEL"]
            and (endpoint.local or config["AI_API_KEY"])):
        return endpoint
    return None


LOCAL_NETWORKS = tuple(ipaddress.ip_network(block) for block in (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7",
))
TRANSITION_NETWORKS = tuple(ipaddress.ip_network(block) for block in (
    "64:ff9b::/96", "64:ff9b:1::/48", "2001::/32", "2002::/16",
))


def permissible_address(address, local):
    ip = ipaddress.ip_address(address.split("%", 1)[0])
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    if ip.is_unspecified or ip.is_multicast or ip.is_link_local:
        return False
    if local:
        return ip.is_loopback or any(ip in network for network in LOCAL_NETWORKS)
    if any(ip in network for network in TRANSITION_NETWORKS):
        return False
    return ip.is_global and not ip.is_reserved


def permitted_hosts(endpoint, port, blocked):
    records = socket.getaddrinfo(endpoint.host, port, type=socket.SOCK_STREAM)
    hosts = dict.fromkeys(record[4][0] for record in records if permissible_address(record[4][0], endpoint.local))
    if not hosts:
        raise JobError(blocked, retryable=False)
    return hosts


class CheckedSocket:
    """Pin the TCP peer before TLS, CONNECT or credentials. Keep DNS names for TLS."""

    peer: Endpoint

    def _new_conn(self):
        blocked = "AI_PROXY_BLOCKED" if self.proxy else "AI_DESTINATION_BLOCKED"
        end = monotonic() + self.timeout
        hosts = permitted_hosts(self.peer, self.port, blocked)
        for ip in hosts:
            remaining = end - monotonic()
            if remaining <= 0:
                raise TimeoutError
            try:
                sock = socket.create_connection((ip, self.port), timeout=remaining)
            except OSError as error:
                last = error
                continue
            if not permissible_address(sock.getpeername()[0], self.peer.local):
                sock.close()
                raise JobError(blocked, retryable=False)
            return sock
        raise last


class CheckedHTTPS(CheckedSocket, HTTPSConnection):
    pass


class CheckedHTTP(CheckedSocket, HTTPConnection):
    pass


def authority(host, port):
    address = f"[{host}]" if ":" in host else host
    return f"{address}:{port}" if port else address


def tunnel(endpoint, proxy, timeout):
    address, user, password = proxy
    if endpoint.scheme != "https":
        raise JobError("AI_DESTINATION_BLOCKED", retryable=False)
    # Pin CONNECT to a permitted numeric destination. The original model hostname
    # still controls SNI, certificate validation and the HTTP Host header.
    port = endpoint.port or 443
    target = next(iter(permitted_hosts(endpoint, port, "AI_DESTINATION_BLOCKED")))
    proxy_port = address.port or (443 if address.scheme == "https" else 80)
    client = CheckedHTTPS(
        address.host, proxy_port, timeout=timeout,
        proxy=Url(scheme=address.scheme, host=address.host, port=proxy_port),
        proxy_config=ProxyConfig(ssl.create_default_context(), False, None, None),
        server_hostname=endpoint.host, ssl_context=ssl.create_default_context(),
    )
    client.peer = address
    headers = {}
    if user:
        encoded = base64.b64encode(f"{user}:{password}".encode()).decode("ascii")
        headers["Proxy-Authorization"] = "Basic " + encoded
    client.set_tunnel(authority(target, None), port, headers=headers, scheme=address.scheme)
    return client


class OpenAICompatible:
    def __init__(self, endpoint, config):
        self.endpoint = endpoint
        self.model = config["AI_MODEL"]
        self.moderation_model = config["AI_MODERATION_MODEL"]
        self.key = config["AI_API_KEY"]
        self.proxy = config.get("AI_PROXY")
        self.timeout = config["AI_TIMEOUT_SECONDS"]
        self.max_tokens = config["AI_MAX_OUTPUT_TOKENS"]
        self.reasoning_effort = config.get("AI_REASONING_EFFORT", "default")

    def complete(self, system, content, *, structured):
        request = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(content, ensure_ascii=False)}],
        }
        # Reasoning models share the completion budget between reasoning and the answer.
        # Keep the original wire format for endpoints without reasoning support.
        if self.reasoning_effort == "default":
            request["max_tokens"] = self.max_tokens
        else:
            request["max_completion_tokens"] = self.max_tokens
            request["reasoning_effort"] = self.reasoning_effort
        if structured:
            request["response_format"] = {"type": "json_object"}
        result = self._post("/chat/completions", request)
        try:
            choice = result["choices"][0]
            if choice.get("finish_reason") == "length":
                raise JobError("AI_OUTPUT_LIMIT", retryable=False)
            message = choice["message"]
            if message.get("refusal"):
                raise JobError("AI_REFUSED", retryable=False)
            text = message["content"]
            if not isinstance(text, str) or not text.strip():
                raise JobError("AI_EMPTY_OUTPUT", retryable=False)
            usage = result.get("usage") or {}
            counts = [usage.get(key, 0) for key in ("prompt_tokens", "completion_tokens")]
            if not all(type(value) is int and 0 <= value <= 10_000_000 for value in counts):
                return Completion(text, metered=False)
            return Completion(text, *counts, metered="prompt_tokens" in usage and "completion_tokens" in usage)
        except (TypeError, KeyError, IndexError, AttributeError):
            raise JobError("AI_PROVIDER_ERROR", retryable=False) from None

    def flagged(self, text: str) -> bool:
        if not self.moderation_model:
            raise JobError("AI_MODERATION_UNAVAILABLE", retryable=False)
        try:
            reviews = self._post("/moderations", {"model": self.moderation_model, "input": text})["results"]
            if len(reviews) == 1 and type(reviews[0]["flagged"]) is bool:
                return reviews[0]["flagged"]
        except (JobError, KeyError, IndexError, TypeError):
            pass
        raise JobError("AI_MODERATION_UNAVAILABLE", retryable=False)

    def _post(self, operation, request):
        endpoint = self.endpoint
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.key:
            headers["Authorization"] = "Bearer " + self.key
        client = None
        end = monotonic() + self.timeout
        try:
            if self.proxy:
                try:
                    client = tunnel(endpoint, self.proxy, self.timeout)
                    client.connect()
                except TimeoutError:
                    raise
                except (OSError, HTTPError, http.client.HTTPException):
                    raise JobError("AI_PROXY_ERROR", retryable=False) from None
            else:
                connection = CheckedHTTPS if endpoint.scheme == "https" else CheckedHTTP
                client = connection(endpoint.host, endpoint.port, timeout=self.timeout)
                client.peer = endpoint
                client.connect()
            headers["Host"] = authority(endpoint.host, endpoint.port)
            client.request("POST", endpoint.path + operation, json.dumps(request).encode(), headers,
                           preload_content=False, decode_content=False)
            answer = client.getresponse()
            if monotonic() > end:
                raise JobError("AI_TIMEOUT", retryable=False)
            if answer.status != 200:
                if answer.status in (400, 422) and "reasoning_effort" in request:
                    raise JobError("AI_REASONING_REJECTED", retryable=False)
                code = {401: "AI_AUTH_ERROR", 403: "AI_AUTH_ERROR", 404: "AI_MODEL_NOT_FOUND",
                        429: "AI_RATE_LIMIT"}.get(answer.status, "AI_PROVIDER_ERROR")
                raise JobError(code, retryable=False)
            body = bytearray()
            while chunk := answer.read1(16_384):
                body.extend(chunk)
                if len(body) > MAX_RESPONSE_BYTES:
                    raise JobError("AI_OUTPUT_LIMIT", retryable=False)
                if monotonic() > end:
                    raise JobError("AI_TIMEOUT", retryable=False)
            return json.loads(body)
        except TimeoutError:
            raise JobError("AI_TIMEOUT", retryable=False) from None
        except (OSError, HTTPError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise JobError("AI_PROVIDER_ERROR", retryable=False) from None
        finally:
            if client is not None:
                client.close()


def provider(config) -> Provider:
    override = current_app.extensions.get("banira_ai_provider")
    if override is not None:
        return override
    endpoint = configured_endpoint(config)
    if endpoint is None:
        raise JobError("AI_UNAVAILABLE", retryable=False)
    return OpenAICompatible(endpoint, config)
