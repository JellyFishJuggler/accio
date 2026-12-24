"""Deterministic checks for explicit user confirmation. Prompts never decide this."""

import re

# Words that mean the user did not clearly confirm this exact preview.
_NEGATIVE_WORDS = {
    "no",
    "nope",
    "not",
    "dont",
    "don't",
    "never",
    "wait",
    "cancel",
    "stop",
    "change",
    "swap",
    "replace",
    "remove",
    "instead",
    "actually",
    "but",
    "hold",
    "later",
    "yet",
    "make",
}

# Exact short replies that are clear confirmations.
_EXACT_YES = {
    "yes",
    "y",
    "yeah",
    "yep",
    "yup",
    "ok",
    "okay",
    "sure",
    "confirm",
    "confirmed",
    "yes please",
    "yes confirm",
    "please confirm",
    "confirm the order",
    "confirm order",
    "place order",
    "place the order",
    "place it",
    "order it",
    "go ahead",
    "do it",
    "yes place it",
    "yes place the order",
    "yes place order",
    "yes go ahead",
    "yes do it",
    "yes order it",
    "yes confirm the order",
    "confirm high value",
    "yes confirm high value",
}

_MORE_WORDS = {
    "yes",
    "yeah",
    "yep",
    "ok",
    "okay",
    "sure",
    "confirm",
    "confirmed",
    "place",
    "order",
    "it",
    "the",
    "please",
    "go",
    "ahead",
    "do",
    "that",
    "this",
    "now",
    "high",
    "value",
    "total",
}


def _normalize(text: str) -> str:
    text = text.strip().lower()
    text = re.sub(r"[^a-z0-9'\s]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_explicit_yes(text: str) -> bool:
    """True only for a short, clear yes with no doubt or change request."""
    norm = _normalize(text)
    if not norm or len(norm) > 60:
        return False
    words = norm.split()
    if any(word in _NEGATIVE_WORDS for word in words):
        return False
    if norm in _EXACT_YES:
        return True
    # Allow a short affirmative that adds only confirmation words.
    if words[0] in {"yes", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm"}:
        return all(word in _MORE_WORDS for word in words)
    return False
