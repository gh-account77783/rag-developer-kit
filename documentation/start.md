# Your first question

Use a disposable app and a small, non-sensitive file. Allow time for image
downloads on the first run. The five-minute exercise starts with a running server.

## Start a server

For a published release use Linux x86-64 or Ubuntu under WSL, Docker Engine,
Compose 2.24 or newer, Python 3.11 or newer, Bash and curl. The Python steps
below also need `venv`: on Ubuntu, `sudo apt install python3-venv`. Run as your regular
user with Docker access. Keep the installation on a private Linux filesystem.
The commands install release 0.3.3.

```sh
curl -fL https://raw.githubusercontent.com/gh-account77783/rag-developer-kit/v0.3.3/setup.sh -o setup.sh
less setup.sh
bash setup.sh "$HOME/ragdev"
```

Choose **5** to try retrieval without a model key. This profile quotes matching
sentences. [Models](models.md) compares the five options and shows how to change
your mind later. Options 1, 2 and 4 send content to a provider. Choose 3 for
[local models](tutorials.md). Enter an email for the administrator. Keep the
temporary password private and change it when signing in at
[the reader](http://localhost:8000). Sign-in uses port 8001. Keep both local.

An administrator adds shared files on the Documents page:

![The Documents page, where files are added and each one shows whether it is ready](images/documents.png)

If the installer says **not ready**, a model failed its check. Fix what it names
before uploading, or start again with option 5 in a new directory.

## Give an app its own library

Run these commands in a private shell on the server. Use a new destination for
each credential file. It contains the secret shown once by the launcher.

```sh
umask 077
mkdir -m 700 "$HOME/port-app"
cd "$HOME/port-app"
"$HOME/ragdev/ragdev" admin apps create port > app.json
python3 -m venv .venv
. .venv/bin/activate
python -m pip install rag-developer-kit-client==0.3.3
```

## Ask and inspect the evidence

Save the following as `ask.py` and run `python ask.py` in the same directory.

```python
from rag_developer_kit_client import RagDev

with RagDev.from_file("app.json") as rag:
    guide = rag.upload(b"The harbour gate opens at 06:30 every day.", "harbour.txt")
    answer = rag.ask("When does the harbour gate open?", documents=[guide.id])
    if not answer.found:
        print("No evidence found.")
    for sentence in answer.sentences:
        print(sentence.support, sentence.text)
        for source in sentence.sources:
            print(source.document, source.version_id, source.locator, source.excerpt)
```

Look for **06:30** and **harbour.txt**. Keep the version and locator with each
citation. With option 5 the answer is a copied
sentence, so `answer.found` can be true for a question it does not really answer,
such as when the gate shuts. A support label only describes the evidence available to the checker.
Review unchecked statements before relying on them.

To stop services, run `"$HOME/ragdev/ragdev" down`. Start the same installation
with `bash setup.sh "$HOME/ragdev"` from the directory containing the installer.
Keep the private settings directory and volumes together.

## Other installation paths

The server package requires Python 3.13. Run `python -m pip install rag-developer-kit==0.3.3`
and `ragdev --help` in a fresh environment. The `ragdev` package is an alias.
A native service also needs storage, identity, model configuration and a worker.
Use [the Docker guide](https://github.com/gh-account77783/rag-developer-kit/blob/master/deploy/docker/README.md)
for development builds or the alternative image registry.
