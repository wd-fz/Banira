import pytest
from werkzeug.test import Client
from werkzeug.wrappers import Request, Response

from banira.ingress_proxy import ExternalProxy

KEY = b"a" * 64
AUTHORITY = "app.school.test:8443"
HEADERS = {
    "Host": AUTHORITY,
    "X-Banira-Proxy-Token": KEY.decode(),
    "X-Forwarded-Host": AUTHORITY,
    "X-Forwarded-Port": "8443",
    "X-Forwarded-Proto": "https",
    "X-Forwarded-For": "192.0.2.10",
}


@Request.application
def upstream(request):
    assert "X-Banira-Proxy-Token" not in request.headers
    return Response(
        f"{request.host_url} {request.headers.get('Cookie', '')} {request.headers.get('Authorization', '')}"
    )


@pytest.mark.parametrize("header,value", [
    ("Host", "files.school.test:8443"),
    ("X-Banira-Proxy-Token", "wrong"),
    ("X-Forwarded-Host", "app.school.test"),
    ("X-Forwarded-Port", "443"),
    ("X-Forwarded-Proto", "http"),
    ("X-Forwarded-For", "192.0.2.20, 192.0.2.10"),
    ("Forwarded", "proto=http"),
])
def test_external_proxy_rejects_invalid_admission_headers(header, value):
    client = Client(ExternalProxy(upstream, f"https://{AUTHORITY}", KEY, resource=False))
    assert client.get("/", headers={**HEADERS, header: value}).status_code == 403


def test_external_proxy_admits_only_local_probes_without_token_and_filters_resource_credentials():
    client = Client(ExternalProxy(upstream, f"https://{AUTHORITY}", KEY, resource=True), use_cookies=False)
    plain = {"REMOTE_ADDR": "127.0.0.1"}
    assert client.get("/sdk/banira.js", environ_overrides=plain).status_code == 200
    assert client.get("/work/worksheet", environ_overrides=plain).status_code == 403
    assert client.get("/sdk/banira.js", environ_overrides={"REMOTE_ADDR": "192.0.2.20"}).status_code == 403
    result = client.get("/", headers={**HEADERS, "Cookie": "session=sample", "Authorization": "Bearer sample"})
    assert result.text == f"https://{AUTHORITY}/  "
