"""PDF text extraction with page boundaries and scanned-page detection.

Extraction treats the document as hostile input: it parses bytes in memory, never
executes anything, caps page count and per-page text, and reports failures as
codes rather than leaking document content into errors.

Scanned pages are *marked*, not OCR'd. OCR is a separate, network-isolated stage.
"""

from __future__ import annotations

import io
import time
from dataclasses import dataclass, field
from typing import Any

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from app.core.config import Settings

MAX_PAGE_CHARS = 200_000


class ExtractionError(Exception):
    def __init__(self, code: str, detail: str) -> None:
        super().__init__(detail)
        self.code = code
        self.detail = detail


@dataclass(frozen=True)
class ExtractedPage:
    page_no: int
    text: str
    is_scanned: bool


@dataclass(frozen=True)
class ExtractionResult:
    pages: list[ExtractedPage] = field(default_factory=list)
    pdf_metadata: dict[str, Any] = field(default_factory=dict)
    page_count: int = 0
    ocr_page_count: int = 0


class PdfExtractor:
    def extract(self, data: bytes, settings: Settings) -> ExtractionResult:
        if not data.startswith(b"%PDF-"):
            raise ExtractionError("not_pdf", "The content is not a PDF document.")

        started = time.monotonic()
        deadline = started + settings.extraction_time_seconds

        try:
            reader = PdfReader(io.BytesIO(data), strict=False)
            if reader.is_encrypted:
                raise ExtractionError(
                    "pdf_encrypted",
                    "Encrypted PDFs are not parsed; obtain an accessible copy from the source.",
                )

            page_total = len(reader.pages)
            if page_total > settings.max_pdf_pages:
                raise ExtractionError(
                    "too_many_pages",
                    f"The PDF has {page_total} pages, above the "
                    f"{settings.max_pdf_pages}-page limit.",
                )

            metadata = self._safe_metadata(reader)
            pages: list[ExtractedPage] = []

            for index, page in enumerate(reader.pages, start=1):
                if time.monotonic() > deadline:
                    raise ExtractionError(
                        "extraction_timeout", "PDF text extraction exceeded its time limit."
                    )
                try:
                    text = page.extract_text() or ""
                except Exception as exc:  # pypdf raises several page-level errors
                    raise ExtractionError(
                        "page_extraction_failed",
                        f"Text extraction failed on page {index}.",
                    ) from exc

                normalized = text.replace("\x00", "").strip()
                if len(normalized) > MAX_PAGE_CHARS:
                    normalized = normalized[:MAX_PAGE_CHARS]

                is_scanned = len(normalized) < settings.scanned_page_char_threshold
                pages.append(ExtractedPage(page_no=index, text=normalized, is_scanned=is_scanned))

            ocr_pages = sum(1 for page in pages if page.is_scanned)
            return ExtractionResult(
                pages=pages,
                pdf_metadata=metadata,
                page_count=len(pages),
                ocr_page_count=ocr_pages,
            )
        except ExtractionError:
            raise
        except PdfReadError as exc:
            raise ExtractionError(
                "pdf_unreadable", "The PDF is damaged or uses an unsupported structure."
            ) from exc
        except Exception as exc:  # last-resort guard; never echo the document text
            raise ExtractionError("pdf_unreadable", "The PDF could not be parsed.") from exc

    @staticmethod
    def _safe_metadata(reader: PdfReader) -> dict[str, Any]:
        """Keep a small, labelled snapshot of PDF metadata.

        These fields are untrusted and are never treated as publication dates.
        """
        try:
            metadata = reader.metadata
        except Exception:
            return {}
        if metadata is None:
            return {}

        result: dict[str, Any] = {}
        for key, name in (
            ("title", "title"),
            ("author", "author"),
            ("subject", "subject"),
            ("creator", "creator"),
            ("producer", "producer"),
            ("creation_date", "creation_date"),
        ):
            try:
                value = getattr(metadata, key, None)
            except Exception:
                continue
            if value is None:
                continue
            text = str(value).strip()
            if text:
                result[name] = text[:500]
        return result
