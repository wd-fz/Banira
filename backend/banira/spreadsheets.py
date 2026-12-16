"""Read bounded .xlsx documents and write every string as an Excel text cell."""

import stat
from datetime import timedelta
from io import BytesIO
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from defusedxml import ElementTree
from defusedxml.common import DefusedXmlException
from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
from openpyxl.utils.exceptions import InvalidFileException

from .common import ApiError
from .jobs import enqueue

MEDIA = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
UPLOAD_LIMIT = 4 * 1024 * 1024
EXPANDED_LIMIT = 16 * 1024 * 1024
HEADERS = {
    "students": ("username", "displayName"),
    "questions": (
        "id", "type", "content", "maxScoreUnits", "answer", "contentFormat", "code",
        "explanation", "knowledgePoints", "difficulty", "chapter", "referenceCode",
    ),
    "options": ("questionId", "id", "text"),
    "blanks": ("questionId", "id", "label", "accepted", "scoreUnits", "trim", "caseSensitive", "ignoreSpaces"),
    "samples": ("questionId", "input", "output"),
    "tests": ("questionId", "input", "output", "scoreUnits"),
}


def schedule_expiry(expires_at):
    # Coalesce cleanup for all imports and exports expiring in the same hour.
    cleanup = expires_at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    enqueue("spreadsheet_expiry", cleanup.strftime("%Y-%m-%dT%H"), {}, available_at=cleanup)


def fail(path, message, status=422):
    raise ApiError(status, "INVALID_SPREADSHEET", "表格文件未通过校验。", {
        "issues": [{"path": path, "message": message}]
    })


def verify_archive(data):
    with ZipFile(BytesIO(data)) as archive:
        files = archive.infolist()
        if len(files) > 100 or sum(info.file_size for info in files) > EXPANDED_LIMIT:
            fail("file", "工作簿解压后超过大小限制。", status=413)
        if len({entry.filename.casefold() for entry in files}) != len(files):
            fail("file", "工作簿包含重复的文件。")
        for entry in files:
            path = entry.filename.casefold()
            if (
                entry.flag_bits & 1 or stat.S_ISLNK(entry.external_attr >> 16)
                or "\\" in path or ":" in path or any(part in {"", ".", ".."} for part in path.rstrip("/").split("/"))
                or entry.compress_type not in {0, 8}
                or "vbaproject" in path or "externallinks/" in path or "embeddings/" in path
            ):
                fail("file", "请移除宏、嵌入对象、外链和加密内容。")
            if path.endswith(".rels"):
                with archive.open(entry) as stream:
                    relations = ElementTree.parse(stream)
                if any(node.get("TargetMode", "").lower() == "external" for node in relations.getroot()):
                    fail("file", "工作簿不得包含外部链接。")


def read(data, allowed, *, single_header=None, max_rows=1000):
    try:
        verify_archive(data)
        workbook = load_workbook(BytesIO(data), read_only=True, data_only=False, keep_links=False)
        try:
            if single_header:
                if len(workbook.sheetnames) != 1 or len(workbook.worksheets) != 1:
                    fail("file", "全校名单只能包含一张工作表。")
            elif not workbook.sheetnames or set(workbook.sheetnames) - allowed:
                fail("file", "工作表名称与模板不符。")
            output = {}
            for sheet in workbook:
                header = single_header or HEADERS[sheet.title]
                if sheet.sheet_state != "visible":
                    fail(sheet.title, "业务工作表应可见。")
                if (sheet.max_row or 0) > max_rows + 1 or (sheet.max_column or 0) > len(header):
                    fail(sheet.title, f"工作表最多支持 {max_rows} 行，列数需符合模板。", status=413)
                sheet.reset_dimensions()
                rows = sheet.iter_rows()
                first = next(rows, ())
                if tuple(cell.value for cell in first) != header or any(cell.data_type in {"f", "e"} for cell in first):
                    fail(sheet.title + "[1]", "表头需与下载的模板一致。")
                records = []
                for number, cells in enumerate(rows, 2):
                    if number > max_rows + 1:
                        fail(sheet.title, f"工作表最多支持 {max_rows} 行。", status=413)
                    if not any(cell.value is not None for cell in cells):
                        continue
                    if any(cell.value is not None for cell in cells[len(header):]):
                        fail(f"{sheet.title}[{number}]", "表格包含模板以外的列。")
                    for cell in cells:
                        if cell.data_type in {"f", "e"}:
                            fail(f"{sheet.title}[{number}]", "工作表只接受值，不接受公式或错误单元格。")
                        if isinstance(cell.value, str) and len(cell.value) > 20_000:
                            fail(f"{sheet.title}[{number}]", "单元格文本过长。")
                    values = [cell.value for cell in cells[:len(header)]]
                    values += [None] * (len(header) - len(values))
                    records.append((number, dict(zip(header, values, strict=True))))
                output[sheet.title] = records
            return output
        finally:
            workbook.close()
    except (BadZipFile, DefusedXmlException, InvalidFileException, KeyError, ValueError, TypeError, OSError, ParseError):
        fail("file", "请选择未加密、符合模板的 .xlsx 工作簿。")


def make(sheets, *, template=False):
    output = BytesIO()
    write_workbook(sheets, output, template=template)
    output.seek(0)
    return output


def write_workbook(sheets, output, *, template=False):
    workbook = Workbook(write_only=True)
    for name, (headers, rows) in sheets.items():
        sheet = workbook.create_sheet(name)
        sheet.freeze_panes = "A2"
        if template:
            # Keep leading zeroes and ensure example input starting with "=" stays text.
            from openpyxl.utils import get_column_letter

            for index, column in enumerate(headers, 1):
                if column not in {"scoreUnits", "maxScoreUnits", "difficulty"}:
                    sheet.column_dimensions[get_column_letter(index)].number_format = "@"
        sheet.append(list(headers))
        for row in rows:
            cells = []
            for value in row:
                if isinstance(value, str):
                    cell = WriteOnlyCell(sheet, value=ILLEGAL_CHARACTERS_RE.sub("\ufffd", value))
                    cell.data_type = "s"
                    cells.append(cell)
                else:
                    cells.append(value)
            sheet.append(cells)
    workbook.save(output)
