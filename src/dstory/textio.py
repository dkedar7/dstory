"""Reading the files an author saves (#96).

dstory writes UTF-8 without a byte-order mark. An editor or a shell may save
the file back another way: Windows PowerShell 5.1 writes a mark with
`Set-Content -Encoding utf8` and UTF-16 with `>`, and Excel's plain "CSV" is
Windows-1252. These helpers read what can be read without a guess and refuse
the rest with the file's name and what to do, in place of a codec error.
"""
from __future__ import annotations

import codecs
from pathlib import Path
from typing import Optional

_UTF16_MARKS = (b"\xff\xfe", b"\xfe\xff")


class NotUTF8(ValueError):
    """A project file that is not UTF-8 text (or UTF-16 with its mark)."""


def read_text(path: str | Path) -> str:
    """The text of a project file (data.json, index.html, a scene script, a
    stylesheet) however an editor saved it: UTF-8 with or without a
    byte-order mark, or UTF-16 with its mark. Line endings come back as
    "\\n", as `Path.read_text` gives them. Anything else raises NotUTF8, a
    ValueError that names the file and the byte."""
    path = Path(path)
    data = path.read_bytes()
    try:
        text = data.decode("utf-16" if data.startswith(_UTF16_MARKS) else "utf-8-sig")
    except UnicodeDecodeError as e:
        raise NotUTF8(
            f"{path} is not saved as UTF-8 (byte 0x{data[e.start]:02x} at position {e.start}). "
            "Save it as UTF-8 and run the command again.") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _decodes(path: Path, encoding: str) -> bool:
    decoder = codecs.getincrementaldecoder(encoding)()
    try:
        with path.open("rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                decoder.decode(chunk)
            decoder.decode(b"", final=True)
    except UnicodeDecodeError:
        return False
    return True


def table_encoding(path: str | Path) -> tuple[str, Optional[str]]:
    """(encoding, note) for a delimited data file. UTF-8, with or without a
    mark, has no note. UTF-16 with its mark and Windows-1252 are read and
    said, since Windows-1252 is an assumption: a file from another code page
    reads without an error and shows the wrong letters. A file that is none
    of these raises ValueError."""
    path = Path(path)
    with path.open("rb") as f:
        start = f.read(4)
    if start.startswith(_UTF16_MARKS):
        return "utf-16", f"Read {path.name} as UTF-16."
    if start.startswith(codecs.BOM_UTF8) or _decodes(path, "utf-8"):
        return "utf-8-sig", None
    if _decodes(path, "cp1252"):
        return "cp1252", (f"Read {path.name} as Windows-1252: it is not UTF-8. If names with "
                          "accents look wrong, save the file as UTF-8.")
    raise ValueError("the file is not UTF-8, UTF-16 or Windows-1252 text. Save it as UTF-8 "
                     "(in Excel: Save As, \"CSV UTF-8\") and run the command again.")
