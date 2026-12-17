import asyncio
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

import httpx
from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from banira_mcp import api, cli, local
from banira_mcp.catalog import catalog, resource

PASSWORD = "synthetic-test-password"


class Contract(unittest.TestCase):
    def test_complete_teacher_surface(self):
        spec = resource("openapi.json")
        ops = catalog()
        routes = {
            (p, m.upper())
            for p, methods in spec["paths"].items()
            for m, item in methods.items()
            if item.get("x-role") == "teacher"
        }
        self.assertEqual(routes, {(op.path, op.method) for op in ops.values()})
        self.assertEqual(len(routes), len(ops))
        for op in ops.values():
            self.assertTrue(op.path.startswith("/api/v1/teacher/"))
            self.assertEqual(set(op.path_keys), set(re.findall(r"{([^}]+)}", op.path)))
            self.assertNotIn("password", op.schema["properties"])
            Draft202012Validator.check_schema(op.schema)
            for key in op.path_keys:
                self.assertIn(key, op.schema["required"])
        self.assertIn("expectedAudienceCount", ops["publish_assignment"].schema["required"])

    def test_chinese_approval_text_on_windows_pipes(self):
        raw = io.BytesIO()
        with io.TextIOWrapper(raw, encoding="cp1252") as stream, patch("sys.stdout", stream):
            cli.utf8_output()
            print(cli.display("高一 · 确认发布"), flush=True)
            self.assertIn("高一 · 确认发布", raw.getvalue().decode("utf-8"))

    def test_inputs(self):
        for invalid in (
            "http://school.test",
            "https://alice@school.test",
            "https://school.test/api",
            "http://127.0.0.1.bad.test",
            "https://test?cookie=1",
            "file:///etc",
        ):
            with self.assertRaises(local.Problem):
                api.origin(invalid)
        self.assertEqual(api.origin("https://example.test:8443/"), "https://example.test:8443")
        for bad in ("../admin", "%2fadmin", "#?", ".", "..", "bad\\name"):
            with self.assertRaises(local.Problem):
                api.validate(catalog()["get_class"], {"class_id": bad})
        with self.assertRaises(local.Problem):
            api.validate(catalog()["download_export"], {"export_id": "x", "password": "hidden"})


@asynccontextmanager
async def connect(write=False, callback=None, only=None):
    args = ["-I", "-m", "banira_mcp", "serve"] + (["--write"] if write else [])
    if only:
        args.extend(["--only", only])
    params = StdioServerParameters(
        command=sys.executable, args=args, env={"HOME": str(Path.home()), "USERPROFILE": str(Path.home())}
    )
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, elicitation_callback=callback) as client:
            await client.initialize()
            yield client


