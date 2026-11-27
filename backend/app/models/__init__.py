"""SQLAlchemy models.

Importing this package registers every model on ``Base.metadata`` so Alembic
autogenerate sees the full schema.
"""

from app.models.associations import source_scheme
from app.models.audit import AuditEvent
from app.models.base import Base
from app.models.comparison import RuleChange, RuleChangeSet
from app.models.document import Document, DocumentArtifact, DocumentVersion
from app.models.extraction import DocumentPage, ExtractionRun
from app.models.impact import (
    ApplicantProfile,
    ImpactAssessment,
    ImpactFactor,
    SavedScholarship,
)
from app.models.ingestion import IngestionAttempt
from app.models.legal import LegalAcceptance
from app.models.portal import Notification, SavedScheme, UserSession
from app.models.rule import Rule, RuleCandidate, RuleEvidence, RuleExtractionRun
from app.models.scheme import Scheme
from app.models.source import Source
from app.models.user import AppUser

__all__ = [
    "AppUser",
    "ApplicantProfile",
    "AuditEvent",
    "Base",
    "Document",
    "DocumentArtifact",
    "DocumentPage",
    "DocumentVersion",
    "ExtractionRun",
    "ImpactAssessment",
    "ImpactFactor",
    "IngestionAttempt",
    "LegalAcceptance",
    "Notification",
    "Rule",
    "RuleCandidate",
    "RuleChange",
    "RuleChangeSet",
    "RuleEvidence",
    "RuleExtractionRun",
    "SavedScheme",
    "SavedScholarship",
    "Scheme",
    "Source",
    "UserSession",
    "source_scheme",
]
