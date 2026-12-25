"""Public documentation. Building the site never starts the application."""
project = "RAG Developer Kit"
author = "Gaurav Gupta"
copyright = "2026, Gaurav Gupta"
release = "0.4.2"
extensions = ["myst_parser", "sphinxcontrib.mermaid"]
html_theme = "pydata_sphinx_theme"
html_title = f"{project} {release}"
html_theme_options = {
    "github_url": "https://github.com/gh-account77783/rag-developer-kit",
    "show_toc_level": 2,
}
exclude_patterns = ["_build", "README.md"]
