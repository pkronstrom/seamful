"""The view page: one self-contained HTML document, drawn in the browser from the overview
embedded in it as JSON. Nothing is loaded from the network."""

import html
import json
from pathlib import Path

ASSETS = Path(__file__).parent / "assets"


def _asset(name: str) -> str:
    return (ASSETS / name).read_text(encoding="utf-8")


def render(overview: dict) -> str:
    """The complete HTML document for this overview. In the embedded JSON every `<` is
    escaped, so nothing in the data can end its script element."""
    return _asset("view.html").format(
        name=html.escape(overview["project"]),
        css=_asset("view.css"),
        js=_asset("view.js"),
        data=json.dumps(overview, ensure_ascii=False).replace("<", "\\u003c"),
    )
