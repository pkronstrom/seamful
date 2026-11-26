"""The pane reads `seamful map --json`: what it reads is there, under the names it uses."""

import json
import re
from pathlib import Path

from seamful import check

PANE = Path(__file__).parent.parent / "pane" / "hooks" / "register.tsx"
PLUGIN = Path(__file__).parent.parent / ".claude-plugin" / "plugin.json"


def test_the_pane_reads_fields_the_map_prints(run, todo_project):
    source = PANE.read_text()
    data = json.loads(run("map", "--json")[1])
    assert {"project", "recipes", "modules", "outside", "findings", "next"} <= set(data)
    assert set(data["next"]) == {"step", "tier"}
    assert {"code", "severity"} <= set(data["findings"][0])
    store = next(m for m in data["modules"] if m["name"] == "store")
    assert store["declared"] is True
    assert (store["functions"], store["unwritten"]) == (1, 1)
    for field in re.findall(r"\bm\.(\w+)", source):
        assert field in store, field


def test_the_pane_calls_drift_what_the_tool_calls_drift():
    listed = re.search(r"const DRIFT = new Set\(\[(.*?)\]\)", PANE.read_text(), re.S).group(1)
    assert set(re.findall(r"'([\w-]+)'", listed)) == check.DRIFT


def test_the_plugin_description_names_the_bones_file():
    described = json.loads(PLUGIN.read_text())["description"]
    assert ".seamful/bones.toml" in described and "architecture.toml" not in described
