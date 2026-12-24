"""Bounded subprocess extraction for supported document formats."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Sequence

from .config import Settings
from .errors import (
    ConfigurationError,
    DocumentEncodingError,
    DocumentParseError,
    DocumentTooLargeError,
    EmptyDocumentError,
    EncryptedDocumentError,
    ExtensionError,
    OcrRequiredError,
    ParserLimitError,
    ParserTimeoutError,
    UnsupportedFileError,
)

log = logging.getLogger(__name__)

SUPPORTED_MEDIA_TYPES = {
    ".txt": "text/plain",
    ".md": "text/markdown",
    ".markdown": "text/markdown",
    ".csv": "text/csv",
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@dataclass(frozen=True, slots=True)
class ExtractedSegment:
    text: str
    locator: str
    line_start: int | None = None
    spans: tuple[tuple[int, int], ...] | None = None  # Where an own splitter cuts it.


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    media_type: str
    extractor_fingerprint: str
    segments: tuple[ExtractedSegment, ...]
    warnings: tuple[str, ...] = ()


_ERROR_TYPES = {
    "document_encoding_error": DocumentEncodingError,
    "document_parse_error": DocumentParseError,
    "document_too_large": DocumentTooLargeError,
    "empty_document": EmptyDocumentError,
    "encrypted_document": EncryptedDocumentError,
    "extension_error": ExtensionError,
    "ocr_required": OcrRequiredError,
    "parser_limit": ParserLimitError,
}


def _spans(found: object, text: str, longest: int) -> tuple[tuple[int, int], ...]:
    """An own splitter's passages, which must lie in the text, in order, and stay readable for the models."""
    spans, before = [], (-1, 0)
    for start, end in found:
        if (type(start) is not int or type(end) is not int or not before[0] < start < end <= len(text)
                or end < before[1]):
            raise ExtensionError("The text splitter gave passages that are out of order or outside the text")
        if end - start > longest:
            raise ExtensionError(f"The text splitter gave a passage of more than {longest} characters")
        spans.append((start, end))
        before = start, end
    return tuple(spans)


@dataclass(frozen=True, slots=True)
class Extensions:
    """The readers and the splitter that the settings name, as their packages describe them."""
    readers: dict[str, str]  # By suffix
    media_types: dict[str, str]  # By suffix
    splitter: str = ""  # Its name and version, for the recipe of a document's passages


