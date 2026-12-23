"""Run explicitly with the official Python MCP client, not a runtime dependency."""

import asyncio
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from conftest import TEST_PASSWORD, account
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider
from mcp.client.streamable_http import streamable_http_client
from mcp.shared.auth import OAuthClientMetadata
from werkzeug.serving import make_server

from banira.mcp.catalog import catalog


class Memory:
    tokens = info = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.info

    async def set_client_info(self, info):
        self.info = info


@pytest.mark.parametrize("full", [False, True])
def test_sdk(app, full):
    account(app, "teacher", "teacher")
    server = make_server("127.0.0.1", 0, app, threaded=True)
    app.config["APP_ORIGIN"] = f"http://localhost:{server.server_port}"
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        asyncio.run(connect(app.config["APP_ORIGIN"], full))
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


async def connect(site, full):
    storage = Memory()
    url = site + "/mcp"
    async with httpx.AsyncClient(base_url=site, trust_env=False) as browser:

        async def post(path, body):
            csrf = (await browser.get("/api/v1/auth/csrf")).json()["csrfToken"]
            response = await browser.post("/api/v1/" + path, json=body, headers={"X-CSRF-Token": csrf})
            return response.raise_for_status().json()

        callback = {}

        async def authorize(uri):
            response = await browser.get(uri)
            flow = parse_qs(urlsplit(response.headers["location"]).query)["mcp"][0]
            await post("auth/login", {"username": "teacher", "password": TEST_PASSWORD})
            status = (await browser.get("/api/v1/me/mcp", params={"flow": flow})).json()
            consent = await post(
                "me/mcp",
                {
                    "password": TEST_PASSWORD,
                    "flow": flow,
                    "fullAccess": full,
                    "tools": [row["name"] for row in status["tools"]],
                },
            )
            callback.update(parse_qs(urlsplit(consent["redirect"]).query))

        async def receive():
            return callback["code"][0], callback["state"][0]

        provider = OAuthClientProvider(
            url,
            OAuthClientMetadata(
                client_name="Official SDK",
                redirect_uris=["http://127.0.0.1:8317/callback"],
                token_endpoint_auth_method="none",
            ),
            storage,
            authorize,
            receive,
        )
        async with httpx.AsyncClient(auth=provider, trust_env=False) as http:
            async with streamable_http_client(url, http_client=http) as (read, write, _):
                async with ClientSession(read, write) as client:
                    assert (await client.initialize()).serverInfo.name == "banira-teacher"
                    tools = (await client.list_tools()).tools
                    assert sorted(tool.name for tool in tools) == sorted(["authoring_guide", *catalog()])
                    assert len((await client.list_prompts()).prompts) == 4
                    assert (await client.get_prompt("prepare_homework")).messages
                    resource = (await client.list_resources()).resources[0]
                    assert (await client.read_resource(resource.uri)).contents
                    created = await client.call_tool("create_class", {"name": "SDK"})
                    assert not created.isError
                    roster = await client.call_tool("list_classes", {})
                    assert "SDK" in roster.content[0].text
                    added = await client.call_tool(
                        "create_student",
                        {
                            "class_id": created.structuredContent["id"],
                            "username": "pupil",
                            "displayName": "学生",
                        },
                    )
                    result = added.structuredContent
                    if full:
                        assert result["accounts"] == ["pupil"] and "credentials" not in result
                    else:
                        assert not result["executed"]
                        await post("me/mcp/pending/" + result["pending"], {"approve": True})
                    students = await client.call_tool(
                        "list_students", {"class_id": created.structuredContent["id"]}
                    )
                    assert "pupil" in students.content[0].text
