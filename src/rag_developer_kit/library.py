"""Listing, adding and deleting documents. One set of rules for the API and the web page."""
from __future__ import annotations

from contextlib import contextmanager
import threading
from typing import Any

from .access import SHARED_OWNER, Access
from .errors import AuthorizationDeniedError, CollectionNotFoundError, DocumentNotFoundError, QueryCapacityError


# Said once for each file, in words a person can use.
WARNINGS = {
    "raw_html_is_untrusted_text": "HTML in this file is kept as plain text.",
    "external_links_are_not_fetched": "Links in this file were not followed.",
    "spreadsheet_formulas_are_inert_text": "Formulas are kept as text and not calculated.",
    "embedded_objects_and_external_relationships_are_not_processed":
        "Pictures, embedded files and linked content in this Word file were not read.",
    "pdf_layout_and_reading_order_may_not_be_preserved": "Tables in this PDF were put together from where their text stands. Compare important figures with the page.",
    "pdf_tables_not_read_to_the_end":
        "This PDF is long, so the tables of its last pages were read as plain text. A longer parser_timeout_seconds reads them.",
    "ocr_is_not_supported": "Text inside pictures and scanned pages of this PDF was not read.",
}


def job_view(job: Any) -> dict[str, Any]:
    return {"job_id": job.job_id, "document_id": job.document_id,
            "operation": "delete" if job.operation == "delete_document" else "import",
            "status": job.status.value, "progress": job.progress, "error_code": job.error_code}


def document_view(document: Any, job: Any) -> dict[str, Any]:
    ready = document.active_version_id is not None
    failed = not ready and job is not None and job.status.value == "failed"
    # Readers keep the version in use while a newer upload is read, and also when that upload fails.
    newer = (ready and job is not None and job.operation in {"import_document", "import_txt"}
             and job.version_id != document.active_version_id and job.status.value != "succeeded")
    return {"document_id": document.document_id, "collection_id": document.collection_id,
            "name": document.display_name, "media_type": document.media_type, "created_at": document.created_at,
            "version_id": document.active_version_id,
            "status": "ready" if ready else "failed" if failed else "processing",
            "error_code": job.error_code if failed else None,
            "update": None if not newer else {
                "status": "failed" if job.status.value == "failed" else "processing",
                "error_code": job.error_code if job.status.value == "failed" else None}}


class DocumentLibrary:
    def __init__(self, application: Any) -> None:
        self.application, self.metadata = application, application.metadata
        self._uploads = threading.BoundedSemaphore(1)  # Parsing is memory-hungry; one file at a time.
        self._receiving = threading.BoundedSemaphore(4)  # Files arriving from browsers are held in memory.

    def upload_slot(self):
        return self._slot(self._uploads, "Another upload is being read")

    def receiving_slot(self):
        return self._slot(self._receiving, "Several uploads are arriving already")

    @staticmethod
    @contextmanager
    def _slot(slots: threading.BoundedSemaphore, busy: str):
        if not slots.acquire(blocking=False):
            raise QueryCapacityError(busy)
        try:
            yield
        finally:
            slots.release()

    def find(self, document_id: str, access: Access):
        """A document outside the caller's collections looks exactly like a missing one."""
        document = self.metadata.document(document_id)
        if document is None or document.deleted_at is not None or not access.can_read(document.collection_id):
            raise DocumentNotFoundError("Document is unavailable")
        return document

    def view(self, document_id: str, access: Access) -> dict[str, Any]:
        document = self.find(document_id, access)
        return document_view(document, self.metadata.latest_jobs(document_id).get(document_id))

    def documents(self, access: Access, collection_id: str | None = None) -> list[dict[str, Any]]:
        latest = self.metadata.latest_jobs()
        return [document_view(item, latest.get(item.document_id)) for item in self.metadata.list_documents()
                if item.deleted_at is None and access.can_read(item.collection_id)
                and (collection_id is None or item.collection_id == collection_id)]

    def by_collection(self, access: Access) -> list[dict[str, Any]]:
        """Visible collections, the shared ones first, each with its documents."""
        shared = self.metadata.collection_ids(SHARED_OWNER)
        documents = self.documents(access)
        apps = self.metadata.app_names()
        groups = [{"collection_id": item["collection_id"], "name": item["name"], "app": apps.get(item["collection_id"]),
                   "shared": item["collection_id"] in shared,
                   "documents": [doc for doc in documents if doc["collection_id"] == item["collection_id"]]}
                  for item in self.metadata.visible_collections(access.readable)]
        return sorted(groups, key=lambda item: not item["shared"])

    def check_target(self, collection_id: str, access: Access) -> str:
        if not access.can_read(collection_id) or not self.metadata.collection_exists(collection_id):
            raise CollectionNotFoundError("Collection is unavailable")
        if not access.can_write(collection_id):
            raise AuthorizationDeniedError("This account cannot add documents")
        return collection_id

    def check_removable(self, document_id: str, access: Access) -> None:
        if not access.can_write(self.find(document_id, access).collection_id):
            raise AuthorizationDeniedError("This account cannot delete documents")

    def add(self, content: bytes, filename: str, collection_id: str) -> dict[str, Any]:
        submission = self.application.ingestion.prepare_upload(content, filename, collection_id=collection_id)
        document = self.metadata.document(submission.document.document_id) or submission.document
        return {"document": document_view(document, submission.job), "job": job_view(submission.job),
                "warnings": [WARNINGS.get(item, item) for item in submission.warnings]}

    def try_again(self, document_id: str) -> dict[str, Any]:
        return job_view(self.application.ingestion.prepare_again(document_id).job)

    def remove(self, document_id: str) -> dict[str, Any]:
        return job_view(self.application.ingestion.prepare_delete(document_id).job)
