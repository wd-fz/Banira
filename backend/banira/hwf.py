import json
import ntpath
import re
import stat
import unicodedata
import zipfile
from dataclasses import dataclass, field
from hashlib import sha256
from io import BytesIO
from pathlib import Path, PureWindowsPath

from flask import current_app
from jsonschema import Draft202012Validator
from referencing import Registry, Resource

from .common import ApiError
from .config import ROOT
from .resources import RESOURCE_TYPES

SCHEMA = json.loads((ROOT / "specifications" / "hwf-v1.schema.json").read_text(encoding="utf-8"))
NATIVE = Draft202012Validator(SCHEMA)
V2_SCHEMA = json.loads((ROOT / "specifications" / "hwf-v2.schema.json").read_text(encoding="utf-8"))
V2_NATIVE = Draft202012Validator(
    V2_SCHEMA, registry=Registry().with_resource(SCHEMA["$id"], Resource.from_contents(SCHEMA))
)
QUESTIONS = Draft202012Validator({"$defs": SCHEMA["$defs"], "$ref": "#/$defs/questions"})
# Question kinds marked by a teacher. HWF no longer accepts them; versions
# imported before they were removed still open, submit and grade as before.
SUBJECTIVE = {"short_answer", "essay"}
PLACEHOLDER = re.compile(r"\{\{([^{}]*)\}\}")


@dataclass
class Package:
    title: str
    description: str
    renderer: str
    questions: list
    entry: str | None = None
    assets: list = field(default_factory=list)
    schema_version: int = 1
    description_format: str | None = None

    def content_hash(self):
        content = {
            "title": self.title,
            "description": self.description,
            "renderer": self.renderer,
            "questions": self.questions,
            "entry": self.entry,
            "assets": sorted(self.assets, key=lambda item: item["path"]),
        }
        if self.schema_version != 1:
            content.update(schemaVersion=self.schema_version, descriptionFormat=self.description_format or "plain")
        return sha256(canonical(content)).hexdigest()


