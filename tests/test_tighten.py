"""What `map` says beyond the checks: what can be tightened with no yes, what could be a
rule, what is seen and cannot be held, and what a seam would have to offer."""

import json

import pytest
from conftest import BONES, append, write

LOADER = '"""Loads."""\nimport importlib\n\nP = importlib.import_module("todo.plugins." + "a")\n'
PARTS = """
[parts.models]
purpose = "What a task is"

[parts.text]
purpose = "Words"

[parts.clock]
purpose = "The time"
uses = ["text", "mail"]

[parts.mail]
outside = true
purpose = "Sends mail"

[parts.plugins]
purpose = "Loads the plugins"
uses = ["clock"]
"""
RULE = 'each = { uses = ["models", "text"], loaded_by = "plugins" }\n'


def _plugin(name: str, *more: str) -> str:
    """A plugin that takes a name from models and from text, and from each part in `more`."""
    takes = "".join(f"from todo.{part} import {part.upper()}\n" for part in more)
    return f'"""Plugin {name}."""\nfrom todo.models import Task\nfrom todo.text import fmt\n{takes}'


def _entry(name: str, *more: str) -> str:
    uses = ", ".join(f'"{part}"' for part in ("models", "text", *more))
    return f'\n[parts."plugins/{name}"]\npurpose = "Plugin {name}."\nuses = [{uses}]\n'


@pytest.fixture
def five(run, todo_project):
    """Five parts under `plugins`, each with an entry: four use models and text, `e` also
    clock and store."""
    root = todo_project.root
    write(root, "src/todo/models.py", '"""Models."""\nMODELS = 1\n\n\nclass Task:\n    """T."""\n')
    write(root, "src/todo/text.py", '"""Text."""\nTEXT = 1\n\n\ndef fmt():\n    """F."""\n')
    write(root, "src/todo/clock.py", '"""Clock."""\nCLOCK = 1\n')
    append(root, "src/todo/store.py", "STORE = 1\n")
    write(root, "src/todo/plugins/__init__.py", LOADER)
    for name in "abcd":
        write(
            root, f"src/todo/plugins/{name}.py", _plugin(name) + "\n\ndef setup():\n    '''S.'''\n"
        )
    write(root, "src/todo/plugins/e.py", _plugin("e", "clock", "store"))
    write(root, "src/todo/__main__.py", "from todo import plugins\n\nX = plugins\n")
    entries = "".join(_entry(name) for name in "abcd") + _entry("e", "clock", "store")
    append(root, BONES, PARTS + entries)
    assert run("agree", "five plugins")[0] == 0
    return todo_project


def _map(run) -> tuple[dict, str]:
    return json.loads(run("map", "--json")[1]), run("map")[1]


def test_an_allowed_use_no_import_needs_can_be_taken_out(run, five):
    root = five.root
    data, out = _map(run)
    # clock imports nothing: text can go; mail is outside the app and cannot be checked
    said = ["clock may use text and does not: take it out of its uses"]
    assert [item["text"] for item in data["tighten"]] == [
        said,
        ["plugins may use clock and does not: take it out of its uses"],
    ]
    assert f"\nCan be tightened, no yes needed\n  {said[0]}\n" in out
    assert out.index("Can be tightened") < out.index("Worth a look")
    # a test that imports it is not the part's code
    write(root, "tests/test_clock.py", "from todo import clock, text\n")
    assert _map(run)[0]["tighten"][0]["text"] == said
    # the entry point imports both: it may hand one to the other
    append(root, "src/todo/__main__.py", "from todo import clock, text\n")
    assert _map(run)[0]["tighten"] == []
    # taking it out needs no yes; the dry run says it only of the parts the change touches
    write(root, "src/todo/__main__.py", "from todo import plugins\n\nX = plugins\n")
    assert "Can be tightened" not in run("agree", "--dry-run")[1]
    append(root, "src/todo/clock.py", "NOW = 2\n")
    dry = json.loads(run("agree", "--dry-run", "--json")[1])
    assert [item["text"] for item in dry["tighten"]] == [said]
    assert f"Can be tightened, no yes needed\n  {said[0]}\n" in run("agree", "--dry-run")[1]
    bones_text = (root / BONES).read_text()
    write(root, BONES, bones_text.replace('uses = ["text", "mail"]', 'uses = ["mail"]'))
    out = run("agree", "--dry-run")[1]
    assert "May no longer use\n  clock -> text\n" in out and "Can be tightened" not in out
    assert out.splitlines()[-1].startswith("No yes needed: this tightens the shape")


def test_a_part_still_being_written_is_not_told_to_drop_its_uses(run, five):
    # a stub does not import what it will need yet: its uses are the plan, not slack
    write(
        five.root,
        "src/todo/clock.py",
        '"""Clock."""\nCLOCK = 1\n\n\ndef now() -> str:\n    """Now."""\n'
        "    raise NotImplementedError\n",
    )
    assert [item["text"] for item in _map(run)[0]["tighten"]] == [
        ["plugins may use clock and does not: take it out of its uses"]
    ]


