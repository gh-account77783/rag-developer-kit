# Choose and change models

An installation uses up to five models. Only the first two are always needed.

| Job | Settings in `reader.toml` | Key in `reader.env` |
| --- | --- | --- |
| Writing answers | `answer_provider`, `answer_model`, `openai_base_url` | `RAGDEV_OPENAI_API_KEY` |
| Searching (embeddings) | `embedding_provider`, `embedding_model`, `embedding_model_id`, `embedding_dimension`, `embedding_base_url` | `RAGDEV_EMBEDDING_API_KEY`, or the answering key |
| Ranking results, optional | `reranker_provider`, `reranker_model`, `reranker_base_url` | `RAGDEV_RERANKER_API_KEY` |
| Connecting facts, optional | `facts_model`, `facts_base_url` | `RAGDEV_FACTS_API_KEY` |
| Checking answers, optional | `check_model`, `check_base_url` | `RAGDEV_CHECK_API_KEY`; without a model here, the answering model checks |

Both files are in the installation directory, normally `~/ragdev`.

## The five choices during setup

| Choice | Needs | Your text goes to |
| --- | --- | --- |
| 1. NVIDIA | A key from build.nvidia.com; the free tier allows about 30 requests a minute | NVIDIA |
| 2. Amazon Bedrock | A Bedrock API key; `us-west-2` unless a profile says otherwise | Amazon |
| 3. Ollama | About 12 GB of downloads and 16 GB of memory | Nowhere |
| 4. Another OpenAI-compatible service | Its address, a model name, a key, and an embedding model with its vector size | That service |
| 5. No model | Nothing | Nowhere. Answers are copied sentences, for trying the kit only |

## Change a key or an answering model

1. Edit `reader.env` for a key, or `reader.toml` for a model or address.
2. Run `./ragdev restart reader worker`.
3. Run `./ragdev admin models`. It asks each model one small question and shows
   the provider's own reason if one fails.

Nothing has to be rebuilt. The Admin page shows how each model's last use went.

## Use one provider for answers and another for searching

This also helps when one provider's embedding service is down. For example, to
answer with NVIDIA and search with Mistral, change these in `reader.toml`, below the
line `[ragdev]`:

```toml
embedding_provider = "openai"
embedding_base_url = "https://api.mistral.ai/v1"
embedding_model = "mistral-embed"
embedding_model_id = "mistral-embed"
embedding_dimension = 1024
reranker_provider = "none"
```

Add `RAGDEV_EMBEDDING_API_KEY="your-mistral-key"` to `reader.env`. Without that
key, `embedding_base_url` is ignored and the answering service is used. The
provider name `openai` means any service with an OpenAI-compatible API. Restart
and check as above. If files are already indexed, rebuild the library.

To search with a free model on this computer instead, run this before you add the first
file. Setup offers it too when the provider's search model fails. It takes about 11 GB of
disk and 2 GB of memory.

```sh
./ragdev use search-here            # add no-ranking if the ranking model fails as well
```

(rebuild)=
## Change the embedding model and rebuild

Vectors from different models cannot be compared, so every file has to be
indexed again. Until any file has been indexed, just change the settings.

1. Run `./ragdev backup`, and make sure you still have the original files.
2. In `reader.toml`, change the embedding settings **and** give
   `collection_name` a new value, such as `"ragdev_chunks_v2"`.
3. Run `./ragdev restart reader worker`, then `./ragdev admin models`.
4. Upload every file again under the same name. Shared files go through the
   Documents page; each app uploads its own files again. The same name in the
   same collection replaces the document and keeps its ID.
5. Run `./ragdev admin embedding-status`. When it reports `"compatible": true`,
   the rebuild is complete. Until then questions can fail,
   unless they name only files that are already rebuilt.

## Request limits

| Setting | Limits |
| --- | --- |
| `openai_requests_per_minute` | Answers, checks and embeddings that share the answering key |
| `facts_requests_per_minute` | Reading facts, about one request for each passage |
| `check_requests_per_minute` | A separate checking model |

Zero means no limit. One question uses several requests: usually one to search,
one or two to answer and one to check. A provider that allows only two requests
a minute therefore needs minutes for each answer. If a provider reports a rate
limit straight away, check whether your plan includes that model at all.

## Settings people change most

| Setting | What it does |
| --- | --- |
| `chunk_size`, `chunk_overlap` | Length of a passage in characters, and how much neighbours share. Smaller passages give more precise citations; larger ones keep more context. Applies to files uploaded afterwards |
| `retrieval_max_evidence` | How many passages the answering model may read |
| `answer_max_context_chars` | How much text in all those passages may hold |
| `graph_search` | Whether connected facts are followed across files |
| `answer_check` | Whether each sentence is checked against its passages |
| `answer_cache_seconds` | How long an answer is remembered; `0` turns it off |
| `max_concurrent_queries`, `max_queued_queries` | How many questions run and wait at once |

[All settings](settings.md) lists every name, type and default.
