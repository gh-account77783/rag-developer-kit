# RAG Developer Kit

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25526061.svg)](https://doi.org/10.5281/zenodo.25526061)

Build an app that answers questions from your files and shows the evidence
for each sentence. Use the Python client, REST API or MCP. You can also
retrieve passages for your own model and check a draft against supplied text.

![The reader: an answer, the exact words it rests on, and the source opened at that place](https://raw.githubusercontent.com/gh-account77783/rag-developer-kit/v0.4.2/documentation/images/ask.png)

*The reader without a model, so the sentence is copied and not checked. With one, each
sentence is marked as backed by its sources or not.*

## Install

The commands below install release **0.4.2**. To try unreleased changes, use the
[development build](https://github.com/gh-account77783/rag-developer-kit/blob/master/deploy/docker/README.md#build-from-source).

For a local server on Linux or Ubuntu under WSL with Docker Compose, download
and inspect the installer. It pulls versioned images, creates a private
installation and asks which models to use. It runs nine containers, which need about
2 GB of memory and 4 GB of disk with hosted models; a model on your computer needs more.

| Choice | Needs |
| --- | --- |
| 1. NVIDIA | A key; the free tier allows about 30 requests a minute |
| 2. Amazon Bedrock | A key |
| 3. Ollama | 16 GB of memory; your text stays on this computer |
| 4. Another OpenAI-compatible service, such as OpenAI or Mistral | Its address and a key |
| 5. No model | Nothing. Good for a first try; answers are copied sentences |

**Decide about charts now.** Grafana with charts and alerts cannot be added to an installation
later. For them, write `bash setup.sh --monitoring "$HOME/ragdev"` as the last line below. It adds two containers.

```sh
curl -fL https://raw.githubusercontent.com/gh-account77783/rag-developer-kit/v0.4.2/setup.sh -o setup.sh
less setup.sh
bash setup.sh "$HOME/ragdev"
```

Open [the reader](http://localhost:8000) and change the temporary password.
The [Docker guide](https://github.com/gh-account77783/rag-developer-kit/blob/master/deploy/docker/README.md) covers registries, development
builds and upgrading. For a native installation, install the server with
`python -m pip install rag-developer-kit==0.4.2` on Python 3.13. Run
`ragdev --help`. Native deployments need separate storage, identity and model services.

## Your first question in five minutes

With a running server, create a test app in a private directory and install the
client in your Python environment. Keep `app.json` out of source control.

```sh
umask 077
mkdir -m 700 "$HOME/port-app"
cd "$HOME/port-app"
"$HOME/ragdev/ragdev" admin apps create port > app.json
python -m pip install rag-developer-kit-client==0.4.2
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

## Make it your own

- [Settings and instructions](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/customize.md):
  every setting explained, and your own wishes for how answers are written.
- [File readers and splitters](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/extend.md):
  read more formats with a small Python package.
- [Your own name, colour and logo](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/operations.md#give-the-pages-your-own-look)
  on every page, with one command.
- [Test your own questions](https://github.com/gh-account77783/rag-developer-kit/blob/master/documentation/evaluate.md):
  measure what was found, what was right and what it cost, and compare two settings.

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
