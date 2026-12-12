"""Shared signing primitives for the two Banira application services."""

import base64
import hashlib
import hmac
import json
import re

HEADER = "X-Banira-Ops-Permit"
IDENTIFIER = re.compile(r"[0-9a-f]{32}")
SHARED = {"/api/v1/python-runner", "/api/v1/ai/status"}


def seal(claims, key):
    body = json.dumps(claims, separators=(",", ":"), sort_keys=True).encode()
    data = base64.urlsafe_b64encode(body).rstrip(b"=")
    return data.decode() + "." + hmac.digest(key, data, "sha256").hex()


def open_permit(value, key):
    if len(value) > 4096:
        raise ValueError("Operations permit limit")
    encoded, signed = value.split(".")
    if not hmac.compare_digest(hmac.digest(key, encoded.encode("ascii"), "sha256").hex(), signed):
        raise ValueError("Operations permit signature")
    return json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))


def body_digest(body):
    return hashlib.sha256(body).hexdigest()


def location(path, query):
    return path + ("?" + query.decode("ascii") if query else "")
