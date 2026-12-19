# RAG Developer Kit

Build an app that answers questions from your files and shows the evidence
for each sentence. Use the Python client, REST API or MCP. You can also
retrieve passages for your own model and check a draft against supplied text.

## Install

The commands below target **0.2.0**. Until that release is published, use the
[development build](deploy/docker/README.md#build-from-source).

For a local server on Linux or Ubuntu under WSL with Docker Compose, download
and inspect the installer. It pulls versioned images and creates a private
installation. Choose **5** to try retrieval without a model key.

```sh
curl -fL https://raw.githubusercontent.com/gh-account77783/rag-developer-kit/v0.2.0/setup.sh -o setup.sh
less setup.sh
bash setup.sh "$HOME/ragdev"
```

Open [the reader](http://localhost:8000) and change the temporary password.
The [Docker guide](deploy/docker/README.md) covers registries, development
builds and upgrading. For a native installation, install the server with
`python -m pip install rag-developer-kit==0.2.0` on Python 3.13. Run
`ragdev --help`. Native deployments need separate storage, identity and model services.

## Your first question in five minutes

With a running server, create a test app in a private directory and install the
client in your Python environment. Keep `app.json` out of source control.

```sh
umask 077
mkdir -m 700 "$HOME/port-app"
cd "$HOME/port-app"
"$HOME/ragdev/ragdev" admin apps create port > app.json
python -m pip install rag-developer-kit-client==0.2.0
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

[Get started](documentation/start.md) · [Tutorials](documentation/tutorials.md) ·
[REST](documentation/API.md) · [Python](documentation/python.md) ·
[MCP](documentation/AUTH_AND_MCP.md) · [Operations](documentation/operations.md) ·
[All guides](documentation/index.md)

## Current validation boundary

The offline suite uses stand-in models. A diagnostic installation tests retrieval
and citations. Validate your own model quality, load, recovery and access rules
before relying on a deployment. Production capacity and native platform support
are still under review. See [changes and upgrades](CHANGELOG.md) and
[security reporting](SECURITY.md).

## Licence

Copyright 2026 Gaurav Gupta. The server is available under AGPL-3.0-only or a
commercial licence on request at gauravgupta.next@gmail.com. The Python client
and examples use Apache-2.0. See [licensing](LICENSING.md).
[Outside contributions](CONTRIBUTING.md) remain closed pending a contributor agreement.
