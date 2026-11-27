"""Controlled rule vocabulary.

Facts, value types and operators are code-controlled so an extraction model cannot
invent a new fact or an unsupported comparison. Category definitions are structural
metadata only; they contain no government thresholds, dates or eligibility values.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

ValueType = Literal[
    "amount_inr",
    "integer",
    "decimal",
    "age_years",
    "date",
    "enum_set",
    "boolean",
    "duration_days",
    "free_text",
]
Modality = Literal["mandatory", "conditional", "discretionary", "informational"]

NUMERIC_TYPES = frozenset({"amount_inr", "integer", "decimal", "age_years", "duration_days"})
NUMERIC_OPS = frozenset({"eq", "neq", "lt", "lte", "gt", "gte", "between"})
OPERATORS = frozenset(
    {"eq", "neq", "lt", "lte", "gt", "gte", "in", "not_in", "between", "exists", "matches_text"}
)
MODALITIES: tuple[Modality, ...] = (
    "mandatory",
    "conditional",
    "discretionary",
    "informational",
)


@dataclass(frozen=True)
class FactSpec:
    key: str
    value_type: ValueType
    label: str
    ops: frozenset[str]
    allowed_values: tuple[str, ...] | None = None
    is_sensitive: bool = False


FACTS: dict[str, FactSpec] = {
    "household.annual_income_inr": FactSpec(
        key="household.annual_income_inr",
        value_type="amount_inr",
        label="Household annual income (INR)",
        ops=NUMERIC_OPS | {"exists"},
        is_sensitive=True,
    ),
    "applicant.education_level": FactSpec(
        key="applicant.education_level",
        value_type="enum_set",
        label="Completed education level",
        ops=frozenset({"in", "not_in", "eq", "neq", "exists"}),
        allowed_values=("CLASS_10", "CLASS_12", "DIPLOMA", "UNDERGRADUATE", "POSTGRADUATE"),
    ),
    "applicant.marks_percent": FactSpec(
        key="applicant.marks_percent",
        value_type="decimal",
        label="Qualifying examination marks (percent)",
        ops=NUMERIC_OPS | {"exists"},
    ),
    "course.name": FactSpec(
        key="course.name",
        value_type="free_text",
        label="Course named in the notification",
        ops=frozenset({"matches_text", "eq", "neq", "exists"}),
    ),
    "institution.name": FactSpec(
        key="institution.name",
        value_type="free_text",
        label="Institution named in the notification",
        ops=frozenset({"matches_text", "eq", "neq", "exists"}),
    ),
    "applicant.age_years": FactSpec(
        key="applicant.age_years",
        value_type="age_years",
        label="Applicant age (years)",
        ops=NUMERIC_OPS | {"exists"},
        is_sensitive=True,
    ),
    "applicant.category_code": FactSpec(
        key="applicant.category_code",
        value_type="enum_set",
        label="Reserved/eligibility category code stated by the source",
        ops=frozenset({"in", "not_in", "eq", "neq", "exists"}),
        allowed_values=("SC", "ST", "OBC", "EWS", "PWD", "MINORITY", "GENERAL"),
        is_sensitive=True,
    ),
    "document.required": FactSpec(
        key="document.required",
        value_type="free_text",
        label="Document required by the notification",
        ops=frozenset({"matches_text", "exists"}),
    ),
    "application.opens_on": FactSpec(
        key="application.opens_on",
        value_type="date",
        label="Application opening date",
        ops=frozenset({"eq", "gte", "lte", "between", "exists"}),
    ),
    "application.deadline": FactSpec(
        key="application.deadline",
        value_type="date",
        label="Application deadline",
        ops=frozenset({"eq", "lte", "gte", "between", "exists"}),
    ),
    "renewal.condition": FactSpec(
        key="renewal.condition",
        value_type="free_text",
        label="Renewal condition stated by the source",
        ops=frozenset({"matches_text", "exists"}),
    ),
    "benefit.amount_inr": FactSpec(
        key="benefit.amount_inr",
        value_type="amount_inr",
        label="Benefit amount (INR)",
        ops=frozenset({"eq", "neq", "lt", "lte", "gt", "gte", "between", "exists"}),
    ),
}


@dataclass(frozen=True)
class CategorySpec:
    category: str
    concept_key: str
    fact_key: str
    requirement_type: str
    label: str


CATEGORIES: dict[str, CategorySpec] = {
    "income_threshold": CategorySpec(
        "income_threshold",
        "income_ceiling",
        "household.annual_income_inr",
        "eligibility",
        "Income threshold",
    ),
    "education_requirement": CategorySpec(
        "education_requirement",
        "education_level",
        "applicant.education_level",
        "eligibility",
        "Education requirement",
    ),
    "minimum_marks": CategorySpec(
        "minimum_marks", "minimum_marks", "applicant.marks_percent", "eligibility", "Minimum marks"
    ),
    "eligible_courses": CategorySpec(
        "eligible_courses", "eligible_course", "course.name", "eligibility", "Eligible courses"
    ),
    "eligible_institutions": CategorySpec(
        "eligible_institutions",
        "eligible_institution",
        "institution.name",
        "eligibility",
        "Eligible institutions",
    ),
    "age_requirement": CategorySpec(
        "age_requirement", "age_limit", "applicant.age_years", "eligibility", "Age requirement"
    ),
    "category_condition": CategorySpec(
        "category_condition",
        "category_condition",
        "applicant.category_code",
        "eligibility",
        "Category-specific condition",
    ),
    "required_documents": CategorySpec(
        "required_documents",
        "required_document",
        "document.required",
        "document",
        "Required document",
    ),
    "application_opening_date": CategorySpec(
        "application_opening_date",
        "application_opening_date",
        "application.opens_on",
        "deadline",
        "Application opening date",
    ),
    "application_deadline": CategorySpec(
        "application_deadline",
        "application_deadline",
        "application.deadline",
        "deadline",
        "Application deadline",
    ),
    "renewal_condition": CategorySpec(
        "renewal_condition",
        "renewal_condition",
        "renewal.condition",
        "eligibility",
        "Renewal condition",
    ),
    "benefit_amount": CategorySpec(
        "benefit_amount", "benefit_amount", "benefit.amount_inr", "fee", "Benefit amount"
    ),
}


def fact_spec(key: str) -> FactSpec | None:
    return FACTS.get(key)


def category_spec(key: str) -> CategorySpec | None:
    return CATEGORIES.get(key)