def test_a_set_of_parts_that_nearly_all_use_the_same_could_be_a_rule(run, five):
    root = five.root
    data, out = _map(run)
    (rule,) = data["rules"]
    assert rule["text"] == [
        "plugins/*   may use only: models, text   4 of 5 keep it",
        "            not: plugins/e (also uses clock, store)",
        "            would remove: 8 allowed uses",
        "            use no sibling: 5 of 5",
        "            loaded by name only by: plugins",
    ]
    assert (rule["set"], rule["uses"], rule["removes"]) == ("plugins/*", ["models", "text"], 8)
    assert (rule["not"], rule["loaded_by"]) == ({"plugins/e": ["clock", "store"]}, "plugins")
    assert "\nCould be a rule\n  plugins/*   may use only: models, text   4 of 5 keep it\n" in out
    # what four in five of them offer, and who uses them, is seen and cannot be held
    (seen,) = data["seen"]
    assert seen["text"] == [
        "plugins/*   4 of 5 offer: setup   (not: plugins/e)",
        "            are used only by: plugins",
    ]
    assert "\nSeen, not something the bones can hold\n  plugins/*   4 of 5 offer: setup" in out
    # they take names from four parts: what one part between them and the rest would offer
    (seam,) = data["missing_seams"]
    assert seam["text"] == [
        "plugins/*   the 5 members take 4 names from 4 parts",
        "            models   taken by 5: Task",
        "            text     taken by 5: fmt",
        "            clock    taken by 1: CLOCK",
        "            store    taken by 1: STORE",
    ]
    assert seam["targets"][0] == {"part": "models", "names": ["Task"], "members": 5}
    assert "\nMissing seam\n  plugins/*   the 5 members take 4 names from 4 parts\n" in out
    # with the rule in the bones it is no proposal; an entry it makes needless can go, and
    # a use the rule names that no member needs is said of the rule
    text = (root / BONES).read_text()
    rule = RULE.replace('"text"', '"text", "store"')
    ruled = text.replace('uses = ["clock"]\n', 'uses = ["clock"]\n' + rule)
    write(root, BONES, ruled.replace(_entry("e", "clock", "store"), _entry("e", "clock")))
    write(root, "src/todo/plugins/e.py", _plugin("e", "clock"))
    for name in "abcd":
        write(
            root,
            f"src/todo/plugins/{name}.py",
            f'"""Plugin {name}."""\nfrom todo.models import Task\n',
        )
    data, out = _map(run)
    assert data["rules"] == [] and "Could be a rule" not in out
    assert [item["text"][0] for item in data["tighten"]][2:] == [
        "the rule of plugins lets members use store and none does",
        *(
            f"plugins/{n} keeps the rule of plugins: its entry adds nothing, remove it"
            for n in "abcd"
        ),
        "plugins/e may use models by the rule of plugins: take it out of its uses",
        "plugins/e may use text by the rule of plugins: take it out of its uses",
    ]
    assert data["missing_seams"] == []
    # fewer than four parts are no set, and neither are the parts of the package itself
    for name in "ab":
        (root / f"src/todo/plugins/{name}.py").unlink()
        text = text.replace(_entry(name), "")
    write(root, BONES, text)
    data = _map(run)[0]
    assert (data["rules"], data["seen"], data["missing_seams"]) == ([], [], [])


def test_a_rule_that_would_shorten_no_entry_is_not_proposed(run, five):
    root = five.root
    text = (root / BONES).read_text()
    for name in "abcd":
        text = text.replace(_entry(name), f'\n[parts."plugins/{name}"]\npurpose = "P."\n')
        write(root, f"src/todo/plugins/{name}.py", f'"""Plugin {name}."""\n')
    write(root, BONES, text)
    assert _map(run)[0]["rules"] == []


E_STORE = '\n[parts."plugins/e"]\nuses = ["store"]\n'
WILD = '\n[[misfit]]\nkind = "import-not-allowed"\nabout = "plugins/* -> clock"\nwhy = "for now"\n'


def test_a_misfit_that_happens_for_fewer_than_recorded_or_not_at_all(run, five):
    root = five.root
    text = (root / BONES).read_text().replace('uses = ["clock"]\n', 'uses = ["clock"]\n' + RULE)
    for name in "abcd":
        text = text.replace(_entry(name), "")
    write(root, BONES, text.replace(_entry("e", "clock", "store"), E_STORE) + WILD)
    write(root, "src/todo/plugins/a.py", _plugin("a", "clock"))
    assert run("agree", "a rule, and two plugins that read the clock")[0] == 0
    assert [item for item in _map(run)[0]["tighten"] if "plugins/" in item["text"][0]] == []
    write(root, "src/todo/plugins/a.py", _plugin("a"))
    said = "plugins/* -> clock no longer happens for plugins/a: 1 of 2 members still does"
    data, out = _map(run)
    assert data["tighten"][-1] == {"text": [said], "parts": ["plugins/a", "plugins/e"]}
    dry = run("agree", "--dry-run")[1]
    assert f"Can be tightened, no yes needed\n  {said}\n" in dry
    assert dry.splitlines()[-1].startswith("No yes needed")
    # when it no longer happens at all the entry is stale: `map` says it here, not under
    # what is worth a look, and `check` lists it still
    write(root, "src/todo/plugins/e.py", _plugin("e", "store"))
    stale = "misfit import-not-allowed (plugins/* -> clock) no longer happens; remove the entry"
    data, out = _map(run)
    assert data["tighten"][0] == {"text": [stale], "parts": []}
    assert f"Can be tightened, no yes needed\n  {stale}\n" in out
    assert stale not in out[out.index("Worth a look") :]
    assert f"misfit-stale: .seamful/bones.toml: {stale}" in run("check")[1]