def canonical(value):
    return json.dumps(
        value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def fail(path, message, code="INVALID_HOMEWORK", status=422):
    raise ApiError(status, code, "作业文件未通过校验。", {"issues": [{"path": path, "message": message}]})


def strict_json(data, path):
    def pairs(values):
        result = {}
        for key, value in values:
            if key in result:
                raise ValueError
            result[key] = value
        return result

    def reject_constant(_):
        raise ValueError

    try:
        return json.loads(data.decode("utf-8-sig"), object_pairs_hook=pairs, parse_constant=reject_constant)
    except (ValueError, UnicodeError, RecursionError):
        fail(path, "请输入合法的 UTF-8 JSON，字段不得重复。")


def issue_path(parts):
    return (
        "".join(f"[{part}]" if isinstance(part, int) else f".{part}" for part in parts).lstrip(".") or "$"
    )


def enforce_schema(validator, value, prefix=()):
    errors = []
    seen = set()
    for item in validator.iter_errors(value):
        if len(errors) == 24:
            break
        path = issue_path((*prefix, *item.absolute_path))
        if path not in seen:
            errors.append({"path": path, "message": "字段缺失或取值与该版本的 HWF 格式不符。"})
            seen.add(path)
    if errors:
        raise ApiError(422, "INVALID_HOMEWORK", "检查作业格式和题目定义。", {"issues": errors})


def unique(items, path):
    keys = [item["id"] for item in items]
    if len(keys) != len(set(keys)):
        fail(path, "同一列表内的 ID 必须唯一。")
    if any(any(not char.isprintable() for char in key) for key in keys):
        fail(path, "ID 包含无效字符。")
    return set(keys)


def validate_questions(questions, *, version=1):
    if len(questions) > current_app.config["MAX_QUESTIONS"]:
        fail("questions", "题目数量超过限制。", status=413)
    unique(questions, "questions")
    if sum(item["maxScoreUnits"] for item in questions) > 10_000_000:
        fail("questions", "作业总分超过限制。")
    for index, item in enumerate(questions):
        here = f"questions[{index}]"
        if type(item["maxScoreUnits"]) is not int:
            fail(f"{here}.maxScoreUnits", "分值必须是整数最小单位。")
        rule = item.get("grading", {})
        if version == 2 and "retryHint" in rule:
            if not rule["retryHint"].strip():
                fail(f"{here}.grading.retryHint", "请填写重试提示或清空该字段。")
            # Validate the unchanged answer rules separately from the optional private hint.
            rule = {key: value for key, value in rule.items() if key != "retryHint"}
            item = {**item, "grading": rule}
        kind = item["type"]
        if kind == "single_choice":
            keys = unique(item["options"], f"{here}.options")
            if set(rule) != {"answer"} or not isinstance(rule["answer"], str) or rule["answer"] not in keys:
                fail(f"{here}.grading.answer", "标准答案必须是有效的选项 ID。")
        elif kind == "multiple_choice":
            keys = unique(item["options"], f"{here}.options")
            answers = rule.get("answers")
            if (
                set(rule) - {"answers", "mode"}
                or rule.get("mode", "exact") != "exact"
                or not isinstance(answers, list)
                or not answers
                or any(not isinstance(value, str) or value not in keys for value in answers)
                or len(set(answers)) != len(answers)
            ):
                fail(f"{here}.grading.answers", "填写不同的有效选项 ID，并使用 exact 判分。")
        elif kind == "true_false":
            if set(rule) != {"answer"} or type(rule["answer"]) is not bool:
                fail(f"{here}.grading.answer", "判断题标准答案必须是布尔值。")
        elif kind == "fill_blank":
            validate_blanks(item, here)
        elif kind == "programming":
            validate_program(item, here)
        elif kind == "programming_full":
            tests = rule["tests"]
            if any(type(test["scoreUnits"]) is not int for test in tests):
                fail(f"{here}.grading.tests", "测试用例分值须为整数单位。")
            if sum(test["scoreUnits"] for test in tests) != item["maxScoreUnits"]:
                fail(f"{here}.grading.tests", "测试用例分值之和须等于本题满分。")
            if rule.get("releaseReference") and not rule.get("referenceCode", "").strip():
                fail(f"{here}.grading.referenceCode", "公开参考程序前请填写代码。")
            if "\0" in item["starterCode"]:
                fail(f"{here}.starterCode", "起始代码包含无效字符。")
            if "\0" in rule.get("referenceCode", ""):
                fail(f"{here}.grading.referenceCode", "参考程序包含无效字符。")


def validate_blanks(item, here, extra=frozenset(), expected=None):
    keys = unique(item["blanks"], f"{here}.blanks")
    rule = item["grading"]
    entries = rule.get("blanks")
    if set(rule) - extra != {"blanks"} or not isinstance(entries, dict) or set(entries) != keys:
        fail(f"{here}.grading.blanks", "为各填空提供独立评分规则。")
    total = 0
    allowed = {"accepted", "trim", "caseSensitive", "scoreUnits"} | ({"ignoreSpaces"} if extra else set())
    for key, entry in entries.items():
        at = f"{here}.grading.blanks.{key}"
        if not isinstance(entry, dict) or set(entry) - allowed:
            fail(at, "填空规则包含无效字段。")
        accepted = entry.get("accepted")
        units = entry.get("scoreUnits")
        if not isinstance(accepted, list) or not 1 <= len(accepted) <= 100:
            fail(f"{at}.accepted", "请填写 1 至 100 个可接受答案。")
        for index, value in enumerate(accepted):
            if not isinstance(value, str) or not value.strip() or len(value) > 20_000:
                fail(f"{at}.accepted[{index}]", "请填写可接受答案，最多 20000 个字符。")
        if type(units) is not int or units <= 0:
            fail(f"{at}.scoreUnits", "本空分值须大于零，最多两位小数。")
        if (
            type(entry.get("trim", True)) is not bool
            or type(entry.get("caseSensitive", True)) is not bool
            or type(entry.get("ignoreSpaces", False)) is not bool
        ):
            fail(at, "检查可接受答案、分值与匹配选项。")
        total += units
    if total != (item["maxScoreUnits"] if expected is None else expected):
        fail(f"{here}.grading.blanks", "各空（编程题另加测试用例）分值之和应等于本题满分。")
    return keys


def validate_program(item, here):
    """A program to complete: each blank appears once in the code as {{id}}; its
    score comes from the blanks' accepted answers plus test cases run on the server."""
    rule = item["grading"]
    tests = rule.get("tests", [])
    if not isinstance(tests, list) or len(tests) > 20:
        fail(f"{here}.grading.tests", "测试用例应为不超过 20 项的列表。")
    tested = 0
    for index, test in enumerate(tests):
        at = f"{here}.grading.tests[{index}]"
        if (
            not isinstance(test, dict)
            or set(test) - {"input", "output", "scoreUnits"}
            or not isinstance(test.get("input", ""), str)
            or not isinstance(test.get("output"), str)
            or len(test.get("input", "")) > 20_000
            or len(test["output"]) > 20_000
        ):
            fail(at, "请检查用例的输入和期望输出，各不超过 20000 个字符。")
        if type(test.get("scoreUnits")) is not int or test["scoreUnits"] <= 0:
            fail(f"{at}.scoreUnits", "用例分值须大于零，最多两位小数。")
        tested += test["scoreUnits"]
    full_credit = rule.get("fullCreditOnPass", False)
    if type(full_credit) is not bool or (full_credit and not tests):
        fail(f"{here}.grading.fullCreditOnPass", "按全部用例通过给满分时，至少需要一个隐藏用例。")
    keys = validate_blanks(item, here, frozenset({"tests", "fullCreditOnPass"}), item["maxScoreUnits"] - tested)
    found = PLACEHOLDER.findall(item["code"])
    if sorted(found) != sorted(keys):
        fail(f"{here}.code", "代码中每个空须以 {{空格 ID}} 出现且只出现一次。")


def windows_reserved(part):
    # Use Windows rules even when a teacher exports from a Linux server.
    if hasattr(ntpath, "isreserved"):
        return ntpath.isreserved(part)
    return PureWindowsPath(part).is_reserved()  # Python 3.11 and 3.12


def safe_path(value):
    if not isinstance(value, str):
        fail("entry", "资源路径无效。")
    normalized = unicodedata.normalize("NFC", value)
    parts = normalized.split("/")
    if (
        len(normalized) > 240
        or any(char in normalized for char in "\\:%?#")
        or any(not char.isprintable() for char in normalized)
        or any(
            part in {"", ".", ".."} or part.endswith((" ", ".")) or windows_reserved(part)
            for part in parts
        )
    ):
        fail("entry", "资源路径无效。")
    return normalized


def read_upload(stream, limit, path):
    result = stream.read(limit + 1)
    if len(result) > limit:
        fail(path, "文件超过大小上限。", status=413)
    return result


def write_asset(directory, name, stream, limit, exact_size=None):
    destination = directory / name
    destination.parent.mkdir(parents=True, exist_ok=True)
    sha = sha256()
    size = 0
    try:
        with destination.open("xb") as output:
            while chunk := stream.read(64 * 1024):
                size += len(chunk)
                if size > limit:
                    fail(name, "解压后的资源超过大小上限。", status=413)
                sha.update(chunk)
                output.write(chunk)
    except (FileExistsError, NotADirectoryError, IsADirectoryError):
        fail(name, "资源文件名在同一作业包中冲突。")
    if exact_size is not None and size != exact_size:
        fail(name, "资源的实际大小与作业包目录不符。")
    return {
        "path": name,
        "size": size,
        "sha256": sha.hexdigest(),
        "contentType": RESOURCE_TYPES[Path(name).suffix.lower()],
    }


def validate_manifest(value):
    if not isinstance(value, dict) or (
        set(value) - {"schemaVersion", "title", "description", "renderer", "entry", "questionsFile"}
        or type(value.get("schemaVersion")) is not int
        or value["schemaVersion"] != 1
        or value.get("renderer") != "html"
        or not isinstance(value.get("title"), str)
        or not value["title"].strip()
        or len(value["title"]) > 160
        or not isinstance(value.get("description", ""), str)
        or len(value.get("description", "")) > 12_000
    ):
        fail("manifest.json", "检查 HWF v1 HTML 清单的版本、标题与入口。")
    entry = safe_path(value.get("entry"))
    private = safe_path(value.get("questionsFile"))
    if not entry.startswith("public/") or Path(entry).suffix.lower() not in {".html", ".htm"}:
        fail("manifest.json.entry", "入口应为 public 目录中的 HTML 文件。")
    if private.startswith("public/") or not private.lower().endswith(".json") or private == "manifest.json":
        fail("manifest.json.questionsFile", "私有题目文件应为 public 目录之外的 JSON。")
    return entry, private


def unpack_zip(contents, staging):
    limit = current_app.config["MAX_EXPANDED_BYTES"]
    json_limit = current_app.config["MAX_JSON_BYTES"]
    try:
        with zipfile.ZipFile(BytesIO(contents)) as archive:
            infos = archive.infolist()
            if (
                len(infos) > current_app.config["MAX_ZIP_FILES"]
                or sum(info.file_size for info in infos) > limit
            ):
                fail("archive", "作业包的文件数或解压大小超过上限。", status=413)
            files, seen = {}, set()
            for info in infos:
                name = safe_path(info.filename[:-1] if info.is_dir() else info.filename)
                key = name.casefold()
                if key in seen or stat.S_ISLNK(info.external_attr >> 16) or info.flag_bits & 1:
                    fail(name, "作业包含文件重名、链接或加密条目。")
                seen.add(key)
                if not info.is_dir():
                    files[name] = info
            if "manifest.json" not in files:
                fail("manifest.json", "作业包需要 manifest.json。")
            with archive.open(files.pop("manifest.json")) as file:
                manifest = strict_json(read_upload(file, json_limit, "manifest.json"), "manifest.json")
            entry, private = validate_manifest(manifest)
            if entry not in files or private not in files:
                fail("manifest.json", "清单指定的入口或题目文件不存在。")
            with archive.open(files.pop(private)) as file:
                questions = html_questions(read_upload(file, json_limit, private))
            package = Package(
                manifest["title"].strip(), manifest.get("description", ""), "html", questions, entry[7:]
            )
            for name, info in files.items():
                if not name.startswith("public/") or Path(name).suffix.lower() not in RESOURCE_TYPES:
                    fail(name, "资源位置或文件类型不受支持。")
                with archive.open(info) as file:
                    entry_asset = write_asset(
                        staging, name[7:], file, min(info.file_size, limit), info.file_size
                    )
                limit -= entry_asset["size"]
                package.assets.append(entry_asset)
            return package
    except (zipfile.BadZipFile, NotImplementedError, RuntimeError, UnicodeError, EOFError, OSError):
        fail("archive", "ZIP 无法读取或使用了不支持的压缩格式。")


def html_questions(content, paired=False):
    value = strict_json(content, "questions.json")
    fields = {"questions", "title", "description", "schemaVersion", "renderer"} if paired else {"questions"}
    if not isinstance(value, dict) or set(value) - fields:
        fail("questions.json", "检查私有题目定义的字段。")
    if paired and (
        "schemaVersion" in value
        and (type(value["schemaVersion"]) is not int or value["schemaVersion"] != 1)
        or "renderer" in value
        and value["renderer"] != "html"
    ):
        fail("questions.json", "使用 HWF v1 HTML 私有题目定义。")
    if "title" in value and (
        not isinstance(value["title"], str) or not value["title"].strip() or len(value["title"]) > 160
    ):
        fail("questions.json.title", "请输入有效的作业标题。")
    if "description" in value and (
        not isinstance(value["description"], str) or len(value["description"]) > 12_000
    ):
        fail("questions.json.description", "请输入有效的作业说明。")
    questions = value.get("questions")
    enforce_schema(QUESTIONS, questions, ("questions",))
    validate_questions(questions)
    return value if paired else questions


def read_package(suffix, contents, staging, extra=None):
    if suffix == ".zip":
        return unpack_zip(contents, staging)
    if suffix in {".html", ".htm"}:
        if extra is None:
            fail("questions.json", "单个 HTML 文件需要配套私有题目定义。")
        try:
            if not contents.decode("utf-8-sig").strip():
                raise ValueError
        except (UnicodeError, ValueError):
            fail("index.html", "请选择有效的 UTF-8 HTML 文件。")
        definition = html_questions(extra, paired=True)
        asset = write_asset(staging, "index.html", BytesIO(contents), len(contents))
        return Package(
            definition.get("title", "HTML 交互作业").strip(),
            definition.get("description", ""),
            "html",
            definition["questions"],
            "index.html",
            [asset],
        )
    if suffix != ".json":
        fail("file", "请选择 JSON、ZIP 或 HTML 作业。")
    return read_native(strict_json(contents, "file"))


def read_native(value):
    version = value.get("schemaVersion") if isinstance(value, dict) else None
    if type(version) is not int or version not in (1, 2):
        fail("schemaVersion", "原生作业使用整数版本号 1 或 2。")
    enforce_schema(NATIVE if version == 1 else V2_NATIVE, value)
    validate_questions(value["questions"], version=version)
    return Package(
        value["title"].strip(), value.get("description", ""), "native", value["questions"],
        schema_version=version, description_format=value.get("descriptionFormat"),
    )


KNOWLEDGE_LIMIT = 8
KNOWLEDGE_LENGTH = 40


def knowledge_points(values):
    """A question's knowledge points: trimmed, inner spaces collapsed, duplicates and blanks dropped, order kept."""
    seen, result = set(), []
    for value in values or []:
        name = " ".join(str(value).split())
        if name and name.casefold() not in seen:
            seen.add(name.casefold())
            result.append(name)
    if len(result) > KNOWLEDGE_LIMIT or any(len(name) > KNOWLEDGE_LENGTH for name in result):
        raise ValueError(f"每题最多 {KNOWLEDGE_LIMIT} 个知识点，每个不超过 {KNOWLEDGE_LENGTH} 个字符。")
    return result
