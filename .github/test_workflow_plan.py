import subprocess
import tempfile
import unittest
from contextlib import chdir
from pathlib import Path

from workflow_plan import SUITES, changed_paths, select


class WorkflowPlan(unittest.TestCase):
    def test_docs_and_frontend(self):
        self.assertEqual(select("pull_request", ["README.md", "docs/usage.md"]), set())
        self.assertEqual(select("pull_request", ["docs/network-ingress-plan.md"]), {"deployment"})
        self.assertEqual(select("pull_request", ["frontend/src/app.ts"]), {"core"})
        self.assertEqual(select("pull_request", ["frontend/src/ops/AuthForm.vue"]), {"core", "operations"})

    def test_mcp_and_main(self):
        self.assertEqual(select("pull_request", ["backend/uv.lock"]), {"core", "deployment", "mcp"})
        self.assertEqual(select("push", ["backend/uv.lock"]), {"core", "mcp"})
        self.assertEqual(select("push", ["examples/native-hwf.json"]), {"core", "mcp"})
        self.assertEqual(select("pull_request", ["backend/banira_ops/app.py"]), set(SUITES))

    def test_release_already_checks_operations(self):
        paths = ["deploy/rust/Cargo.toml", "frontend/src/ops/main.ts"]
        self.assertEqual(select("pull_request", paths), {"core", "deployment"})
        large = [paths[0]] + [f"docs/{i}.md" for i in range(300)]
        self.assertIn("operations", select("pull_request", large))
        self.assertEqual(select("pull_request", paths, "operations"), {"operations"})

    def test_full_release_and_manual_choices(self):
        self.assertEqual(select("push", None, "all"), set(SUITES))
        for suite in SUITES:
            self.assertEqual(select("workflow_dispatch", None, suite), {suite})
        with self.assertRaises(ValueError):
            select("workflow_dispatch", None, "unknown")

    def test_missing_history_runs_everything(self):
        self.assertIsNone(changed_paths("push", "", "invalid"))
        self.assertEqual(select("pull_request", None), set(SUITES))
        self.assertEqual(select("push", []), set(SUITES))

    def test_merge_base_and_rename(self):
        def git(*args):
            return subprocess.check_output(["git", *args], text=True).strip()

        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            git("init", "-q", "-b", "main")
            git("config", "user.name", "CI")
            git("config", "user.email", "ci@example.invalid")
            Path("backend").mkdir()
            Path("backend/old.py").write_text("pass")
            git("add", ".")
            git("commit", "-qm", "base")
            git("branch", "topic")
            Path("main.txt").touch()
            git("add", ".")
            git("commit", "-qm", "advance main")
            base = git("rev-parse", "HEAD")
            git("switch", "-q", "topic")
            git("mv", "backend/old.py", "new\nname.md")
            git("commit", "-qm", "rename")
            head = git("rev-parse", "HEAD")
            paths = changed_paths("pull_request", base, head)
            self.assertCountEqual(paths, ["backend/old.py", "new\nname.md"])
            self.assertIn("mcp", select("pull_request", paths))
            self.assertIn("main.txt", changed_paths("push", base, head))
