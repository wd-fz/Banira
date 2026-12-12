"""Inbound request invariants shared by the teaching and Operations origins."""

import math

from flask import Flask, g, request
from flask.json.provider import DefaultJSONProvider


class PrivateFlask(Flask):
    def log_exception(self, exc_info):
        # Flask defaults include the path, exception values and SQL parameters.
        # Only static route names and server-generated identifiers are safe here.
        self.logger.error(
            "Request failed endpoint=%s request_id=%s exception=%s",
            request.endpoint or "unmatched", getattr(g, "request_id", "unknown"), exc_info[0].__name__,
        )


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate field")
        result[key] = value
    return result


def finite_number(number):
    value = float(number)
    if not math.isfinite(value):
        raise ValueError("non-finite number")
    return value


class RequestJSON(DefaultJSONProvider):
    def loads(self, s, **kwargs):
        kwargs.update(object_pairs_hook=unique_keys, parse_constant=finite_number, parse_float=finite_number)
        try:
            return super().loads(s, **kwargs)
        except RecursionError:
            raise ValueError("JSON nesting limit") from None


def ambiguous_fields(*, form=False):
    # All current API parameters are singletons. Arrays belong in JSON bodies.
    if any(len(values) != 1 for _, values in request.args.lists()):
        return True
    if form and request.mimetype in {"multipart/form-data", "application/x-www-form-urlencoded"}:
        if request.files.keys() & request.form.keys():
            return True
        return any(len(values) != 1 for fields in (request.form, request.files) for _, values in fields.lists())
    return False


def transport_headers(response, origin):
    # HTTPS-only per origin. Schools may host unrelated services below this domain.
    if origin.startswith("https://"):
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if response.mimetype == "text/html" or response.status_code >= 400:
        response.headers["Cache-Control"] = "no-store"
    return response
