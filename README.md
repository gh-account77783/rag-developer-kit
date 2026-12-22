# RAG Developer Kit

Build an app that answers questions from your files and shows the evidence
for each sentence. Use the Python client, REST API or MCP. You can also
retrieve passages for your own model and check a draft against supplied text.

## Install

The commands below install release **0.2.2**. To try unreleased changes, use the
[development build](https://github.com/gh-account77783/rag-developer-kit/blob/master/deploy/docker/README.md#build-from-source).

For a local server on Linux or Ubuntu under WSL with Docker Compose, download
and inspect the installer. It pulls versioned images, creates a private
installation and asks which models to use:

| Choice | Needs |
| --- | --- |
| 1. NVIDIA | A key; the free tier allows about 30 requests a minute |
| 2. Amazon Bedrock | A key |
| 3. Ollama | 16 GB of memory; your text stays on this computer |
| 4. Another OpenAI-compatible service, such as OpenAI or Mistral | Its address and a key |
| 5. No model | Nothing. Good for a first try; answers are copied sentences |

```sh
curl -fL https://raw.githubusercontent.com/gh-account77783/rag-developer-kit/v0.2.2/setup.sh -o setup.sh
less setup.sh
bash setup.sh "$HOME/ragdev"
```

Open [the reader](http://localhost:8000) and change the temporary password.
The [Docker guide](https://github.com/gh-account77783/rag-developer-kit/blob/master/deploy/docker/README.md) covers registries, development
builds and upgrading. For a native installation, install the server with
`python -m pip install rag-developer-kit==0.2.2` on Python 3.13. Run
`ragdev --help`. Native deployments need separate storage, identity and model services.

## Your first question in five minutes

With a running server, create a test app in a private directory and install the
client in your Python environment. Keep `app.json` out of source control.

```sh
umask 077
mkdir -m 700 "$HOME/port-app"
cd "$HOME/port-app"
"$HOME/ragdev/ragdev" admin apps create port > app.json
python -m pip install rag-developer-kit-client==0.2.2
```

```python
from rag_developer_kit_client import RagDev

with RagDev.from_file("app.json") as rag:
    guide = rag.upload(b"The harbour gate opens at 06:30 every day.", "harbour.txt")
    answer = rag.ask("When does the harbour gate open?", documents=[guide.id])
    print(answer.text)
    for source in answer.sources:
        print(source.document, source.version_id, source.locator, source.excerpt)
```

Look for **06:30** and the cited passage. Review sentence support before showing
answers to users. Hosted profiles send content to the chosen providers.

[Get started](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/start.md) · [Models](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/models.md) · [Tutorials](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/tutorials.md) ·
[REST](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/API.md) · [Python](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/python.md) ·
[MCP](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/AUTH_AND_MCP.md) · [Operations](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/operations.md) ·
[All guides](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/index.md)

## Current validation boundary

The offline suite uses stand-in models. A diagnostic installation tests retrieval
and citations. Validate your own model quality, load, recovery and access rules
before relying on a deployment. Production capacity and native platform support
are still under review. See [changes and upgrades](https://github.com/gh-account77783/rag-developer-kit/blob/master/CHANGELOG.md) and
[security reporting](https://github.com/gh-account77783/rag-developer-kit/blob/master/SECURITY.md).

## Licence

Copyright 2026 Gaurav Gupta. The server is available under AGPL-3.0-only or a
commercial licence on request at gauravgupta.next@gmail.com. The Python client
and examples use Apache-2.0. See [licensing](https://github.com/gh-account77783/rag-developer-kit/blob/master/LICENSING.md).
[Outside contributions](https://github.com/gh-account77783/rag-developer-kit/blob/master/CONTRIBUTING.md) remain closed pending a contributor agreement.
