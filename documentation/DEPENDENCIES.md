# Dependency Inventory

The Docker deployment installs the hash-pinned lists
`deploy/docker/requirements-hosted.txt` (cloud models) or `requirements-local.txt`
(adds the CPU reranker) with uv 0.11.16, MIT or Apache-2.0. Both lists are resolved
from `pyproject.toml` under the constraint files below. Its default image families are
Python 3.13.17/bookworm, PostgreSQL 17.11, Keycloak 26.7.5, Neo4j Community
2026.04.0, Ollama 0.34.0, Caddy 2.11.7 and Redis 8.8.6. The optional monitoring
file adds Prometheus 3.16.0 (Apache-2.0) and Grafana 13.4.0 (AGPL-3.0). Redis is
licensed under RSALv2, SSPLv1 or AGPL-3.0. Redis and Grafana are run as their
publishers' unmodified images, downloaded by the operator, in their own containers. The existing Keycloak provider is
built with Temurin 21.0.12.1. Images are selected by version tags. Model weights
are separate downloads. The local setup option fetches them during installation.

## Installable package

The server targets CPython 3.13. Node is needed to build and test the frontend.

| Purpose | Direct dependency |
| --- | --- |
| Application HTTPS trust bundle | `certifi==2026.10.19` |
| Vector store | `chromadb==1.5.9` |
| Graph client | `neo4j==6.3.0` |
| PDF text extraction | `pypdf==6.18.0` |
| Tables of a PDF, and pictures of its pages | `pypdfium2==5.14.0` (BSD-3-Clause and Apache-2.0, with PDFium) |
| MCP protocol/resource server | `mcp==2.0.1` |
| OIDC ID-token validation | `PyJWT==2.15.1` |
| Browser/ASGI routes | `starlette==1.6.0` |
| REST API and its OpenAPI description | `fastapi==0.166.0` (MIT) |
| REST file uploads | `python-multipart==0.0.32` (Apache-2.0) |
| ASGI process | `uvicorn==0.53.0` |
| Remembered answers and shared request limits | `redis==8.2.0` (MIT) |
| Private operating figures | `prometheus-client==0.26.0` (Apache-2.0 and BSD-2-Clause) |
| Test/build command | `build==1.6.0` |
| Build backend | `setuptools==80.9.0` |
| Wheel construction | `wheel==0.45.1` |

Resolve Python packages with the constraints in `config/constraints`. Apply
`core-py313.txt`, `linux-py313.txt` and `engines-py313.txt` together. The Linux
overlay supplies uvloop. Docker installs separately hashed requirements.

The core constraint uses `certifi==2026.10.19` for the published CA trust update.
Python's [3.13.17 security release](https://www.python.org/downloads/release/python-31317/)
also updates its bundled pip/CA certificates for the emSign incident. Retained
older bundles qualify their recorded bytes; fresh candidates must qualify the
updated CA wheel and interpreter separately. Do not modify certificate bundles
manually or disable TLS verification to make an installation succeed.
Model and identity urllib clients share a verified SSL context loaded explicitly
from this unmodified public CA bundle, with hostname checking enabled. Application
HTTPS does not merge per-host trust stores; loopback HTTP remains available for
the private same-host development/service bindings.

## Optional inference profiles

| Package extra | Direct libraries |
| --- | --- |
| `pages` | `Pillow==13.0.0` (PDF page previews) |
| `rerank` | `sentence-transformers==6.1.0`, `torch==2.14.1` |

Installing an extra supplies dependencies; it does not enable anything by itself.
The base install does not require these libraries. Each profile shares the same
application identity, reader, MCP, source and job boundaries.

The native Windows `windows-service` extra explicitly supplies `pywin32==312`
with a Windows platform marker, matching the core constraint. A separate retained
maintenance interpreter uses it for the SCM dispatcher, per-service virtual
accounts, NTFS permissions and owned Job Objects. It adds no Linux runtime
dependency and requires no global pywin32 post-install registration. See the
Windows service procedure in `tools/WINDOWS_INSTALLATION.md`. The package contracts
alone do not qualify Windows services, model capacity, reboot or recovery.

