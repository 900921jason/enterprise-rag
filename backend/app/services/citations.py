"""Post-hoc citation attribution.

Small local models (qwen2.5:1.5b) ignore "cite [n]" instructions most of the
time (3% of answers in our evaluation), so citations are attached
deterministically after generation: each answer sentence is matched to the
source passage that contains the largest share of its tokens, and cited only
when that share is high enough.  Citations the model wrote itself are kept.
This is also checkable: the evaluation measures whether the cited passage
comes from the document that really holds the answer.
"""

import re

from app.services.text import tokens

_SENTENCE = re.compile(r"[^。！？!?\n]+(?:[。！？!?]+|\n|$)")
_CITED = re.compile(r"\[\d+\]")
MIN_OVERLAP = 0.5  # share of the sentence's tokens that must appear in the passage


def _overlap(sentence_tokens: set[str], passage_tokens: set[str]) -> float:
    return len(sentence_tokens & passage_tokens) / len(sentence_tokens) if sentence_tokens else 0.0


def attribute(answer: str, passages: list[str]) -> tuple[str, list[int]]:
    """Return (answer with [n] markers, sorted list of cited passage numbers, 1-based)."""
    if not passages or not answer.strip():
        return answer, []
    passage_tokens = [set(tokens(p)) for p in passages]
    out: list[str] = []
    cited: set[int] = {int(m[1:-1]) for m in _CITED.findall(answer) if 1 <= int(m[1:-1]) <= len(passages)}
    for m in _SENTENCE.finditer(answer):
        sentence = m.group(0)
        body = sentence.rstrip("。！？!?\n")
        tail = sentence[len(body) :]
        if _CITED.search(body) or not body.strip():
            out.append(sentence)
            continue
        st = set(tokens(_CITED.sub("", body)))
        scores = [_overlap(st, pt) for pt in passage_tokens]
        best = max(range(len(scores)), key=scores.__getitem__)
        if scores[best] >= MIN_OVERLAP:
            cited.add(best + 1)
            out.append(f"{body}[{best + 1}]{tail}")
        else:
            out.append(sentence)
    return "".join(out), sorted(cited)
