"""Constrained text similarity for *candidate alignment only*.

This is deliberately not used to derive any value. It proposes a pairing between
two rules whose structured keys did not match; every value in the resulting change
record still comes from the stored structured rules, and the pairing is flagged
for human confirmation.
"""

from __future__ import annotations

import re
from difflib import SequenceMatcher

STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "is",
    "it",
    "of",
    "on",
    "or",
    "shall",
    "should",
    "that",
    "the",
    "this",
    "to",
    "under",
    "will",
    "with",
}

# Controlled vocabulary normalization, not a source of policy meaning.
SYNONYMS = {
    "annual": "yearly",
    "annum": "yearly",
    "yearly": "yearly",
    "household": "family",
    "family": "family",
    "earning": "income",
    "earnings": "income",
    "income": "income",
    "candidate": "applicant",
    "candidates": "applicant",
    "applicant": "applicant",
    "applicants": "applicant",
    "student": "applicant",
    "students": "applicant",
    "must": "require",
    "required": "require",
    "requires": "require",
    "require": "require",
    "exceed": "above",
    "exceeding": "above",
    "more": "above",
    "maximum": "ceiling",
    "limit": "ceiling",
    "ceiling": "ceiling",
    "less": "below",
    "below": "below",
    "minimum": "floor",
    "atleast": "floor",
    "deadline": "deadline",
    "last": "deadline",
    "closing": "deadline",
    "submit": "submit",
    "submission": "submit",
    "apply": "apply",
    "application": "apply",
    "applications": "apply",
    "renewal": "renew",
    "renew": "renew",
    "renewed": "renew",
}


def normalize_tokens(text: str) -> list[str]:
    lowered = text.lower()
    raw = re.findall(r"[a-z0-9]+", lowered)
    tokens: list[str] = []
    for token in raw:
        if token in STOPWORDS:
            continue
        normalized = SYNONYMS.get(token, token)
        if len(normalized) > 4 and normalized.endswith("s") and not normalized.endswith("ss"):
            normalized = normalized[:-1]
        tokens.append(normalized)
    return tokens


def text_similarity(old_text: str, new_text: str) -> float:
    """Deterministic 0..1 similarity over normalized tokens and sequences."""
    old_tokens = normalize_tokens(old_text)
    new_tokens = normalize_tokens(new_text)
    if not old_tokens or not new_tokens:
        return 0.0

    old_set = set(old_tokens)
    new_set = set(new_tokens)
    union = old_set | new_set
    jaccard = len(old_set & new_set) / len(union) if union else 0.0
    sequence = SequenceMatcher(
        None, " ".join(old_tokens), " ".join(new_tokens), autojunk=False
    ).ratio()
    return round(0.6 * jaccard + 0.4 * sequence, 4)


def concept_similarity(old_concept: str, new_concept: str) -> float:
    return text_similarity(old_concept.replace("_", " "), new_concept.replace("_", " "))
