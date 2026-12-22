# RAG Developer Kit

Build a question-answering app over private files. Ask for an answer with citations,
retrieve passages for your own model, or check a draft against the text you supply.

Start with [one file and one question](start.md). Then [connect an app](tutorials.md)
or [use an MCP client](AUTH_AND_MCP.md). The [operations guide](operations.md)
covers accounts, backups, upgrades and failure recovery. To pick a provider,
mix two of them or change a key, see [models](models.md).

To fit it to your files, [change its settings and instructions](customize.md),
[add a file reader](extend.md) and [measure the answers](evaluate.md).

```{toctree}
:maxdepth: 2
:caption: Build an app

start
tutorials
models
AUTH_AND_MCP
operations
```

```{toctree}
:maxdepth: 2
:caption: Make it your own

customize
evaluate
extend
ARCHITECTURE
```

```{toctree}
:maxdepth: 1
:caption: Reference

API
python
commands
settings
errors
DEPENDENCIES
notices
RELEASE_BUNDLES
```

Download the {download}`OpenAPI schema <openapi.json>` for client generation.
For an installed service, use its own `/v1/openapi.json`.
