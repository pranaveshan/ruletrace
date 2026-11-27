"""Deterministic candidate rule identification.

This extractor is intentionally conservative. It recognises explicitly stated
conditions in page text, preserves the exact clause as evidence, and marks a
candidate ``needs_review`` when the wording is discretionary, cross-referenced,
relative, or lacks a parseable value. It never fills a missing threshold or date.

The module is a pure function of page text: no network, no model call, no database
access. Its identifier is recorded on every run so historical output is attributable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.modules.rules.values import (
    AMOUNT_RE,
    education_matches,
    find_date,
    parse_amount,
)
from app.modules.rules.vocabulary import CATEGORIES, CategorySpec

RELATIVE_DATE_RE = re.compile(
    r"\bwithin\s+\d+\s+(?:days?|weeks?|months?)|"
    r"\b\d+\s+(?:days?|weeks?|months?)\s+(?:from|after|of)\b",
    re.IGNORECASE,
)
DISCRETIONARY_RE = re.compile(
    r"\b(may|might|subject to|as notified|at the discretion|if any|as applicable|"
    r"from time to time|depending on)\b",
    re.IGNORECASE,
)
CROSS_REFERENCE_RE = re.compile(
    r"\b(as per|refer to|annexure|appendix|guidelines?|circular dated|notification dated)\b",
    re.IGNORECASE,
)
INCOME_RE = re.compile(r"\b(income|earnings|remuneration)\b", re.IGNORECASE)
AGE_RE = re.compile(r"\b(age|aged)\b", re.IGNORECASE)
MARKS_RE = re.compile(r"\b(marks|percentage|percent|aggregate)\b", re.IGNORECASE)
EDUCATION_RE = re.compile(
    r"\b(passed|completed|qualification|qualified|class|matriculation|10\+2|diploma|"
    r"graduat\w*|bachelor\w*|degree|post[- ]?graduat\w*|master\w*)\b",
    re.IGNORECASE,
)
CATEGORY_RE = re.compile(r"\b(SC|ST|OBC|EWS|PWD|PwD|MINORITY)\b", re.IGNORECASE)
CATEGORY_CONTEXT_RE = re.compile(
    r"\b(category|categories|reserved|reservation|belong|belongs|community)\b", re.IGNORECASE
)
COURSE_RE = re.compile(r"\b(course|courses|programme|program)\b", re.IGNORECASE)
INSTITUTION_RE = re.compile(
    r"\b(institution|institutions|college|university|institute)\b", re.IGNORECASE
)
DOCUMENT_VERB_RE = re.compile(r"\b(submit|attach|upload|produce|enclose|provide)\b", re.IGNORECASE)
DOCUMENT_NOUN_RE = re.compile(
    r"\b(certificate|marksheet|mark sheet|document|documents|proof|card|receipt|"
    r"affidavit|declaration|transcript|domicile|caste)\b",
    re.IGNORECASE,
)
RENEWAL_RE = re.compile(r"\b(renew|renewal|renewed)\b", re.IGNORECASE)
BENEFIT_RE = re.compile(
    r"\b(scholarship|benefit|grant|stipend|financial assistance|amount)\b", re.IGNORECASE
)

OPENING_RE = re.compile(
    r"\b(applications?|portal|registration)\b.{0,40}?"
    r"\b(open|opens|opening|start|starts|begin|begins|commence)\b|"
    r"\bapply\s+from\b",
    re.IGNORECASE,
)
DEADLINE_RE = re.compile(
    r"\b(last\s+date|deadline|closing\s+date|on\s+or\s+before|not\s+later\s+than|"
    r"apply\s+(?:online\s+)?(?:by|before)|submit.{0,40}\bby)\b",
    re.IGNORECASE,
)

MAX_QUOTE = 1000

# Periods inside currency abbreviations and decimals must not terminate a
# sentence; official notifications commonly write "Rs. 2,00,000". The sentinel
# is one character long, so source offsets remain valid.
_PROTECTED_PERIOD = "\u2024"
_DECIMAL_PERIOD_RE = re.compile(r"(?<=\d)\.(?=\d)")
_LATIN_ABBREVIATION_RE = re.compile(r"\b(?:i\.e|e\.g|w\.e\.f)\.", re.IGNORECASE)
_ABBREVIATION_PERIOD_RE = re.compile(
    r"\b(?:Rs|INR|No|Sr|Smt|Shri|Dr|Prof|viz|Govt|Ltd)\.", re.IGNORECASE
)


@dataclass(frozen=True)
class PageText:
    page_no: int
    text: str


@dataclass(frozen=True)
class Proposal:
    category: str
    fact: str
    op: str
    modality: str
    confidence: float
    ambiguity_flags: tuple[str, ...]
    quote: str
    page_no: int
    char_start: int
    char_end: int
    rationale: str
    value: dict[str, Any] | None = None
    range: dict[str, Any] | None = None
    extra_scope: dict[str, Any] = field(default_factory=dict)

    def logic_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "fact": self.fact,
            "op": self.op,
            "modality": self.modality,
            "source_kind": "text",
        }
        if self.value is not None:
            payload["value"] = self.value
        if self.range is not None:
            payload["range"] = self.range
        return payload

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "fact": self.fact,
            "op": self.op,
            "modality": self.modality,
            "confidence": self.confidence,
            "ambiguity_flags": list(self.ambiguity_flags),
            "quote": self.quote,
            "page_no": self.page_no,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "rationale": self.rationale,
            "value": self.value,
            "range": self.range,
            "scope": self.extra_scope,
        }


def _spec(category: str) -> CategorySpec:
    return CATEGORIES[category]


def _sentences(text: str) -> list[tuple[int, str]]:
    protected = _DECIMAL_PERIOD_RE.sub(_PROTECTED_PERIOD, text)
    protected = _LATIN_ABBREVIATION_RE.sub(
        lambda match: match.group(0).replace(".", _PROTECTED_PERIOD), protected
    )
    protected = _ABBREVIATION_PERIOD_RE.sub(
        lambda match: f"{match.group(0)[:-1]}{_PROTECTED_PERIOD}", protected
    )
    result: list[tuple[int, str]] = []
    for match in re.finditer(r"[^.!?]+[.!?]*", protected):
        raw = match.group()
        leading = len(raw) - len(raw.lstrip())
        start = match.start() + leading
        quote = text[start : match.end()].strip()
        if not quote:
            continue
        if len(quote) > MAX_QUOTE:
            quote = quote[:MAX_QUOTE]
        result.append((start, quote))
    return result


def _flags(text: str) -> tuple[list[str], str]:
    flags: list[str] = []
    modality = "mandatory"
    if DISCRETIONARY_RE.search(text):
        flags.append("discretionary_language")
        modality = "discretionary"
    if CROSS_REFERENCE_RE.search(text):
        flags.append("cross_reference")
        modality = "conditional"
    if RELATIVE_DATE_RE.search(text):
        flags.append("relative_date")
    return flags, modality


def _confidence(base: float, flags: list[str]) -> float:
    value = base
    if flags:
        value -= 0.25 * len(flags)
    return max(0.3, round(value, 3))


def _value(
    value_type: str,
    parsed: Any,
    raw: str,
    unit: str | None = None,
) -> dict[str, Any]:
    return {"type": value_type, "parsed": parsed, "raw": raw.strip(), "unit": unit}


def _amount_value(text: str, match: re.Match[str]) -> dict[str, Any] | None:
    parsed = parse_amount(match.group(1), match.group(2))
    if parsed is None:
        return None
    return _value("amount_inr", parsed, match.group(0), "INR")


def _comparison_before(text: str, position: int, default: str = "eq") -> tuple[str, bool]:
    window = text[max(0, position - 70) : position].lower()
    if re.search(r"not exceed|up to|at most|not more than|maximum|within", window):
        return "lte", True
    if re.search(r"below|less than|under", window):
        return "lt", True
    if re.search(r"above|more than|exceeding|greater than", window):
        return "gt", True
    if re.search(r"at least|minimum|not less than", window):
        return "gte", True
    if re.search(r"\blimit\b|\bceiling\b", window):
        return "lte", False
    return default, False


def _income(text: str) -> list[Proposal]:
    if not INCOME_RE.search(text):
        return []
    # "income certificate" is a document obligation, not an income threshold.
    if re.search(
        r"\bincome\s+(?:certificate|proof|document|declaration|affidavit)\b",
        text,
        re.IGNORECASE,
    ) and not AMOUNT_RE.search(text):
        return []
    proposals: list[Proposal] = []
    flags, modality = _flags(text)

    between = re.search(
        r"between\s+((?:Rs\.?|INR|₹)\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:lakh|lac|crore|thousand)?)"
        r"\s+and\s+((?:Rs\.?|INR|₹)\s*[0-9][0-9,]*(?:\.[0-9]+)?\s*(?:lakh|lac|crore|thousand)?)",
        text,
        re.IGNORECASE,
    )
    if between:
        lower_match = AMOUNT_RE.search(between.group(1))
        upper_match = AMOUNT_RE.search(between.group(2))
        if lower_match and upper_match:
            lower = _amount_value(between.group(1), lower_match)
            upper = _amount_value(between.group(2), upper_match)
            if lower and upper:
                proposals.append(
                    _proposal(
                        "income_threshold",
                        "between",
                        text,
                        flags,
                        modality,
                        base=0.9,
                        range_={"lower": lower, "upper": upper},
                        rationale="Explicit income range stated in the clause.",
                    )
                )
                return proposals

    amount = AMOUNT_RE.search(text)
    if amount:
        value = _amount_value(text, amount)
        if value:
            op, explicit = _comparison_before(text, amount.start())
            local_flags = list(flags)
            if not explicit:
                local_flags.append("comparison_implicit")
            proposals.append(
                _proposal(
                    "income_threshold",
                    op,
                    text,
                    local_flags,
                    modality,
                    base=0.9,
                    value=value,
                    rationale="Income amount and comparison stated in the clause.",
                )
            )
            return proposals

    proposals.append(
        _proposal(
            "income_threshold",
            "exists",
            text,
            [*flags, "threshold_missing", "value_unparsed"],
            "conditional",
            base=0.4,
            rationale="Income is mentioned without a parseable threshold; reviewer must supply it.",
        )
    )
    return proposals


def _age(text: str) -> list[Proposal]:
    if not AGE_RE.search(text):
        return []
    flags, modality = _flags(text)
    if re.search(r"\bas\s+(?:on|at)\b|\bon\s+the\s+date\b", text, re.IGNORECASE):
        flags.append("age_reference_date")

    between = re.search(
        r"between\s+(\d{1,3})\s*(?:years?|yrs?)?\s+and\s+(\d{1,3})\s*(?:years?|yrs?)?",
        text,
        re.IGNORECASE,
    )
    if between:
        lower, upper = int(between.group(1)), int(between.group(2))
        if lower <= upper:
            return [
                _proposal(
                    "age_requirement",
                    "between",
                    text,
                    flags,
                    modality,
                    base=0.9,
                    range_={
                        "lower": _value("age_years", lower, between.group(1), "years"),
                        "upper": _value("age_years", upper, between.group(2), "years"),
                    },
                    rationale="Explicit age range stated in the clause.",
                )
            ]

    match = re.search(r"(\d{1,3})\s*(?:years?|yrs?)\b", text, re.IGNORECASE)
    if match:
        age = int(match.group(1))
        op, explicit = _comparison_before(text, match.start(), default="eq")
        local_flags = list(flags)
        if not explicit:
            local_flags.append("comparison_implicit")
        return [
            _proposal(
                "age_requirement",
                op,
                text,
                local_flags,
                modality,
                base=0.9,
                value=_value("age_years", age, match.group(0), "years"),
                rationale="Age value and comparison stated in the clause.",
            )
        ]

    return [
        _proposal(
            "age_requirement",
            "exists",
            text,
            [*flags, "threshold_missing", "value_unparsed"],
            "conditional",
            base=0.4,
            rationale="Age is mentioned without a parseable limit.",
        )
    ]


def _marks(text: str) -> list[Proposal]:
    if not MARKS_RE.search(text):
        return []
    flags, modality = _flags(text)
    match = re.search(r"(\d{1,3}(?:\.\d+)?)\s*(?:%|percent|per cent)", text, re.IGNORECASE)
    if not match:
        match = re.search(r"(\d{1,3}(?:\.\d+)?)\s*marks", text, re.IGNORECASE)
    if not match:
        return [
            _proposal(
                "minimum_marks",
                "exists",
                text,
                [*flags, "threshold_missing", "value_unparsed"],
                "conditional",
                base=0.4,
                rationale="Marks are mentioned without a parseable threshold.",
            )
        ]
    try:
        parsed = float(match.group(1))
    except ValueError:
        return []
    op, explicit = _comparison_before(text, match.start())
    local_flags = list(flags)
    if not explicit:
        local_flags.append("comparison_implicit")
    return [
        _proposal(
            "minimum_marks",
            op,
            text,
            local_flags,
            modality,
            base=0.9,
            value=_value("decimal", parsed, match.group(0), "percent"),
            rationale="Marks threshold and comparison stated in the clause.",
        )
    ]


def _education(text: str) -> list[Proposal]:
    if not EDUCATION_RE.search(text):
        return []
    matches = education_matches(text)
    if not matches:
        return []
    found = [code for code, _ in matches]
    raw_parts = [raw for _, raw in matches]
    flags, modality = _flags(text)
    raw = " ".join(raw_parts) if len(raw_parts) == 1 else text
    return [
        _proposal(
            "education_requirement",
            "in",
            text,
            flags,
            modality,
            base=0.85,
            value=_value("enum_set", found, raw),
            rationale="Education level explicitly named in the clause.",
        )
    ]


def _category(text: str) -> list[Proposal]:
    if not CATEGORY_CONTEXT_RE.search(text):
        return []
    found = sorted({match.group(1).upper() for match in CATEGORY_RE.finditer(text)})
    if not found:
        return []
    flags, modality = _flags(text)
    return [
        _proposal(
            "category_condition",
            "in",
            text,
            flags,
            modality,
            base=0.85,
            value=_value("enum_set", found, text),
            rationale="Category abbreviation explicitly named in the clause.",
        )
    ]


def _capture_after(text: str, patterns: tuple[str, ...]) -> str | None:
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if not match:
            continue
        captured = match.group(1).strip(" :-\t")
        captured = re.split(r"(?<=[.;])\s", captured)[0].strip(" .;,")
        if 2 <= len(captured) <= 300:
            return captured
    return None


def _courses(text: str) -> list[Proposal]:
    if not COURSE_RE.search(text):
        return []
    captured = _capture_after(
        text,
        (
            r"\b(?:eligible\s+)?courses?\s*[:\-]\s*(.+)",
            r"\b(?:must|should)\s+(?:be\s+)?(?:enrolled|admitted|studying)\s+in\s+(.+)",
            r"\bonly\s+(?:for\s+)?(?:students?|applicants?)\s+(?:of|from)\s+(?:the\s+)?(?:course\s+)?(.+)",
            r"\bcourse(?:s)?\s+(?:named|called)\s+(.+)",
        ),
    )
    if captured is None:
        return []
    flags, modality = _flags(text)
    return [
        _proposal(
            "eligible_courses",
            "matches_text",
            text,
            flags,
            modality,
            base=0.75,
            value=_value("free_text", captured, captured),
            rationale="Course name captured from the clause without expansion.",
        )
    ]


def _institutions(text: str) -> list[Proposal]:
    if not INSTITUTION_RE.search(text):
        return []
    captured = _capture_after(
        text,
        (
            r"\b(?:recognised|recognized|approved)\s+(?:institutions?|colleges?|universit(?:y|ies))\s*[:\-]\s*(.+)",
            r"\b(?:enrolled|admitted|studying)\s+(?:at|in)\s+(.+)",
            r"\b(?:institution|college|university|institute)\s+(?:named|called)\s+(.+)",
            r"\bonly\s+(?:institutions?|colleges?|universit(?:y|ies))\s*[:\-]\s*(.+)",
        ),
    )
    if captured is None:
        return []
    flags, modality = _flags(text)
    return [
        _proposal(
            "eligible_institutions",
            "matches_text",
            text,
            flags,
            modality,
            base=0.75,
            value=_value("free_text", captured, captured),
            rationale="Institution name captured from the clause without expansion.",
        )
    ]


def _documents(text: str) -> list[Proposal]:
    if not (DOCUMENT_VERB_RE.search(text) and DOCUMENT_NOUN_RE.search(text)):
        return []
    flags, modality = _flags(text)
    return [
        _proposal(
            "required_documents",
            "matches_text",
            text,
            flags,
            modality,
            base=0.8,
            value=_value("free_text", text, text),
            rationale="Document obligation stated explicitly; the clause is retained verbatim.",
        )
    ]


def _date_candidates(text: str) -> list[Proposal]:
    proposals: list[Proposal] = []
    flags, modality = _flags(text)
    found = find_date(text)

    if OPENING_RE.search(text):
        proposals.extend(
            _date_proposal(
                "application_opening_date",
                text,
                found,
                flags,
                modality,
                "Opening date explicitly stated in the clause.",
            )
        )

    if DEADLINE_RE.search(text):
        proposals.extend(
            _date_proposal(
                "application_deadline",
                text,
                found,
                flags,
                modality,
                "Deadline explicitly stated in the clause.",
            )
        )
    return proposals


def _date_proposal(
    category: str,
    text: str,
    found: tuple[str, str, int, int] | None,
    flags: list[str],
    modality: str,
    rationale: str,
) -> list[Proposal]:
    spec = _spec(category)
    if found is not None:
        raw, parsed, _start, _end = found
        return [
            Proposal(
                category=category,
                fact=spec.fact_key,
                op="eq",
                modality=modality,
                confidence=_confidence(0.9, flags),
                ambiguity_flags=tuple(dict.fromkeys(flags)),
                quote=text,
                page_no=0,
                char_start=0,
                char_end=0,
                rationale=rationale,
                value=_value("date", parsed, raw),
            )
        ]

    relative = RELATIVE_DATE_RE.search(text)
    if relative is not None:
        relative_flags = list(dict.fromkeys([*flags, "value_unparsed"]))
        return [
            Proposal(
                category=category,
                fact=spec.fact_key,
                op="eq",
                modality="conditional",
                confidence=_confidence(0.5, relative_flags),
                ambiguity_flags=tuple(relative_flags),
                quote=text,
                page_no=0,
                char_start=0,
                char_end=0,
                rationale="Relative timing retained verbatim; no calendar date was inferred.",
                value=_value("date", None, relative.group(0)),
            )
        ]

    return [
        Proposal(
            category=category,
            fact=spec.fact_key,
            op="exists",
            modality="conditional",
            confidence=_confidence(0.4, [*flags, "date_missing"]),
            ambiguity_flags=tuple(dict.fromkeys([*flags, "date_missing"])),
            quote=text,
            page_no=0,
            char_start=0,
            char_end=0,
            rationale="A date is referenced but not stated; reviewer must resolve it.",
        )
    ]


def _renewal(text: str) -> list[Proposal]:
    if not RENEWAL_RE.search(text):
        return []
    flags, modality = _flags(text)
    if re.search(r"\b(subject to|if|provided|must|required|only)\b", text, re.IGNORECASE):
        return [
            _proposal(
                "renewal_condition",
                "matches_text",
                text,
                flags,
                "conditional" if modality == "mandatory" else modality,
                base=0.75,
                value=_value("free_text", text, text),
                rationale="Renewal condition retained verbatim; no condition was inferred.",
            )
        ]
    return [
        _proposal(
            "renewal_condition",
            "exists",
            text,
            [*flags, "condition_missing"],
            "conditional",
            base=0.4,
            rationale="Renewal is mentioned without a stated condition.",
        )
    ]


def _benefit(text: str) -> list[Proposal]:
    if not BENEFIT_RE.search(text):
        return []
    amount = AMOUNT_RE.search(text)
    if not amount:
        return []
    value = _amount_value(text, amount)
    if value is None:
        return []
    flags, modality = _flags(text)
    return [
        _proposal(
            "benefit_amount",
            "eq",
            text,
            flags,
            modality,
            base=0.9,
            value=value,
            rationale="Benefit amount explicitly stated; no frequency conversion was applied.",
        )
    ]


def _proposal(
    category: str,
    op: str,
    text: str,
    flags: list[str],
    modality: str,
    *,
    base: float,
    rationale: str,
    value: dict[str, Any] | None = None,
    range_: dict[str, Any] | None = None,
) -> Proposal:
    spec = _spec(category)
    unique_flags = list(dict.fromkeys(flags))
    return Proposal(
        category=category,
        fact=spec.fact_key,
        op=op,
        modality=modality,
        confidence=_confidence(base, unique_flags),
        ambiguity_flags=tuple(unique_flags),
        quote=text,
        page_no=0,
        char_start=0,
        char_end=0,
        rationale=rationale,
        value=value,
        range=range_,
    )


def extract_candidates(pages: list[PageText]) -> list[Proposal]:
    """Return one conservative proposal per recognised condition."""
    proposals: list[Proposal] = []
    seen: set[tuple[str, str, str]] = set()

    for page in pages:
        if not page.text.strip():
            continue
        for start, quote in _sentences(page.text):
            handlers = (
                _income,
                _age,
                _marks,
                _education,
                _category,
                _courses,
                _institutions,
                _documents,
                _date_candidates,
                _renewal,
                _benefit,
            )
            for handler in handlers:
                for proposal in handler(quote):
                    key = (proposal.category, proposal.quote, str(proposal.value or proposal.range))
                    if key in seen:
                        continue
                    seen.add(key)
                    proposals.append(
                        Proposal(
                            category=proposal.category,
                            fact=proposal.fact,
                            op=proposal.op,
                            modality=proposal.modality,
                            confidence=proposal.confidence,
                            ambiguity_flags=proposal.ambiguity_flags,
                            quote=proposal.quote,
                            page_no=page.page_no,
                            char_start=start,
                            char_end=start + len(proposal.quote),
                            rationale=proposal.rationale,
                            value=proposal.value,
                            range=proposal.range,
                            extra_scope=proposal.extra_scope,
                        )
                    )
    return proposals
