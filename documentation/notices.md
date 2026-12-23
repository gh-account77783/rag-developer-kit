# Third-party software and models

Copyright and licence terms for each component remain with its respective authors.
The kit's server and client terms apply to the kit's own code.

## Files in the application image

The build records actual installed versions, file paths and SHA-256 digests in
`/opt/ragdev/share/ragdev/third-party/index.json`. Inspect a release without
starting the server, replacing the tag with your installed version.

```sh
docker run --rm --network none --entrypoint cat ghcr.io/gh-account77783/rag-developer-kit:0.3.2 \
  /opt/ragdev/share/ragdev/third-party/index.json
```

- **Python.** The index points to licence and notice files retained alongside
  installed distributions, including bundled library notices. The image contains
  [CPython](https://docs.python.org/3/license.html) from the official
  [Python image](https://github.com/docker-library/python).
  The FlatBuffers and Tokenizers wheels omit their licence texts. The build
  adds the Apache-2.0 texts from [FlatBuffers](https://github.com/google/flatbuffers/blob/7e163021e59cca4f8e1e35a7c828b5c6b7915953/LICENSE)
  and [Tokenizers](https://github.com/huggingface/tokenizers/blob/88a4498ad4ea1a9487b0a9b0ff881383fd5a06a3/LICENSE).
  See the index for selected wheel hashes and source revisions.
- **Debian.** Find each package's copyright file under
  `/usr/share/doc/<package>/copyright` and referenced common licences under
  `/usr/share/common-licenses`. Keep both when copying the image.
- **Web client.** The server wheel includes
  `rag_developer_kit/web/static/THIRD_PARTY_NOTICES.txt`. The source copy
  is `assets/web/THIRD_PARTY_NOTICES.txt`. The frontend lock and build
  manifest record the selected packages and built assets.

## Images and services

The identity image extends Keycloak with the kit's theme and password-change
listener. Keep the notices in the upstream image. Compose pulls the other
services separately. Follow the links for the primary software's terms.
Each image can include further operating-system packages with their own terms.

| Service | Default image | Project licence |
| --- | --- | --- |
| Keycloak | `quay.io/keycloak/keycloak:26.7.5` | [Apache-2.0](https://github.com/keycloak/keycloak) |
| PostgreSQL | `postgres:17.11-bookworm` | [PostgreSQL](https://www.postgresql.org/about/licence/) |
| Neo4j Community | `neo4j:2026.04.0` | [GPL-3.0](https://github.com/neo4j/neo4j) |
| Redis | `redis:8.8.6-alpine` | [AGPLv3, RSALv2 or SSPLv1](https://redis.io/legal/licenses/) |
| Caddy | `caddy:2.11.7-alpine` | [Apache-2.0](https://github.com/caddyserver/caddy) |
| Ollama | `ollama/ollama:0.34.0` | [MIT](https://github.com/ollama/ollama) |
| Prometheus | `prom/prometheus:v3.16.0` | [Apache-2.0](https://github.com/prometheus/prometheus) |
| Grafana | `grafana/grafana:13.4.0` | [AGPL-3.0 with listed exceptions](https://github.com/grafana/grafana) |

[uv](https://github.com/astral-sh/uv) and [Temurin](https://adoptium.net/temurin/)
are build tools. The documentation build uses the [docs extra](DEPENDENCIES.md).

## Model downloads

The application image contains no model weights from the following projects.
Ollama retrieves selected models during local setup. Review terms for the exact
download, its base model and bundled files before redistribution.

| Use | Model | Published terms |
| --- | --- | --- |
| Local answers and optional fact extraction | [Qwen3 4B](https://ollama.com/library/qwen3:4b) | Apache-2.0 |
| Local embeddings | [BGE-M3](https://huggingface.co/BAAI/bge-m3) | MIT |
| Optional operator-supplied reranker | [BGE reranker v2 M3](https://huggingface.co/BAAI/bge-reranker-v2-m3) | Apache-2.0 |

Hosted models and custom downloads are chosen by the operator. Check provider
terms and data handling before sending passages, questions or answers.