class IsolatedExtractor:
    def __init__(self, settings: Settings, *, command: Sequence[str] | None = None) -> None:
        self.settings = settings
        self.command = tuple(command or (sys.executable, "-m", "rag_developer_kit.parser_worker"))
        self.show_output = False  # What an own reader prints and its errors, for whoever tries it out.

    def cleanup_abandoned(self) -> int:
        self.settings.staging_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        cutoff = time.time() - max(60, self.settings.parser_timeout_seconds * 2)
        removed = 0
        for path in self.settings.staging_dir.glob(".parse-*"):
            try:
                resolved = path.resolve()
                resolved.relative_to(self.settings.staging_dir.resolve())
                if resolved.is_file() and resolved.stat().st_mtime < cutoff:
                    resolved.unlink()
                    removed += 1
            except (OSError, ValueError):
                continue
        return removed

    @staticmethod
    def _worker_environment() -> dict[str, str]:
        """Give the parser only process-launch essentials, never service credentials."""
        allowed = {
            "HOME",
            "LOCALAPPDATA",
            "PATH",
            "PATHEXT",
            "PYTHONPATH",
            "SYSTEMDRIVE",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "USERPROFILE",
            "VIRTUAL_ENV",
            "WINDIR",
        }
        environment = {key: value for key, value in os.environ.items() if key.upper() in allowed}
        environment["PYTHONDONTWRITEBYTECODE"] = "1"
        environment["PYTHONNOUSERSITE"] = "1"
        return environment

    def _run(self, request: bytes) -> bytes:
        """The parser's output, read only as far as its limit allows."""
        # Four bytes at most for each character, and room for the places of many short passages.
        limit = self.settings.max_extracted_chars * 4 + 64 * 1024 * 1024
        output = bytearray()
        process = subprocess.Popen(self.command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                   stderr=None if self.show_output else subprocess.DEVNULL, env=self._worker_environment())

        def read() -> None:
            while len(output) <= limit and (part := process.stdout.read(65_536)):
                output.extend(part)

        reading = threading.Thread(target=read, name="ragdev-parser-output", daemon=True)
        deadline = time.monotonic() + self.settings.parser_timeout_seconds
        try:
            reading.start()
            try:
                process.stdin.write(request)
                process.stdin.close()
            except OSError:
                pass  # It ended early; its exit code says so.
            reading.join(max(0.0, deadline - time.monotonic()))
            if len(output) > limit:
                raise ParserLimitError("Document parser output exceeded its configured limit")
            if reading.is_alive():
                raise subprocess.TimeoutExpired(self.command, self.settings.parser_timeout_seconds)
            if process.wait(max(0.1, deadline - time.monotonic())) != 0:
                raise DocumentParseError("The isolated document parser failed")
        except subprocess.TimeoutExpired as exc:
            raise ParserTimeoutError(
                f"Document extraction exceeded {self.settings.parser_timeout_seconds} seconds") from exc
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            reading.join(5)
            process.stdout.close()
        return bytes(output)

    def _ask(self, request: dict[str, object]) -> dict[str, object]:
        if self.settings.extensions_dir is not None:
            request["extensions"] = str(self.settings.extensions_dir)
        try:
            payload = json.loads(self._run(json.dumps(request).encode("ascii")))
        except ValueError as exc:
            raise DocumentParseError("The isolated document parser returned invalid output") from exc
        if not isinstance(payload, dict):
            raise DocumentParseError("The isolated document parser returned invalid output")
        if payload.get("trace"):  # Only its author can correct it, and only from here.
            if self.show_output:
                print(payload["trace"], file=sys.stderr, flush=True)
            else:
                log.error("%s\n%s", payload.get("message"), payload["trace"])
        return payload

    @cached_property
    def extensions(self) -> Extensions:
        """Asked of the parser process once, because only that process ever loads their code."""
        names, splitter = self.settings.file_readers, self.settings.text_splitter
        if not names and not splitter:
            return Extensions({}, {})
        found = self._ask({"readers": list(names), "splitter": splitter})
        if not found.get("ok"):
            raise ConfigurationError(str(found.get("message") or "The file readers could not be loaded"))
        readers, media_types = {}, {}
        for item in found["readers"]:
            for suffix in item["suffixes"]:
                if suffix in readers:
                    raise ConfigurationError(f'"{readers[suffix]}" and "{item["name"]}" both read {suffix} files')
                readers[suffix], media_types[suffix] = item["name"], item["media_type"]
        chosen = found["splitter"]
        return Extensions(readers, media_types, f"{chosen['name']}:{chosen['version']}" if chosen else "")

    @property
    def media_types(self) -> dict[str, str]:
        """Every format that can be read, by suffix."""
        return SUPPORTED_MEDIA_TYPES | self.extensions.media_types

    def require(self, suffix: str) -> str:
        """The suffix in small letters, if its format can be read."""
        suffix = suffix.casefold()
        if suffix not in self.media_types:
            more = "".join(f", {item}" for item in sorted(self.extensions.media_types.keys() - SUPPORTED_MEDIA_TYPES.keys()))
            raise UnsupportedFileError(f"Supported formats are PDF, DOCX, TXT, Markdown, CSV{more}" if more else
                                       "Supported formats are PDF, DOCX, TXT, Markdown, and CSV")
        return suffix

    def extract(self, content: bytes, suffix: str) -> ExtractionResult:
        normalized_suffix = self.require(suffix)
        if not content:
            raise EmptyDocumentError("Input file is empty")
        if len(content) > self.settings.max_file_bytes:
            raise DocumentTooLargeError(
                f"Input exceeds the {self.settings.max_file_bytes}-byte limit"
            )

        self.settings.staging_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.settings.staging_dir / f".parse-{uuid.uuid4().hex}{normalized_suffix}"
        try:
            descriptor = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(content)
            request = {
                "path": str(temporary),
                "suffix": normalized_suffix,
                "limits": {
                    "max_extracted_chars": self.settings.max_extracted_chars,
                    "max_archive_entries": self.settings.max_archive_entries,
                    "max_archive_uncompressed_bytes": self.settings.max_archive_uncompressed_bytes,
                    "max_pdf_pages": self.settings.max_pdf_pages,
                    "passage_chars": self.settings.chunk_size,
                    "passage_overlap": self.settings.chunk_overlap,
                    "seconds": self.settings.parser_timeout_seconds,
                },
                "csv_delimiter": self.settings.csv_delimiter,
                "reader": self.extensions.readers.get(normalized_suffix),
                "splitter": self.settings.text_splitter,
            }
            payload = self._ask(request)
            if not payload.get("ok"):
                code = str(payload.get("code", "document_parse_error"))
                error_type = _ERROR_TYPES.get(code, DocumentParseError)
                message = str(payload.get("message") or "Document extraction failed")
                raise error_type(message)
            try:
                segments = tuple(
                    ExtractedSegment(
                        text=str(item["text"]),
                        locator=str(item["locator"]),
                        line_start=(
                            int(item["line_start"])
                            if item.get("line_start") is not None
                            else None
                        ),
                        spans=(_spans(item["spans"], str(item["text"]), 4 * self.settings.chunk_size)
                               if item.get("spans") is not None else None),
                    )
                    for item in payload["segments"]
                )
                result = ExtractionResult(
                    media_type=str(payload["media_type"]),
                    extractor_fingerprint=str(payload["extractor_fingerprint"]),
                    segments=segments,
                    warnings=tuple(str(item) for item in payload.get("warnings", [])),
                )
            except (KeyError, TypeError, ValueError) as exc:
                raise DocumentParseError("The isolated document parser returned invalid output") from exc
            if not result.segments or not any(segment.text.strip() for segment in result.segments):
                raise EmptyDocumentError("Input contains no extractable text")
            if sum(len(segment.text) for segment in result.segments) > self.settings.max_extracted_chars:
                raise ParserLimitError("Extracted text exceeded its configured limit")
            return result
        finally:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
