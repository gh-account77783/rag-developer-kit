# RAG Developer Kit Python client

```sh
pip install rag-developer-kit-client
```

Ask the server's operator to create your app. The command prints its private
details once; save them as `app.json`.

```python
from rag_developer_kit_client import RagDev

rag = RagDev.from_file("app.json")
rag.upload("contract.pdf")                       # waits until it can be searched

answer = rag.ask("When does the contract end?")
for sentence in answer.sentences:
    where = ", ".join(f"{source.document} {source.locator}" for source in sentence.sources)
    print(f"[{sentence.support}] {sentence.text} ({where})")
```

| Call | Does |
| --- | --- |
| `rag.ask(question, collections=, documents=, remove_unsupported=, use_graph=)` | Answers from your documents |
| `rag.search(question, collections=, documents=, limit=, use_graph=)` | Passages for your own model, best first |
| `rag.verify(sentences, sources, question=)` | Checks sentences written anywhere against sources you give |
| `rag.upload(path)` or `rag.upload(data, "name.pdf")` | Adds a document, or replaces one with the same name |
| `rag.documents()`, `rag.document(id)`, `rag.delete(id)` | Lists, checks, erases |
| `rag.collections()`, `rag.create_collection(name)` | Groups documents |

`answer.found` is false when your documents do not contain an answer.
Each sentence is `supported`, `unsupported` or `unchecked`; only show `supported`
ones as fact. Errors are `RagDevError` with a `status` and a `code`.

Instead of a file, `RagDev.from_env()` reads `RAGDEV_URL`,
`RAGDEV_CLIENT_ID`, `RAGDEV_CLIENT_SECRET` and `RAGDEV_TOKEN_URL`.

An app in its own container, on the same computer as a local RAG Developer Kit server,
needs the computer's own network: `docker run --network host ...`. In public mode
it needs nothing special.
