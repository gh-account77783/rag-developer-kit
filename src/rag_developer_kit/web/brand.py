"""An installation's own name, colours and logo, from a folder that its operator fills."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import html
import json
import logging
from pathlib import Path

log = logging.getLogger(__name__)
PRODUCT = "RAG Developer Kit"
LOGOS = {"logo.svg": "image/svg+xml", "logo.png": "image/png"}
MOST_BYTES = 512 * 1024


@dataclass(frozen=True)
class Brand:
    name: str = PRODUCT
    colour: str = "#08746c"
    files: tuple[tuple[str, str, bytes], ...] = ()  # Name, media type and content of each file that is served.

    @property
    def style(self) -> str:
        """The link to the installation's own styles, after the kit's."""
        return self._link("brand.css", '<link rel="stylesheet" href="{}">')

    @property
    def logo(self) -> str:
        return next((self._link(name, "{}") for name in LOGOS if self.file(name)), "")

    def file(self, name: str) -> tuple[str, bytes] | None:
        return next(((kind, content) for own, kind, content in self.files if own == name), None)

    def _link(self, name: str, form: str) -> str:
        found = self.file(name)
        return form.format(f"/assets/brand/{name}?v={hashlib.sha256(found[1]).hexdigest()[:16]}") if found else ""

    def text(self) -> str:
        return html.escape(self.name, quote=True)


def load(folder: Path | None) -> Brand:
    """What the folder holds. Anything missing or unusable leaves the kit's own look."""
    if folder is None:
        return Brand()
    files = []
    for name, kind in {"brand.css": "text/css; charset=utf-8", **LOGOS}.items():
        try:
            path = folder / name
            if path.is_file() and 0 < path.stat().st_size <= MOST_BYTES:
                files.append((name, kind, path.read_bytes()))
        except OSError as exc:
            log.warning("%s of the brand folder could not be read (%s)", name, type(exc).__name__)
    try:
        chosen = json.loads((folder / "brand.json").read_text(encoding="utf-8"))
        name, colour = chosen.get("name"), chosen.get("color")
    except FileNotFoundError:
        name = colour = None
    except (OSError, ValueError, AttributeError):
        log.warning("brand.json of the brand folder could not be read")
        name = colour = None
    return Brand(name if isinstance(name, str) and 0 < len(name) <= 60 else PRODUCT,
                 colour if isinstance(colour, str) and len(colour) == 7 and colour[0] == "#" and colour[1:].isalnum() else Brand.colour,
                 tuple(files))
