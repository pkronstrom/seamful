import json
import re
from html.parser import HTMLParser

from seamful import viewpage

OVERVIEW = {
    "project": "shop <b>",
    "recipes": ["python@project"],
    "modules": [
        {
            "name": "orders",
            "path": "src/shop/orders.py",
            "purpose": "Order rules </script><script>alert(1)</script>",
            "declared": True,
            "built_with": ["SQLite"],
            "keeps": [],
            "exports": 1,
            "functions": 1,
            "unwritten": 1,
            "used_by": [],
            "part_of": [],
            "run": False,
            "started_by": [],
            "tested_by": [],
            "test": None,
            "test_exists": None,
            "uses": [],
            "drift": None,
            "imports": [],
            "symbols": [
                {
                    "name": "place",
                    "kind": "function",
                    "signature": "() -> None",
                    "doc": "Place.",
                    "stub": True,
                }
            ],
        }
    ],
    "outside": [],
    "entry_uses": ["orders"],
    "uses": [],
    "data": [],
    "shapes": [
        {"file": ".seamful/shapes/interfaces.txt", "state": "current", "text": "x\n", "changes": []}
    ],
    "undeclared_imports": [],
    "decisions": "- Files: one user. </script>",
    "findings": [],
    "misfits": [],
    "next": {"step": "Fill the stubs.", "tier": "building"},
    "agreements": [{"label": "first", "commit": "abc1234", "files": 2}],
    "ref": None,
    "error": None,
}


class _Collect(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str | None]] = []
        self.scripts: dict[str, str] = {}
        self._script: str | None = None

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self.attrs += attrs
        if tag == "script":
            self._script = dict(attrs).get("id") or f"inline{len(self.scripts)}"
            self.scripts[self._script] = ""

    def handle_endtag(self, tag):
        if tag == "script":
            self._script = None

    def handle_data(self, data):
        if self._script is not None:
            self.scripts[self._script] += data


def _parse(page: str) -> _Collect:
    parser = _Collect()
    parser.feed(page)
    parser.close()
    return parser


def test_one_html_document():
    page = viewpage.render(OVERVIEW)
    assert page.startswith("<!DOCTYPE html>")
    assert _parse(page).tags.count("html") == 1


def test_embedded_json_round_trips():
    parsed = _parse(viewpage.render(OVERVIEW))
    assert json.loads(parsed.scripts["overview"]) == OVERVIEW


def test_a_closing_script_tag_in_the_data_cannot_end_the_element():
    page = viewpage.render(OVERVIEW)
    parsed = _parse(page)
    assert list(parsed.scripts) == ["overview", "inline1"]
    assert "</script><script>alert" not in page


def test_nothing_is_loaded_from_the_network():
    page = viewpage.render(OVERVIEW)
    parsed = _parse(page)
    for name, value in parsed.attrs:
        if name in ("src", "href") and value:
            assert not re.match(r"\s*(https?:)?//", value), value
    assert not re.search(r"url\(\s*['\"]?\s*(https?:)?//", page)
    assert "<link" not in page and "@import" not in page


def test_the_project_name_is_escaped():
    page = viewpage.render(OVERVIEW)
    assert "<title>shop &lt;b&gt;" in page and "<h1>shop &lt;b&gt;</h1>" in page


def test_render_is_deterministic():
    assert viewpage.render(OVERVIEW) == viewpage.render(json.loads(json.dumps(OVERVIEW)))
