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
        texts = [p.extract_text() or "" for p in reader.pages]
    else:
        raw = path.read_bytes()
        try:
            texts = [raw.decode("utf-8")]
        except UnicodeDecodeError as e:
            raise ParseError("text files must be UTF-8") from e
    # PostgreSQL cannot store NUL characters, which some PDFs contain.
    pages = [Page(i, t.replace("\x00", "").strip()) for i, t in enumerate(texts, 1)]
    pages = [p for p in pages if p.text]
    if not pages:
        raise ParseError("no extractable text (scanned PDFs need OCR, which is not supported)")
    return pages
