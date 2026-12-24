"""Find allergy statements in chat text so code can add them to the profile.

Allergies are only added, never removed. Text matching keeps this stronger than
asking the model to remember an allergy.
"""

import re

# Dataset allergen names and common words users say for them.
SYNONYMS = {
    "peanut": "peanut",
    "peanuts": "peanut",
    "dairy": "dairy",
    "milk": "dairy",
    "cheese": "dairy",
    "gluten": "gluten",
    "wheat": "gluten",
    "egg": "egg",
    "eggs": "egg",
    "soy": "soy",
    "soya": "soy",
    "shellfish": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
    "shrimp": "shellfish",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree_nut": "tree_nut",
    "treenut": "tree_nut",
    "nuts": "tree_nut",
    "nut": "tree_nut",
    "almond": "tree_nut",
    "almonds": "tree_nut",
    "cashew": "tree_nut",
    "cashews": "tree_nut",
}

_DELIMITER = re.compile(r"[,.;!?]|\b(?:and|but|please|or|for|with|under|that|which|i|my)\b")
_ALLERGIC_PATTERNS = [
    re.compile(r"(?:i(?:'m| am)|im)\s+allergic\s+to\s+([a-z_ ]+)"),
    re.compile(r"(?:allergic|allergy)\s+to\s+([a-z_ ]+)"),
]
# "no peanuts", "without dairy", "avoid soy", "free of gluten".
_AVOID_PATTERN = re.compile(r"(?:no|without|avoid|free\s+of)\s+([a-z_ ]+)")
# "gluten free", "egg-free".
_FREE_PATTERN = re.compile(r"\b([a-z_]+)[- ]free\b")

_STOPWORDS = {"a", "an", "the", "any", "some", "all", "food", "foods"}


def _known_from_phrase(phrase: str, *, allow_unknown: bool) -> list[str]:
    phrase = _DELIMITER.split(phrase.strip())[0].strip()
    if not phrase:
        return []
    found: list[str] = []
    if phrase in SYNONYMS:
        found.append(SYNONYMS[phrase])
    else:
        words = [word for word in phrase.split() if word]
        # Try pairs first ("tree nuts"), then single words.
        index = 0
        while index < len(words):
            if index + 1 < len(words) and f"{words[index]} {words[index + 1]}" in SYNONYMS:
                found.append(SYNONYMS[f"{words[index]} {words[index + 1]}"])
                index += 2
                continue
            word = words[index]
            if word in SYNONYMS:
                found.append(SYNONYMS[word])
            elif allow_unknown and word not in _STOPWORDS and word.isalpha():
                found.append(word.rstrip("s") if len(word) > 3 and word.endswith("s") else word)
            index += 1
    return found


def extract_allergens(text: str) -> list[str]:
    lower = text.lower()
    found: list[str] = []
    for pattern in _ALLERGIC_PATTERNS:
        for match in pattern.finditer(lower):
            phrase = _DELIMITER.split(lower[match.start(1) :])[0]
            found.extend(_known_from_phrase(phrase, allow_unknown=True))
    for match in _AVOID_PATTERN.finditer(lower):
        phrase = _DELIMITER.split(lower[match.start(1) :])[0]
        found.extend(_known_from_phrase(phrase, allow_unknown=False))
    for match in _FREE_PATTERN.finditer(lower):
        found.extend(_known_from_phrase(match.group(1), allow_unknown=False))
    # Keep order, drop duplicates.
    return list(dict.fromkeys(found))
