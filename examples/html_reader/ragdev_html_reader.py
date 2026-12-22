"""Reads HTML pages, one section for each heading, using only Python's standard library."""
from html.parser import HTMLParser

from rag_developer_kit.extend import CannotRead, Section

HEADINGS = {"h1", "h2", "h3", "h4", "h5", "h6"}
BLOCKS = HEADINGS | {"p", "li", "tr", "br", "div", "section", "article", "pre", "blockquote"}
SKIPPED = {"script", "style", "template", "noscript", "head"}


class _Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.sections, self.heading, self.text, self.title, self.skipping = [], "", [], None, 0

    def finish(self):
        text = "\n".join(line for part in "".join(self.text).split("\n") if (line := " ".join(part.split())))
        if text:
            place = f'section "{self.heading}"' if self.heading else "start of the page"
            self.sections.append(Section(f"{self.heading}\n{text}" if self.heading else text, place))
        self.text = []

    def handle_starttag(self, tag, attrs):
        if tag in SKIPPED:
            self.skipping += 1
        elif tag in HEADINGS:
            self.finish()
            self.title = []
        elif tag in BLOCKS:
            self.text.append("\n")
        elif tag in {"td", "th"}:
            self.text.append(" ")

    def handle_endtag(self, tag):
        if tag in SKIPPED:
            self.skipping = max(0, self.skipping - 1)
        elif tag in HEADINGS and self.title is not None:
            self.heading, self.title = " ".join("".join(self.title).split()), None

    def handle_data(self, data):
        if not self.skipping:
            (self.text if self.title is None else self.title).append(data)


class HtmlReader:
    suffixes = (".html", ".htm")
    media_type = "text/html"
    version = "1"

    def read(self, path):
        try:
            source = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError as exc:
            raise CannotRead("The page is not UTF-8") from exc
        page = _Page()
        page.feed(source)
        page.close()
        page.finish()
        return page.sections
