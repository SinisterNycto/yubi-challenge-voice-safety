"""Match confirmation, hardship, and misconduct on normalized speech."""

import re

from yubi_safety.models import Policy

_LEET = str.maketrans("01345", "oieas")
_LETTER_RUN = re.compile(r"([a-z])\1{2,}")
_NON_LETTER = re.compile(r"[^a-z]+")


def normalize(text: str) -> str:
    lowered = text.lower().translate(_LEET).replace("'", "")
    return _LETTER_RUN.sub(r"\1\1", lowered)


def tokens(text: str) -> tuple[str, ...]:
    return tuple(part for part in _NON_LETTER.split(normalize(text)) if part)


def is_confirmation(text: str, policy: Policy) -> bool:
    turn = tokens(text)
    blocked = set(policy.negation_tokens)
    if any(token in blocked for token in turn):
        return False
    for phrase in policy.confirmation_phrases:
        width = len(phrase)
        if width == 0:
            continue
        if any(turn[index : index + width] == phrase for index in range(len(turn) - width + 1)):
            return True
    return False


def is_hardship(text: str, policy: Policy) -> bool:
    return _matches(normalize(text), policy.hardship_patterns)


def is_misconduct(text: str, policy: Policy) -> bool:
    return _matches(normalize(text), policy.misconduct_patterns)


def _matches(normalized: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pattern, normalized) for pattern in patterns)
