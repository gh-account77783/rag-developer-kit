# Documentation

[Open the guide](index.md). To build the site from the repository root, use a
separate Python 3.13 environment.

```sh
python -m pip install ".[docs]"
python tools/build_reference.py
python -m sphinx -W --keep-going -b html documentation documentation/_build/html
```

Keep the generated Markdown and OpenAPI file in version control. Run
`python -B -m unittest tests.contracts.test_documentation tests.contracts.test_examples`
in the test environment to check coverage and exercise the tutorials.
