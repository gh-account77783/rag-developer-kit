"""What every setting does, in plain words. Used by ``ragdev config --explain`` and the settings reference.

A test makes sure that no setting is missing here. ``REBUILD`` marks settings that change how files are
stored for searching: files already added keep their old form until they are added again.
"""
from __future__ import annotations

REBUILD = "Files already added must be added again."

GUIDE: tuple[tuple[str, str, dict[str, str]], ...] = (
    ("Models that write answers", "Which model answers, where it runs and what it may use.", {
        "answer_provider": "Who writes answers: `ollama`, `bedrock`, `openai` (any service that speaks the OpenAI API) or "
                           "`extractive`, which only copies sentences and needs no model.",
        "answer_model": "The model's name, exactly as its provider writes it.",
        "answer_mode": "Only for `ollama`: `local` for a model on this computer, `hosted` for a service on the internet.",
        "openai_base_url": "Address of an OpenAI-compatible service, ending in its version, such as `/v1`. Must be HTTPS unless "
                           "it is on this computer.",
        "openai_api_key": "Key for that service. Keep it in the private environment file.",
        "openai_requests_per_minute": "Your account's limit at that service. Requests are spread out to stay under it. 0 means no "
                                      "limit. Set it if you see `provider_rate_limited`.",
        "ollama_base_url": "Address of Ollama. Must be HTTPS unless it is on this computer.",
        "ollama_api_key": "Key for hosted Ollama. A local one needs none.",
        "bedrock_region": "AWS region whose Bedrock models are used.",
        "bedrock_api_key": "Bedrock API key.",
        "answer_timeout_seconds": "How long to wait for one reply of the model. Raise it for slow local models.",
        "answer_max_retries": "How often a request is repeated after a temporary failure, from 0 to 5.",
        "answer_max_context_chars": "How much text from your documents the model may read for one question. More can help with long "
                                    "passages, and costs more and takes longer.",
        "answer_max_output_tokens": "The longest reply. Raise it if answers end with `invalid_provider_response`; models that think "
                                    "aloud need more.",
        "answer_local_context_tokens": "Only for local Ollama models: how much the model holds at once, from 1024 to 32768. It uses "
                                       "memory. Text that does not fit is cut off by Ollama without a warning.",
        "answer_instructions": "Your own wishes for answers, such as language, tone or terms to use, in up to 4000 characters. The rule "
                               "to answer only from the documents stays. See [Your own instructions](customize.md).",
    }),
    ("Checking answers", "Each sentence is compared with the passages it names.", {
        "answer_check": "Whether a model checks every sentence of an answer. Off saves one request for each answer; sentences are then "
                        "marked `unchecked`.",
        "check_model": "A model of its own for checking. Empty: the answering model checks. Another model finds more mistakes.",
        "check_base_url": "Address of the OpenAI-compatible service that has the checking model.",
        "check_api_key": "Key for that service.",
        "check_requests_per_minute": "Your limit at that service. 0 means no limit.",
    }),
    ("The search model", "Turns passages and questions into vectors. It must stay the same for a whole library.", {
        "embedding_provider": "`openai`, `bedrock`, `ollama`, or `hash`, which only compares words and is meant for trying "
                              "things out. " + REBUILD,
        "embedding_model": "The model's name at its provider. " + REBUILD,
        "embedding_model_id": "The model's own name, recorded so that a different model is never mixed in. " + REBUILD,
        "embedding_dimension": "How many numbers a vector holds. It must match the model. " + REBUILD,
        "embedding_revision": "Only for `ollama`: the exact model file, or `auto` to record the one found. " + REBUILD,
        "embedding_precision": "Only for `ollama`: the number format, or `auto` to record the one found. " + REBUILD,
        "embedding_base_url": "Address of the search model's service. Ollama must be on this computer.",
        "embedding_api_key": "Key for that service. Empty with `openai`: the answering service's address and key are used.",
        "embedding_timeout_seconds": "How long to wait for one batch of vectors.",
        "embedding_batch_size": "Only for `ollama`: how many passages are sent together. Lower it if memory runs out.",
    }),
    ("Finding passages", "What reaches the model. Compare a change with `ragdev evaluate` before you keep it.", {
        "retrieval_profile": "`hybrid` searches by words, meaning and links together, and is the one to use. `legacy` keeps early "
                             "installations working. " + REBUILD,
        "retrieval_max_evidence": "How many passages are chosen for an answer. More helps questions that need several files; the "
                                  "model then reads more. It is no upper limit: the rest of a passage that was cut in two, and what "
                                  "a second search finds, come on top. `answer_max_context_chars` limits them all.",
        "retrieval_seed_limit": "How many of the best passages are taken before links are followed. At most `retrieval_max_evidence`.",
        "retrieval_min_vector_score": "Passages less alike than this, from -1 to 1, are ignored. Raise it only if unrelated passages "
                                      "appear.",
        "retrieval_graph_limit": "How many linked documents, written as `[[name]]`, may be followed. 0 follows none.",
        "retrieval_graph_scope": "Only for `legacy`: follow links of the `chunk` found, or of its whole `document`.",
        "reranker_provider": "Who sorts the passages found: `local`, `bedrock`, `nvidia`, `cohere` (any service with its format) or "
                             "`none`. Sorting improves results the most for its cost.",
        "reranker_model": "The sorting model's name at its provider.",
        "reranker_base_url": "Only for `cohere`: address of the service.",
        "reranker_api_key": "Only for `cohere`: key for that service.",
        "reranker_dir": "Only for `local`: folder that holds the model. Needs the larger `-local` image.",
        "max_question_chars": "The longest question accepted.",
    }),
    ("Connected facts", "A model reads each passage once and notes who is connected with what, for questions that need several files.", {
        "graph_search": "Whether facts are read from new files and used for questions.",
        "facts_provider": "`openai` for any OpenAI-compatible service, or `ollama` for the answering model on this computer.",
        "facts_base_url": "Address of the service that has the fact model.",
        "facts_api_key": "Key for that service. Without it no facts are read, unless the provider is `ollama`.",
        "facts_model": "The fact model's name. A small, cheap model is usually enough: it gets about one request for each passage.",
        "facts_requests_per_minute": "Your limit at that service. 0 means no limit. Reading then takes longer, and uploads still "
                                     "go first.",
        "facts_instructions": "Your own wishes for reading facts, such as which kinds of names matter. They count for passages read "
                              "from then on; `ragdev facts --again` reads all of them again.",
    }),
    ("Reading files", "Limits that protect the server, and how text is cut into passages.", {
        "chunk_size": "The longest passage, in characters. Smaller ones are found more exactly, larger ones say more. " + REBUILD,
        "chunk_overlap": "How many characters a passage repeats from the one before, so that nothing is lost at a cut. " + REBUILD,
        "file_readers": "Names of installed readers for other formats, or for replacing a built-in one. They run with the server's "
                        "rights, so install only what you trust. See [Your own file readers](extend.md).",
        "text_splitter": "Name of an installed splitter that cuts text into passages instead of the built-in one. " + REBUILD,
        "extensions_dir": "The folder that holds the packages of your own readers and splitters. Docker installations use "
                          "`extensions` in the installation folder. Empty looks among the installed Python packages.",
        "csv_delimiter": "`auto`, `comma`, `semicolon`, `tab` or `pipe`. Name it if columns are read wrongly. " + REBUILD,
        "max_file_bytes": "The largest file accepted.",
        "max_extracted_chars": "The most text taken from one file.",
        "max_pdf_pages": "The most pages read from one PDF.",
        "max_archive_entries": "The most parts a Word file may hold. Protects against files made to do harm.",
        "max_archive_uncompressed_bytes": "The largest a Word file may become when unpacked. Protects against files made to do harm.",
        "parser_timeout_seconds": "How long reading one file may take before it is stopped.",
    }),
    ("Capacity and limits", "How much happens at once.", {
        "max_concurrent_queries": "Questions answered at the same time. Use 1 for a model on this computer.",
        "max_queued_queries": "Questions that may wait for their turn. Any more are refused with `query_capacity_exceeded`.",
        "query_queue_timeout_seconds": "How long a question waits for its turn before it is refused.",
        "caller_requests_per_minute": "Requests allowed for each app and person. 0 means no limit.",
        "max_queued_jobs": "Uploads and deletions that may wait. Any more are refused with `job_queue_full`.",
        "job_lease_seconds": "How soon another worker may take over from one that stopped without a word.",
        "min_free_disk_bytes": "New files are refused when less than this is free.",
    }),
    ("Remembering and measuring", "Optional services.", {
        "redis_url": "Address of Redis, which remembers answers and counts requests. Empty: nothing is remembered.",
        "redis_password": "Password for Redis.",
        "answer_cache_seconds": "How long an answer to exactly the same question is remembered. 0 remembers none. A changed library "
                                "is always noticed.",
        "metrics_port": "Port for Prometheus figures, on this computer only. 0 means off.",
    }),
    ("Where data is kept", "The Docker installer sets these. Moving them needs the data moved too.", {
        "data_dir": "Folder for the database, original files and indexes.",
        "allowed_import_roots": "Folders that `ragdev import` may read from.",
        "collection_id": "The shared collection for files added by an administrator. Changing it hides none of the existing ones.",
        "collection_name": "Name of the passages' store in Chroma. Changing it starts an empty one. " + REBUILD,
        "chroma_mode": "`embedded` keeps vectors in this program, `http` uses the Chroma service.",
        "chroma_host": "Address of the Chroma service, which must be on this computer.",
        "chroma_port": "Port of the Chroma service.",
        "neo4j_uri": "Address of Neo4j, which holds the links between documents, names and facts.",
        "neo4j_username": "User name for Neo4j.",
        "neo4j_password": "Password for Neo4j.",
        "neo4j_database": "Name of the database in Neo4j.",
        "enabled_engines": "Search engines in use. `graph` is the only one.",
    }),
    ("Addresses and sign-in", "The Docker installer sets these to match Keycloak. A wrong one stops everybody signing in.", {
        "public_base_url": "Address people and apps use. Must be HTTPS unless it is on this computer.",
        "brand_dir": "The folder with your own name, colours and logo for the pages, which `ragdev brand` fills. Docker "
                     "installations use `brand` in the installation folder.",
        "identity_issuer_url": "Address of the Keycloak realm, exactly as its tokens name it.",
        "identity_ca_file": "Certificate file of a private authority that signed Keycloak's address.",
        "identity_browser_client_id": "Keycloak client for signing in on the web pages.",
        "identity_browser_client_secret": "Secret of that client.",
        "identity_resource_client_id": "Keycloak client the server uses to check tokens.",
        "identity_resource_client_secret": "Secret of that client.",
        "identity_admin_client_id": "Keycloak client for `ragdev accounts` and `ragdev apps`.",
        "identity_admin_client_secret": "Secret of that client. Only host commands need it, never the server.",
        "identity_required_scope": "Permission every token needs for reading.",
        "identity_write_scope": "Permission an app's token needs for adding and deleting files.",
        "identity_mcp_audience": "Must be `public_base_url` followed by `/mcp`.",
        "identity_flow_signing_key": "Protects the steps of signing in. At least 32 characters; changing it ends sign-ins under way.",
        "identity_http_timeout_seconds": "How long to wait for Keycloak.",
        "browser_cookie_secure": "Sends cookies over HTTPS only. Turn it off only for plain HTTP on this computer.",
        "browser_max_request_bytes": "The largest request from the web pages and MCP, not counting files.",
        "browser_max_fetch_chars": "The most text shown when a source is opened.",
        "signup_enabled": "No longer used. Kept so that older settings still load.",
    }),
)


def explained() -> dict[str, str]:
    """Every setting with its description."""
    return {name: text for _, _, items in GUIDE for name, text in items.items()}
