# Your own file readers and splitters

The kit reads PDF, Word, text, Markdown and CSV files. To read another format,
to read one of these differently, or to split text your own way, write a small
Python package.

```{warning}
A reader or splitter is code that runs with the rights of the server. It is
loaded only in the separate process that reads one file at a time, with a time
limit and without your keys in its environment. That is no sandbox: it can reach
the server's files and network. Install only what you trust.
```

## Write a reader

A reader has the file endings it reads, a media type, a version and one method:

```python
import json

from rag_developer_kit.extend import CannotRead, Section


class NotebookReader:
    suffixes = (".ipynb",)
    media_type = "application/x-ipynb+json"
    version = "1"

    def read(self, path):
        try:
            cells = json.loads(path.read_text(encoding="utf-8"))["cells"]
        except (ValueError, KeyError) as exc:
            raise CannotRead("This is not a notebook") from exc
        for number, cell in enumerate(cells, 1):
            yield Section("".join(cell["source"]), f"cell {number}")
```

- A `Section` is text that belongs together. Its `place` is what a citation names.
  Long sections are split into passages. Very short ones are found less well, so
  join lines that say little alone.
- Change `version` whenever the same file would give other text. Files uploaded
  again are then read again.
- Raise `CannotRead` for a damaged file. Its message is for the administrator;
  the person who uploads only learns that the file could not be read.
- A reader for `.pdf` or another built-in ending replaces the built-in one.

Name it in the package's `pyproject.toml`:

```toml
[project.entry-points."rag_developer_kit.readers"]
notebook = "my_package:NotebookReader"
```

The [HTML reader](https://github.com/gh-account77783/rag-developer-kit/tree/master/examples/html_reader)
is a complete package to copy.

## Write a splitter

A splitter says where each passage of a section starts and ends:

```python
import re


class ClauseSplitter:
    """One passage for each numbered clause."""
    version = "1"

    def split(self, text, size, overlap):
        starts = [0, *(found.start() for found in re.finditer(r"(?m)^\d+\.\s", text) if found.start())]
        for start, end in zip(starts, [*starts[1:], len(text)]):
            for part in range(start, end, size):
                yield part, min(part + size, end)
```

```toml
[project.entry-points."rag_developer_kit.splitters"]
clauses = "my_package:ClauseSplitter"
```

`size` and `overlap` are the settings `chunk_size` and `chunk_overlap`. Passages must
be in order and lie inside the text, and none may be longer than four times
`chunk_size`. Text that no passage covers cannot be found.

## Install it

In a Docker installation, packages go into the `extensions` folder, which upgrades
leave alone:

```sh
python3 -m pip install --target "$HOME/ragdev/extensions" ./html_reader
chmod -R a+rX "$HOME/ragdev/extensions"
```

If the package needs others with compiled parts, install it with the Python
version of the kit:

```sh
docker run --rm -v "$HOME/ragdev/extensions:/out" -v "$PWD:/source" -w /source \
  python:3.13-slim pip install --target /out ./my_package
```

Turn it on in `reader.toml`, then restart and look:

```toml
file_readers = ["html"]
text_splitter = "clauses"
```

```sh
./ragdev restart reader worker
./ragdev admin doctor
```

`doctor` lists `extensions` and, if one cannot be loaded, the reason. The server
does not start with a reader that cannot be loaded. The Documents page then offers
the new ending. A backup does not hold the folder, so keep the packages.

Without Docker, install the package beside the server, or set `extensions_dir`.
Raise `parser_timeout_seconds` for a slow reader, such as one that recognises
scanned text.
