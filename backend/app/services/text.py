"""Tokenisation for full-text search that works for English and Chinese.

PostgreSQL's built-in parsers do not segment Chinese, so a whole Chinese
sentence would become one useless token.  We index CJK text as overlapping
character bigrams (the standard approach used by Lucene's CJKAnalyzer) and
Latin text as lower-cased words, then store them with the 'simple' config.
"""

import re

_CJK = r"㐀-䶿一-鿿豈-﫿"
# Identifiers such as E-4012, ETCH-7, PN-77410 or 0912-345 stay one token: splitting them
# at the hyphen makes "ETCH-7" match every "ETCH-n" document.
_IDENT = r"[a-z0-9]+(?:-[a-z0-9]+)+"
_TOKEN = re.compile(rf"{_IDENT}|[{_CJK}]+|[a-z0-9]+")
_IS_IDENT = re.compile(r"(?=.*\d)[a-z0-9]+(?:[-.][a-z0-9]+)*$")
_IS_CJK = re.compile(rf"[{_CJK}]")
_STOP = {
    "a", "an", "and", "are", "as", "at", "be", "by", "can", "do", "does", "for", "from", "how", "i",
    "in", "is", "it", "my", "of", "on", "or", "our", "the", "to", "we", "what", "when", "where",
    "which", "who", "why", "with", "you", "your",
}  # fmt: skip


# Bigrams that come from question phrasing, not content ("是什麼", "多少", "怎麼辦").
# Dropped from queries only: without IDF in ts_rank_cd they would outweigh rare terms.
_QUERY_STOP = {
    "什麼", "是什", "麼意", "意思", "多少", "少錢", "幾個", "幾天", "幾片", "幾月", "幾點", "幾小",
    "怎麼", "麼辦", "麼處", "如何", "哪一", "一個", "哪個", "是多", "嗎？", "可以", "以用", "應該",
    "該怎", "要怎", "要誰", "誰核", "請問", "的是", "是哪", "多久", "久要", "要做", "做一", "一次",
}  # fmt: skip


def tokens(text: str) -> list[str]:
    out: list[str] = []
    for m in _TOKEN.finditer(text.lower()):
        t = m.group(0)
        if _IS_CJK.match(t):
            out.extend([t] if len(t) == 1 else [t[i : i + 2] for i in range(len(t) - 1)])
        elif t not in _STOP and len(t) > 1:
            out.append(t)
    return out


def index_text(text: str) -> str:
    """Text to feed to to_tsvector('simple', ...)."""
    return " ".join(tokens(text))


def _query_tokens(text: str) -> list[str]:
    seen: list[str] = []
    for t in tokens(text):
        if t not in seen and t not in _QUERY_STOP:
            seen.append(t)
    return seen[:64]


def _quote(t: str) -> str:
    # Tokens only contain [a-z0-9-] or CJK characters; quoting keeps "-" literal in
    # to_tsquery, and the query is passed as a bound parameter, never formatted into SQL.
    return f"'{t}'"


def tsquery(text: str) -> str | None:
    """OR-query over the distinct content tokens of the question."""
    return " | ".join(_quote(t) for t in _query_tokens(text)) or None


def identifier_tsquery(text: str) -> str | None:
    """OR-query over identifier-like tokens (contain a digit: E-4012, PN-77410, 2026).
    A chunk that contains one gets a ranking bonus."""
    ids = [t for t in _query_tokens(text) if _IS_IDENT.match(t)]
    return " | ".join(_quote(t) for t in ids) or None