Apply `config/constraints/engines-py313.txt` with the core and Linux constraints
when resolving any inference extra. These constraints guide the resolver. Use
[retained native bundles](RELEASE_BUNDLES.md) for offline installation and
check the revocation list there before using a saved bundle.

The reviewed x86-64 CPython 3.13 CPU artifacts and publisher hashes are in
`config/artifacts/cpu-torch-cp313.json`. Supply those downloaded local wheels to
the collector with `--artifact`; the constraints require their `+cpu` versions.
Do not let a generic Linux PyPI torch install select CUDA dependencies on a
CPU-only host. Windows 11 and Server 2025 still need separate native acceptance
although they share compatible wheel tags. Neither metadata resolution nor an
upstream import smoke establishes RAG Developer Kit engine/service/quality acceptance.

Models remain separate revision-pinned assets with independently verified file
hashes and terms. Model cards, backbone terms and bundled notices require rights
review. Use verified local paths with downloads and remote code disabled in
runtime adapters; no upstream cloud/MCP/server boundary is selected by an extra.

Most transitive packages enter through Chroma, including its HTTP, ONNX Runtime,
OpenTelemetry, Kubernetes-client, tokenization, validation, and CLI stacks. Neo4j
adds `pytz`; pypdf has no active runtime dependency in this resolution; `build`
adds packaging and build-hook support. `oauthlib` and `requests-oauthlib` appear
transitively through Chroma's Kubernetes client. Their presence does not implement
or select RAG Developer Kit user authentication.

## Models and identity

The local Docker profile uses Ollama with `qwen3:4b` and `bge-m3` (1024 dimensions).
Keep the model fingerprint and index together. The diagnostic profile uses hash
embeddings. Changing embedding identity requires rebuilding vectors.

Keycloak manages browser and MCP authorization. PostgreSQL stores identity data.
See [sign-in and MCP](AUTH_AND_MCP.md) for the grant and callback requirements.

## Documentation only

The `docs` extra pins [Sphinx 9.2.0](https://pypi.org/project/Sphinx/9.2.0/)
(BSD-2-Clause), [PyData Sphinx Theme 0.25.0](https://pypi.org/project/pydata-sphinx-theme/0.25.0/)
(BSD), [MyST Parser 5.2.1](https://pypi.org/project/myst-parser/5.2.1/) (MIT)
and [sphinxcontrib-mermaid 2.1.1](https://pypi.org/project/sphinxcontrib-mermaid/2.1.1/)
(BSD-2-Clause). Use a separate environment for site builds. The reader and
worker do not import the documentation toolchain.

## Static reader and local answer context

The reader build uses React/React DOM 19.3.1, TypeScript 7.0.2 and Vite 8.3.5
with Node 24.22.1. `frontend/package-lock.json` retains exact public npm artifact
integrities. `assets/web/THIRD_PARTY_NOTICES.txt` contains the retained software
notices; its presence is not a blanket software/model/data rights clearance.
Production serves the generated files from Python and does not require Node.

Local Ollama requests explicitly allocate `answer_local_context_tokens`
(default 16384, supported range 1024–32768), in addition to the character and
output budgets. The provider identity records that allocation. This avoids
depending on the runtime's hardware-dependent default; increased context uses
more memory and still needs qualification on the target host. Hosted requests
leave context allocation to their provider.

## Maintenance rule

For every dependency change:

1. Update the direct pin and regenerate the clean resolver snapshot.
2. Run `pip check`, offline tests, and the relevant real integration on Ubuntu and
   Windows.
3. Record model/service versions and hashes separately from Python packages.
4. Review licenses and distribution terms before release packaging.
5. Inspect the final wheel and source archive so development assets, model weights,
   credentials, and private planning files are absent.
