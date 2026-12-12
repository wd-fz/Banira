"""A narrow OpenAI-compatible transport for a deployment-configured model."""

import http.client
import ipaddress
import json
import re
from dataclasses import dataclass
from time import monotonic
from typing import Protocol
from urllib.parse import urlsplit

from flask import current_app

from ..jobs import JobError

MAX_RESPONSE_BYTES = 256 * 1024


@dataclass(frozen=True)
class Completion:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0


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


def configured_endpoint(config):
    try:
        url = urlsplit(config["AI_BASE_URL"])
        host = (url.hostname or "").lower().rstrip(".")
        port = url.port
    except ValueError:
        return None
    allowlist = {item.strip().lower().rstrip(".") for item in config["AI_ALLOWED_HOSTS"].split(",")}
    local = config["AI_LOCAL"]
    if (
        not host or host not in allowlist or not config["AI_MODEL"]
        or url.username is not None or url.password is not None or url.query or url.fragment
        or url.scheme not in ({"http", "https"} if local else {"https"})
        or (not local and not config["AI_API_KEY"])
        or not re.fullmatch(r"(?:/[a-zA-Z0-9_-]+)*/?", url.path)
    ):
        return None
    return Endpoint(host, port, url.scheme, url.path.rstrip("/"), local)


def usable():
    return "banira_ai_provider" in current_app.extensions or configured_endpoint(current_app.config) is not None


def student_usable():
    config = current_app.config
    return config["AI_STUDENT_APPROVED"] and bool(config["AI_MODERATION_MODEL"]) and usable()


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


class OpenAICompatible:
    def __init__(self, endpoint, config):
        self.endpoint = endpoint
        self.model = config["AI_MODEL"]
        self.moderation_model = config["AI_MODERATION_MODEL"]
        self.key = config["AI_API_KEY"]
        self.timeout = config["AI_TIMEOUT_SECONDS"]
        self.max_tokens = config["AI_MAX_OUTPUT_TOKENS"]

    def complete(self, system, content, *, structured):
        request = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": json.dumps(content, ensure_ascii=False)}],
            "max_tokens": self.max_tokens,
        }
        if structured:
            request["response_format"] = {"type": "json_object"}
        result = self._post("/chat/completions", request)
        try:
            message = result["choices"][0]["message"]
            if message.get("refusal"):
                raise JobError("AI_REFUSED", retryable=False)
            text = message["content"]
            if not isinstance(text, str) or not text.strip():
                raise JobError("AI_EMPTY_OUTPUT", retryable=False)
            usage = result.get("usage") or {}
            counts = [usage.get(key, 0) for key in ("prompt_tokens", "completion_tokens")]
            return Completion(text, *(value if type(value) is int and 0 <= value <= 1_000_000 else 0 for value in counts))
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
        connection = http.client.HTTPSConnection if endpoint.scheme == "https" else http.client.HTTPConnection
        client = connection(endpoint.host, endpoint.port, timeout=self.timeout)
        end = monotonic() + self.timeout
        try:
            client.connect()
            # Check the connected peer before sending any headers or teaching content.
            if not permissible_address(client.sock.getpeername()[0], endpoint.local):
                raise JobError("AI_DESTINATION_BLOCKED", retryable=False)
            client.request("POST", endpoint.path + operation, json.dumps(request).encode(), headers)
            answer = client.getresponse()
            if monotonic() > end:
                raise JobError("AI_TIMEOUT", retryable=False)
            if answer.status != 200:
                code = "AI_RATE_LIMIT" if answer.status == 429 else "AI_PROVIDER_ERROR"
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
        except (OSError, http.client.HTTPException, ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise JobError("AI_PROVIDER_ERROR", retryable=False) from None
        finally:
            client.close()


def provider() -> Provider:
    override = current_app.extensions.get("banira_ai_provider")
    if override is not None:
        return override
    endpoint = configured_endpoint(current_app.config)
    if endpoint is None:
        raise JobError("AI_UNAVAILABLE", retryable=False)
    return OpenAICompatible(endpoint, current_app.config)
