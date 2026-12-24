"""Typed errors used across CLI, services, and future HTTP/MCP adapters."""


class RagDevError(Exception):
    code = "ragdev_error"


class RateLimitedError(RagDevError):
    code = "rate_limited"

    def __init__(self, seconds: int) -> None:
        super().__init__(f"Too many requests; try again in {seconds} seconds")
        self.seconds = seconds


class ConfigurationError(RagDevError):
    code = "configuration_error"


class PathValidationError(RagDevError):
    code = "invalid_path"


class UnsupportedFileError(RagDevError):
    code = "unsupported_file"


class EngineUnavailableError(RagDevError):
    code = "engine_unavailable"


class EmptyDocumentError(RagDevError):
    code = "empty_document"


class DocumentTooLargeError(RagDevError):
    code = "document_too_large"


class DocumentEncodingError(RagDevError):
    code = "document_encoding_error"


class DocumentParseError(RagDevError):
    code = "document_parse_error"


class EncryptedDocumentError(DocumentParseError):
    code = "encrypted_document"


class OcrRequiredError(DocumentParseError):
    code = "ocr_required"


class ParserLimitError(DocumentParseError):
    code = "parser_limit"


class ParserTimeoutError(DocumentParseError):
    code = "parser_timeout"


class ExtensionError(DocumentParseError):
    """An own file reader or splitter has a fault. The file is not to blame."""
    code = "extension_error"


class DocumentNotFoundError(RagDevError):
    code = "document_not_found"


class CollectionNotFoundError(RagDevError):
    code = "collection_not_found"


class CollectionConflictError(RagDevError):
    code = "collection_conflict"


class SourceIntegrityError(RagDevError):
    code = "source_integrity_error"


class DocumentBusyError(RagDevError):
    code = "document_busy"


class MigrationError(RagDevError):
    code = "migration_error"


class MigrationBusyError(MigrationError):
    code = "migration_busy"


class UnsupportedSchemaError(MigrationError):
    code = "unsupported_schema"


class JobLeaseError(RagDevError):
    code = "job_lease_error"


class JobInputError(RagDevError):
    code = "invalid_job_input"


class JobQueueFullError(RagDevError):
    code = "job_queue_full"


class JobNotFoundError(RagDevError):
    code = "job_not_found"


class JobNotReadyError(RagDevError):
    code = "job_not_ready"


class JobExecutionError(RagDevError):
    code = "job_execution_error"


class DependencyUnavailableError(RagDevError):
    code = "dependency_unavailable"


class PublicationError(RagDevError):
    code = "publication_error"


class SupersededError(PublicationError):
    code = "superseded_by_upload"


class ManifestUnavailableError(RagDevError):
    code = "manifest_unavailable"


class RetryableQueryError(RagDevError):
    code = "retryable_query_error"


class ProviderError(RagDevError):
    code = "provider_error"


class ProviderResponseError(ProviderError):
    code = "invalid_provider_response"


class ProviderAuthenticationError(ProviderError):
    code = "provider_authentication_error"


class ProviderRateLimitError(ProviderError):
    code = "provider_rate_limited"


class ProviderTimeoutError(ProviderError):
    code = "provider_timeout"


class ProviderUnavailableError(ProviderError):
    code = "provider_unavailable"


class ModelNotFoundError(ProviderError):
    code = "model_not_found"


class EmbeddingError(RagDevError):
    code = "embedding_error"


class EmbeddingUnavailableError(EmbeddingError):
    code = "embedding_unavailable"


class EmbeddingAuthenticationError(EmbeddingError):
    code = "embedding_authentication_error"


class EmbeddingModelNotFoundError(EmbeddingError):
    code = "embedding_model_not_found"


class EmbeddingResponseError(EmbeddingError):
    code = "invalid_embedding_response"


class EmbeddingDimensionError(EmbeddingError):
    code = "embedding_dimension_mismatch"


class EmbeddingMismatchError(EmbeddingError):
    code = "embedding_fingerprint_mismatch"


class StorageCapacityError(RagDevError):
    code = "storage_capacity_unavailable"


class QueryBudgetError(RagDevError):
    code = "query_budget_exceeded"


class QueryCapacityError(RagDevError):
    code = "query_capacity_exceeded"


class QueryCancelledError(RagDevError):
    code = "query_cancelled"


class ReaderQueryError(RagDevError):
    """A typed failed query, never a successful answer or abstention."""

    def __init__(self, code: str) -> None:
        super().__init__("The query could not be completed")
        self.code = code


class EvaluationError(RagDevError):
    code = "evaluation_error"


class IdentityError(RagDevError):
    code = "identity_error"


class IdentityUnavailableError(IdentityError):
    code = "identity_unavailable"


class IdentityGrantRejectedError(IdentityError):
    code = "identity_grant_rejected"


class IdentityResponseError(IdentityError):
    code = "invalid_identity_response"


class AuthenticationRequiredError(IdentityError):
    code = "authentication_required"


class AuthorizationDeniedError(IdentityError):
    code = "authorization_denied"


class AccountNotFoundError(IdentityError):
    code = "account_not_found"


class AccountStateError(IdentityError):
    code = "invalid_account_state"
