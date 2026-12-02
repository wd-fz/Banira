import json
import re

from conftest import ROOT


def test_all_flask_api_routes_are_in_openapi(app):
    data = json.loads((ROOT / "specifications" / "openapi.json").read_text(encoding="utf-8"))
    described = {(path, method.upper()) for path, item in data["paths"].items() for method in item}
    serving = {
        (re.sub(r"<([^>]+)>", r"{\1}", rule.rule), method)
        for rule in app.url_map.iter_rules()
        if rule.rule.startswith("/api/v1")
        for method in rule.methods - {"HEAD", "OPTIONS"}
    }
    assert serving == described
