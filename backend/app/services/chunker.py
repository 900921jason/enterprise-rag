"""Recursive character text splitter (chunk_size=500, overlap=50 by default).

Splits on the coarsest separator that yields pieces small enough (paragraph,
line, sentence, word, character), then packs pieces into chunks of at most
`chunk_size` characters, carrying `overlap` characters of context over.
"""

SEPARATORS = ["\n\n", "\n", "。", "！", "？", ". ", "! ", "? ", "；", "; ", "，", ", ", " ", ""]


def _split(text: str, size: int, separators: list[str]) -> list[str]:
    if len(text) <= size:
        return [text]
    sep = next((s for s in separators if s == "" or s in text), "")
    if sep == "":
        return [text[i : i + size] for i in range(0, len(text), size)]
    rest = separators[separators.index(sep) + 1 :]
    parts = text.split(sep)
    out: list[str] = []
    for i, part in enumerate(parts):
        piece = part + (sep if i < len(parts) - 1 else "")  # keep the separator with its text
        if len(piece) > size:
            out.extend(_split(piece, size, rest))
        elif piece:
            out.append(piece)
    return out


def chunk_text(text: str, chunk_size: int = 500, overlap: int = 50) -> list[str]:
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")
    pieces = _split(text.strip(), chunk_size - overlap, SEPARATORS)
    chunks: list[str] = []
    current = ""
    for piece in pieces:
        if len(current) + len(piece) <= chunk_size:
            current += piece
            continue
        if current.strip():
            chunks.append(current.strip())
        tail = current[-overlap:] if overlap else ""
        current = tail + piece
    if current.strip():
        chunks.append(current.strip())
    return chunks