class Teaching(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.ca = Path(cls.temp.name) / "trusted.pem"
        cls.backend = subprocess.Popen(
            [
                os.environ["BANIRA_TEST_PYTHON"],
                "-u",
                str(Path(__file__).with_name("backend_fixture.py")),
                str(cls.ca),
            ],
            stdout=subprocess.PIPE,
            text=True,
        )
        cls.site = cls.backend.stdout.readline().strip()
        if not cls.site.startswith("https://127.0.0.1:"):
            raise RuntimeError("Cannot start the temporary Banira instance")

    @classmethod
    def tearDownClass(cls):
        cls.backend.terminate()
        cls.backend.wait(10)
        cls.backend.stdout.close()
        cls.temp.cleanup()

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(os.environ, HOME=folder.name, USERPROFILE=folder.name)
        env.start()
        self.addCleanup(env.stop)
        self.profile = api.login(self.site, "alice", PASSWORD, self.ca)

    async def ok(self, client, tool, **args):
        answer = await client.call_tool(tool, args)
        self.assertFalse(answer.isError, answer.content)
        self.assertNotIn(self.profile["cookie"], str(answer))
        self.assertNotIn("temporaryPassword", str(answer))
        return answer.structuredContent

    async def test_credentials_and_config(self):
        with self.assertRaises(httpx.ConnectError):
            api.login(self.site, "alice", PASSWORD)
        self.assertNotIn(PASSWORD.encode(), local.session_file().read_bytes())
        if os.name != "nt":
            self.assertEqual(local.session_file().stat().st_mode & 0o777, 0o600)
        config = subprocess.check_output([sys.executable, "-I", "-m", "banira_mcp", "config", "--write"])
        self.assertNotIn(self.profile["cookie"].encode(), config)
        self.assertNotIn(PASSWORD.encode(), config)
        self.assertEqual(
            json.loads(config)["mcpServers"]["banira"]["args"], ["-I", "-m", "banira_mcp", "serve", "--write"]
        )

    async def test_roles_and_read_only(self):
        for user in ["admin", "student", "initial"]:
            with self.assertRaises(local.Problem):
                api.login(self.site, user, PASSWORD, self.ca)
        async with connect() as client:
            tools = (await client.list_tools()).tools
            self.assertTrue(all(t.annotations.readOnlyHint for t in tools))
            self.assertNotIn("create_class", {t.name for t in tools})
            self.assertTrue((await client.call_tool("create_class", {"name": "禁止写入"})).isError)
            await self.ok(client, "dashboard")
            self.assertEqual(len((await client.list_resources()).resources), 3)
            result = await client.read_resource("banira://teaching/hwf-v2")
            self.assertEqual(json.loads(result.contents[0].text)["$id"], "urn:banira:hwf:2")
            self.assertEqual(len((await client.list_prompts()).prompts), 4)
            self.assertIn(
                "七年级",
                (await client.get_prompt("prepare_homework", {"goal": "七年级"})).messages[0].content.text,
            )
            self.assertTrue((await client.call_tool("get_class", {"class_id": "../../admin"})).isError)
            api.login(self.site, "bob", PASSWORD, self.ca)
            self.assertTrue((await client.call_tool("dashboard", {})).isError)

    async def test_tool_allowlist(self):
        async with connect(write=True, only="dashboard,list_classes") as client:
            self.assertEqual(
                {t.name for t in (await client.list_tools()).tools},
                {"dashboard", "list_classes", "authoring_guide"},
            )
            self.assertTrue((await client.call_tool("get_submission", {"submission_id": "unknown"})).isError)
            self.assertTrue((await client.call_tool("create_class", {"name": "拒绝"})).isError)

    async def test_terminal_confirmation(self):
        async with connect(True) as client:
            draft = await self.ok(client, "create_draft")
            args = {"draft_id": draft["id"], "baseRevision": draft["revision"]}
            pending = await self.ok(client, "archive_draft", **args)
            self.assertFalse(pending["executed"])
            await self.ok(client, "get_draft", draft_id=draft["id"])
            key = pending["message"].split()[-1]
            with patch("builtins.input", return_value="YES"):
                cli.approve(self.profile, key)
            with self.assertRaises(local.Problem):
                cli.approve(self.profile, key)
            self.assertTrue((await client.call_tool("get_draft", {"draft_id": draft["id"]})).isError)

    async def test_lesson(self):
        approvals = []

        async def approve(ctx, params):
            approvals.append(params.message)
            if "deactivate_student" in params.message:
                return types.ElicitResult(action="decline")
            return types.ElicitResult(action="accept", content={"confirm": True})

        async with connect(True, approve) as client:
            self.assertEqual(len((await client.list_tools()).tools), len(catalog()) + 1)
            group = await self.ok(client, "create_class", name="信息技术", grade="高一")
            identity = group["id"]
            await self.ok(client, "get_class", class_id=identity)
            added = await self.ok(
                client, "create_student", class_id=identity, displayName="示例学生", username="lin"
            )
            ticket = re.search(r"[a-f0-9]{32}", added["localReceipt"])[0]
            password = local.record("credentials", self.profile, ticket, consume=True)[0]["temporaryPassword"]
            student = await self.ok(client, "list_students", class_id=identity, select="/items/0")
            denied = await client.call_tool("deactivate_student", {"student_id": student["id"]})
            self.assertTrue(denied.isError)
            example = (await self.ok(client, "authoring_guide"))["document"]
            draft = await self.ok(client, "create_draft", document=example)
            base = {"draft_id": draft["id"], "baseRevision": draft["revision"]}
            await self.ok(client, "validate_draft", document=example, **base)
            doc = {
                **example,
                "questions": [
                    {
                        "id": "q1",
                        "type": "programming",
                        "content": "补全循环。",
                        "maxScoreUnits": 300,
                        "code": "for i in {{loop}}: print(i)",
                        "blanks": [{"id": "loop", "label": "迭代范围"}],
                        "grading": {"blanks": {"loop": {"accepted": ["range(10)"], "scoreUnits": 300}}},
                    }
                ],
            }
            draft = await self.ok(client, "save_draft", document=doc, **base)
            stale = await client.call_tool("save_draft", {**base, "document": example})
            self.assertTrue(stale.isError)
            base["baseRevision"] = draft["revision"]
            await self.ok(client, "validate_draft", document=doc, **base)
            exported = await self.ok(client, "export_draft", draft_id=draft["id"])
            file = local.folder("downloads") / exported["file"]
            self.assertEqual(json.loads(file.read_bytes()), doc)
            imported = await self.ok(client, "import_draft", file=local.stage(self.profile, file))
            self.assertEqual(imported["document"], doc)
            self.assertTrue((await client.call_tool("import_draft", {"file": str(file)})).isError)
            version = await self.ok(client, "commit_draft", requestId="confirm-homework", **base)
            publish = {"versionId": version["versionId"], "classIds": [identity]}
            preview = await self.ok(client, "preview_publication", **publish)
            self.assertEqual(preview["audienceCount"], 1)
            assignment = await self.ok(client, "publish_assignment", expectedAudienceCount=1, **publish)
            work = assignment["id"]
            self.assertIsNone((await self.ok(client, "get_assignment", assignment_id=work))["deadlineAt"])
            with api.client({"origin": self.site, "ca": self.profile["ca"]}) as pupil:
                api.request(
                    pupil, "POST", "/api/v1/auth/login", json={"username": "lin", "password": password}
                )
                api.request(
                    pupil,
                    "POST",
                    "/api/v1/me/password",
                    json={"currentPassword": password, "newPassword": "synthetic-updated"},
                )
                receipt = api.request(
                    pupil,
                    "POST",
                    f"/api/v1/student/assignments/{work}/questions/q1/submit",
                    json={
                        "baseRevision": 0,
                        "requestId": "demo-confirm",
                        "answers": {"q1": {"loop": "range(9)"}},
                    },
                )
            submission = await self.ok(client, "get_submission", submission_id=receipt["id"])
            await self.ok(
                client,
                "save_grades",
                submission_id=receipt["id"],
                revision=submission["revision"],
                grades=[{"questionId": "q1", "scoreUnits": 200, "feedback": "请补充终止条件。"}],
            )
            metrics = await self.ok(client, "assignment_analytics", assignment_id=work)
            self.assertNotIn("students", metrics)
            overview = await self.ok(client, "analytics")
            self.assertNotIn("示例学生", str(overview))
            rows = await self.ok(client, "analytics", select="/overview/assignments", window={"limit": 1})
            self.assertEqual(rows["items"][0]["submitted"], 1)
            task = await self.ok(
                client, "create_export", kind="grades", assignmentId=work, requestId="export-grades-1"
            )
            for _ in range(40):
                status = await self.ok(client, "get_export", export_id=task["id"])
                if status["state"] == "SUCCEEDED":
                    break
                await asyncio.sleep(0.1)
            protected = await self.ok(client, "download_export", export_id=task["id"])
            self.assertFalse(protected["executed"])
            with patch("builtins.input", return_value="YES"), patch("getpass.getpass", return_value=PASSWORD):
                cli.approve(self.profile, protected["message"].split()[-1])
            self.assertTrue(list(local.folder("downloads").glob("download_export-*.xlsx")))
            xlsx = await self.ok(client, "export_grades_xlsx", assignment_id=work)
            self.assertTrue((local.folder("downloads") / xlsx["file"]).read_bytes().startswith(b"PK"))
            self.assertTrue(
                any(
                    "publish_assignment" in message and "信息技术" in message and "无截止时间" in message
                    for message in approvals
                )
            )
            self.assertTrue(any("save_grades" in message and "示例学生" in message for message in approvals))
            other = api.login(self.site, "bob", PASSWORD, self.ca)
            with self.assertRaisesRegex(local.Problem, "404"):
                api.execute(other, catalog()["get_class"], {"class_id": identity})
            with self.assertRaises(local.Problem):
                local.upload(other, local.stage(self.profile, file))
            cli.logout()
            with self.assertRaises(local.Problem):
                api.execute(other, catalog()["dashboard"], {})

    async def test_bank_assembly_schedule_and_live_quiz(self):
        async def approve(ctx, params):
            return types.ElicitResult(action="accept", content={"confirm": True})

        async with connect(True, approve) as client:
            group = await self.ok(client, "create_class", name="组卷班")
            await self.ok(
                client, "create_student", class_id=group["id"], displayName="学员", username="study"
            )
            bank = await self.ok(
                client,
                "create_question",
                question={
                    "id": "loop",
                    "type": "true_false",
                    "content": "循环可以重复执行。",
                    "maxScoreUnits": 100,
                    "grading": {"answer": True},
                    "knowledgePoints": ["循环"],
                },
            )
            rules = {
                "title": "随堂练习",
                "groups": [{"kind": "true_false", "knowledge": ["循环"], "count": 1}],
            }
            preview = await self.ok(client, "preview_assembly", **rules)
            paper = await self.ok(client, "assemble_draft", seed=preview["seed"], **rules)
            draft = paper["draft"]
            version = await self.ok(
                client,
                "commit_draft",
                draft_id=draft["id"],
                baseRevision=draft["revision"],
                requestId="live-exercise-1",
            )
            plan = await self.ok(
                client,
                "schedule_assignment",
                classIds=[group["id"]],
                versionId=version["versionId"],
                releaseAt="2099-05-01T08:00:00+08:00",
            )
            self.assertIsNone(plan["deadlineAt"])
            await self.ok(client, "cancel_schedule", plan_id=plan["id"], revision=plan["revision"])
            quiz = await self.ok(
                client,
                "create_quiz",
                title="课堂",
                source="bank",
                questionIds=[bank["revisionId"]],
                classIds=[group["id"]],
            )
            await self.ok(
                client, "control_quiz", quiz_id=quiz["id"], revision=quiz["revision"], action="start"
            )
            projection = await self.ok(client, "quiz_projection", quiz_id=quiz["id"])
            self.assertNotIn("solution", projection["round"])
