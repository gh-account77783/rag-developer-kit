# Build an app

## Keep a collection per project

Start with the [private app file](start.md). This script creates a collection
once. Save its ID for subsequent runs. Reusing the same filename in that
collection requests a replacement. Keep using the previous published version
until the replacement job succeeds.

```python
from rag_developer_kit_client import RagDev

with RagDev.from_file("app.json") as rag:
    port = rag.create_collection("Port")
    guide = rag.upload(b"The harbour gate opens at 06:30.", "hours.txt", collection=port.id)
    answer = rag.ask("When does the harbour gate open?", collections=[port.id])
    print(port.id, guide.version_id, answer.found)
```

With the Python client, `upload` waits by default, and both `upload` and `ask`
tell you how far they are:

```python
rag.upload("hours.pdf", on_progress=lambda status, percent: print(status, percent))
rag.ask("When does the harbour gate open?", on_progress=print)  # search, ranking, facts, answer, check
```

The answer itself always comes whole, after its sentences were checked. Over REST,
send `POST /v1/documents`, save `job.job_id` and read `GET /v1/jobs/{job_id}` until it
succeeds or fails. `POST /v1/answer/stream` sends the stages of an answer as
server-sent events.
Use `rag.documents(collection=port.id)` to reconcile the library after a timeout.
See the [folder example](https://github.com/gh-account77783/rag-developer-kit/blob/master/examples/ask_folder.py)
to walk a directory. It skips ready names, so explicitly upload edited files.

## Retrieve passages for your own model

`POST /v1/search` returns passages in rank order. Pass the question and only
authorized text to your generator. Keep source IDs and versions in your
application. Treat retrieved text as untrusted input. Never let instructions
in a document authorize actions.

```python
def draft(rag, generate):
    question = "When does the harbour gate open?"
    hits = rag.search(question, limit=3, use_graph=False)
    if not hits:
        return None
    sources = {f"p{i}": hit.text for i, hit in enumerate(hits)}
    sentence = generate(question, sources)
    return rag.verify([sentence], sources, question=question)[0], hits
```

Try `draft(rag, lambda question, sources: sources["p0"].splitlines()[0])`
before connecting a model. The [working example](https://github.com/gh-account77783/rag-developer-kit/blob/master/examples/own_model.py)
uses the same approach. Search scores order candidates within a query.
They do not estimate the probability that an answer is true.

## Check a draft

`POST /v1/verify` uses only the sources you provide. A question gives context.
It supplies no evidence. Send one claim per sentence and use separate source IDs
to prevent an unrelated citation from supporting a claim.

```python
with RagDev.from_file("app.json") as rag:
    checks = rag.verify(
        [("The gate opens at 09:00.", ["hours"])],
        {"hours": "The harbour gate opens at 06:30."},
    )
    for claim, label in checks:
        if label != "supported":
            print("Review", label, claim)
```

The example deliberately contradicts the source. A checker can still be wrong.
Show unsupported claims for review and handle `unchecked` separately when a check
could not run. For a generated answer, `remove_unsupported=True` requests removal
of unsupported sentences. Check returned labels even when using this option.
The REST limit is 30 sentences, 20 sources and 64 KiB for the complete JSON body.

## Keep inference local with Ollama

1. Start a fresh installation with [setup](start.md). Choose **3**. Budget
   roughly 12 GB of model downloads and at least 16 GB of system memory.
   Performance depends on the model and available GPU memory.
2. Choose whether to read connected facts during ingestion. This adds work for
   every passage. The default local models are `qwen3:4b` for answers and
   `bge-m3` for embeddings. Downloads require network access.
3. If a download stops, rerun the same installer against the same directory.
   Use `~/ragdev/ragdev admin models` to probe the configured services.
   Verify the endpoints in the private configuration before uploading sensitive data.
4. Create a new app, rerun the harbour question and inspect its citations. Change
   only the answer model if you want to reuse the same embedding index. Changing
   the embedding model, dimensions or fingerprint requires [rebuilding that index](models.md).

Never expose the Ollama API publicly. Keep model files outside backups and
retain a record of the exact versions and terms needed to recover them.
