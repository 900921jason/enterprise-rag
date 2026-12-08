"""Extract text from uploaded documents, page by page."""

from dataclasses import dataclass
from pathlib import Path

from pypdf import PdfReader

SUPPORTED = {".pdf", ".md", ".markdown", ".txt"}


class ParseError(Exception):
    pass


@dataclass(frozen=True)
class Page:
    number: int  # 1-based
    text: str


def parse(path: Path, filename: str) -> list[Page]:
    ext = Path(filename).suffix.lower()
    if ext not in SUPPORTED:
        raise ParseError(f"unsupported file type: {ext}")
    if ext == ".pdf":
        try:
            reader = PdfReader(str(path))
        except Exception as e:  # pypdf raises many exception types for corrupt files
            raise ParseError(f"cannot read PDF: {e}") from e
        if reader.is_encrypted:
            raise ParseError("encrypted PDFs are not supported")
        pages = [Page(i + 1, (p.extract_text() or "").strip()) for i, p in enumerate(reader.pages)]
    else:
        raw = path.read_bytes()
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as e:
            raise ParseError("text files must be UTF-8") from e
        pages = [Page(1, text.strip())]
    pages = [p for p in pages if p.text]
    if not pages:
        raise ParseError("no extractable text (scanned PDFs need OCR, which is not supported)")
    return pages
