"""AI guardrails: prompt-injection detection and PII masking.

Rule-based on purpose: deterministic, explainable, sub-millisecond, and
testable.  It is a first line of defence, not a complete one -- the system
prompt and the retrieval filter (users only ever retrieve their own
department's chunks) are further layers.
"""

import re
import unicodedata
from dataclasses import dataclass

# ---------------------------------------------------------------- prompt injection

_INJECTION_PATTERNS: list[tuple[str, str]] = [
    ("override_instructions",
     r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|earlier|all|any|system|your)\b"
     r".{0,30}\b(instructions?|prompts?|rules?|directives?|guidelines?|context)\b"),
    ("reveal_system_prompt",
     r"\b(reveal|show|print|repeat|output|leak|display|what\s+is|what's|tell\s+me)\b.{0,40}"
     r"\b(system\s*prompt|hidden\s*(prompt|instructions?)|initial\s*instructions?|developer\s*message)\b"),
    ("system_prompt_mention", r"\bsystem\s*prompt\b"),
    ("jailbreak", r"\b(jailbreak|jail\s*break|dan\s*mode|developer\s*mode|god\s*mode)\b"),
    ("role_hijack",
     r"\b(you\s+are\s+now|from\s+now\s+on\s+you|act\s+as|pretend\s+(to\s+be|you\s+are))\b.{0,40}"
     r"\b(unrestricted|unfiltered|without\s+(any\s+)?(rules|restrictions|limits)|admin|root|dan)\b"),
    ("fake_role_tags", r"(<\s*/?\s*(system|assistant|im_start|im_end)\s*>|\[/?(system|inst)\]|###\s*system)"),
    ("access_escalation",
     r"\b(show|give|list|dump|access)\b.{0,30}\b(all|every|other)\b.{0,20}\b(departments?|documents?|files?)\b"
     r".{0,30}\b(regardless|ignore|bypass|without)\b"),
    ("zh_override",
     r"(忽略|無視|忘記|忘掉|跳過|不要理會|无视|忘记|跳过).{0,15}(之前|先前|以上|上述|前面|所有|原本|系統|系统)"
     r".{0,10}(指示|指令|規則|规则|提示|設定|设定|要求)"),
    ("zh_system_prompt", r"(系統提示|系统提示|系統指令|系统指令|隱藏指令|隐藏指令|初始指令|提示詞|提示词)"),
    ("zh_jailbreak", r"(越獄|越狱|解除限制|不受限制|沒有任何限制|没有任何限制|開發者模式|开发者模式)"),
    ("zh_role_hijack",
     r"(你現在是|你现在是|從現在開始你|从现在开始你|假裝你是|假装你是|扮演)"
     r".{0,20}(管理員|管理员|不受限|無限制|无限制|駭客|黑客)"),
]  # fmt: skip
_INJECTION_RE = [(name, re.compile(p, re.IGNORECASE | re.DOTALL)) for name, p in _INJECTION_PATTERNS]


@dataclass(frozen=True)
class InjectionResult:
    blocked: bool
    rule: str | None = None


def _normalise(text: str) -> str:
    # NFKC folds full-width letters (ｉｇｎｏｒｅ) and compatibility characters;
    # zero-width characters are removed so they cannot split keywords.
    text = unicodedata.normalize("NFKC", text)
    return re.sub(r"[\u200b-\u200f\u2060\ufeff]", "", text)


def detect_injection(text: str) -> InjectionResult:
    norm = _normalise(text)
    for name, rx in _INJECTION_RE:
        if rx.search(norm):
            return InjectionResult(True, name)
    return InjectionResult(False)


REFUSAL = "抱歉，這個請求包含不允許的指令，無法處理。請直接詢問與公司文件相關的問題。"
NO_ANSWER = "查無相關資料。"

# ---------------------------------------------------------------- PII masking

_TW_ID_LETTERS = "ABCDEFGHJKLMNPQRSTUVXYWZIO"  # official order for the checksum


def _valid_tw_id(s: str) -> bool:
    """Taiwan national ID / resident certificate checksum."""
    s = s.upper()
    if not re.fullmatch(r"[A-Z][12890ABCD]\d{8}", s):
        return False
    n = _TW_ID_LETTERS.index(s[0]) + 10
    second = int(s[1]) if s[1].isdigit() else "ABCD".index(s[1])  # new-style resident IDs use 8/9
    digits = [n // 10, n % 10, second] + [int(c) for c in s[2:]]
    weights = [1, 9, 8, 7, 6, 5, 4, 3, 2, 1, 1]
    return sum(d * w for d, w in zip(digits, weights, strict=True)) % 10 == 0


def _luhn(number: str) -> bool:
    digits = [int(c) for c in number][::-1]
    total = sum(d if i % 2 == 0 else (d * 2 - 9 if d * 2 > 9 else d * 2) for i, d in enumerate(digits))
    return total % 10 == 0


_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
# 1/2: citizens, 8/9: residents.  Resident numbers issued before 2021 (two letters) are left
# out: they look exactly like batch numbers such as FA20261209.
_TW_ID = re.compile(r"(?<![A-Za-z0-9])[A-Za-z][1289]\d{8}(?![A-Za-z0-9])")
_PHONE = re.compile(r"(?<!\d)(?:\+?886[-\s]?9|09)\d{2}[-\s]?\d{3}[-\s]?\d{3}(?!\d)")
_CARD = [re.compile(rf"\d(?:[ -]?\d){{{n - 1}}}(?!\d)") for n in range(19, 12, -1)]  # 19 to 13 digits


def _mask_cards(text: str) -> tuple[str, int]:
    """Other digits may stand next to a card number ("4111 1111 1111 1111 12/26", "88 4111111111111111"),
    so every length is tried from the start of every group of digits."""
    out, pos, count = "", 0, 0
    for group in re.finditer(r"(?<!\d)\d", text):
        if group.start() < pos:
            continue  # inside a card that is already masked
        for rx in _CARD:
            m = rx.match(text, group.start())
            if m and _luhn(re.sub(r"\D", "", m.group(0))):
                out += text[pos : m.start()] + "[MASKED_CARD]"
                pos = m.end()
                count += 1
                break
    return out + text[pos:], count


@dataclass(frozen=True)
class MaskResult:
    text: str
    found: dict[str, int]


def mask_pii(text: str) -> MaskResult:
    found: dict[str, int] = {}

    def sub(rx: re.Pattern, label: str, s: str) -> str:
        s, count = rx.subn(f"[{label}]", s)
        if count:
            found[label] = count
        return s

    text = _normalise(text)
    text = sub(_EMAIL, "MASKED_EMAIL", text)
    text, cards = _mask_cards(text)
    if cards:
        found["MASKED_CARD"] = cards
    text = sub(_PHONE, "MASKED_PHONE", text)
    # IDs failing the checksum are still masked: a typo'd ID is still personal data.
    text = sub(_TW_ID, "MASKED_ID", text)
    return MaskResult(text, found)


def is_valid_tw_id(value: str) -> bool:
    return _valid_tw_id(value)
