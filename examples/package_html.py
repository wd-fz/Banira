from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

base = Path(__file__).resolve().parent
with ZipFile(base / "conditional-branches.zip", "w", ZIP_DEFLATED) as archive:
    for path in sorted((base / "html").rglob("*")):
        if path.is_file():
            archive.write(path, path.relative_to(base / "html").as_posix())
