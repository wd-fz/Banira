import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

from banira.ops_capabilities import business_capabilities
from tests.conftest import account, sign_in

ROOT = Path(__file__).resolve().parents[2]


def test_catalog_matches_registered_teacher_and_admin_routes(app):
    actual = set()
    for rule in app.url_map.iter_rules():
        role = getattr(app.view_functions[rule.endpoint], "banira_role", None)
        if rule.rule.startswith(("/api/v1/teacher/", "/api/v1/admin/")):
            assert role in {"teacher", "admin"}, rule
        if role in {"teacher", "admin"}:
            actual.update((role, method, rule.rule, rule.endpoint) for method in rule.methods - {"HEAD", "OPTIONS"})
    expected = {(row.role, row.method, row.path, row.endpoint) for row in business_capabilities()}
    assert len(expected) == len(business_capabilities())
    assert actual == expected
    assert all(next(row for row in business_capabilities() if row.endpoint == endpoint).reauth for endpoint in (
        "teacher.save_scores", "teacher.delete_assignment", "teacher.restore_assignment",
        "classes.reset_student_password", "classes.delete_class", "classes.recover_class", "classes.transfer_students",
        "exports.download", "admin.manage_user",
    ))


def test_catalog_matches_shared_workspace_pages():
    catalog = json.loads((ROOT / "backend/banira/operations_capabilities.json").read_bytes())
    source = "\n".join((ROOT / "frontend/src/app" / path).read_text() for path in ("router.ts", "businessRoutes.ts"))
    pattern = r"path: '([^']+)', name: '([^']+)'.*?role: '(teacher|admin)'"
    assert {(row["path"], row["name"], row["role"]) for row in catalog["pages"]} == set(re.findall(pattern, source))


def test_main_retains_existing_role_boundary(app):
    account(app, "fixture-admin", "admin")
    account(app, "fixture-teacher", "teacher")
    account(app, "fixture-student", "student")
    for name, teacher, admin in [
        ("fixture-admin", 403, 200), ("fixture-teacher", 200, 403), ("fixture-student", 403, 403),
    ]:
        client = sign_in(app, name)
        headers = {"X-Banira-Ops-Permit": "untrusted"}
        assert client.get("/api/v1/teacher/dashboard", headers=headers).status_code == teacher
        assert client.get("/api/v1/admin/overview", headers=headers).status_code == admin
        assert client.get("/api/v1/ops/status", headers=headers).status_code == 404


def test_ops_protocol_rejects_parameters_outside_fixed_actions():
    schema = json.loads((ROOT / "specifications/ops-request-v1.schema.json").read_bytes())
    Draft202012Validator.check_schema(schema)
    validator = Draft202012Validator(schema, format_checker=FormatChecker())
    current = datetime.now(timezone.utc)
    request = {
        "schemaVersion": 1, "instanceId": "a" * 32, "requestId": "b" * 32,
        "actorId": "c" * 32, "auditId": "d" * 32, "createdAt": current.isoformat(),
        "expiresAt": (current + timedelta(minutes=5)).isoformat(),
        "action": "service.restart", "params": {"service": "worker"},
    }
    assert validator.is_valid(request)
    assert not validator.is_valid(request | {"params": {"service": "unknown"}})
    assert not validator.is_valid(request | {"params": {"service": "worker", "extra": True}})
    assert not validator.is_valid(request | {"approved": True})
    assert not validator.is_valid(request | {"action": "other"})
    assert not validator.is_valid(request | {"action": "backup.apply", "params": {"backupId": "other"}})
