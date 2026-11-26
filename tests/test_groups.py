"""A part with an `each` rule: everything directly under it is a part that may use what the
rule names, with no entry of its own; an entry about `<part>/*` accepts what was recorded."""

import json

import pytest
from conftest import BONES, append, write

from seamful import bones, weight
from seamful.bones import Bones, Each, PartSpec

RULE = """
[parts.models]
purpose = "What a task is"

[parts.plugins]
purpose = "Loads the plugins"
each = { uses = ["models"], loaded_by = "plugins" }
"""
LOADER = '''"""The loader."""
import importlib


def load(name: str):
    """Load a plugin."""
    return importlib.import_module(f"todo.plugins.{name}")
'''
MAIL = '"""Sends mail."""\nfrom todo.models import Task\n\nX = Task\n'
WILD = '\n[[misfit]]\nkind = "import-not-allowed"\nabout = "plugins/* -> store"\nwhy = "for now"\n'
BREAKS = "from todo.store import add_task\n\nY = add_task\n"


@pytest.fixture
def grouped(run, todo_project):
    """`plugins` has a rule, and two members: a folder and a file."""
    root = todo_project.root
    write(root, "src/todo/models.py", '"""Models."""\n\n\nclass Task:\n    """A task."""\n')
    write(root, "src/todo/plugins/__init__.py", LOADER)
    write(root, "src/todo/plugins/mail/__init__.py", MAIL)
    write(root, "src/todo/plugins/sms.py", '"""Sends texts."""\n')
    write(root, "src/todo/__main__.py", "from todo import plugins, store\n\nX = (plugins, store)\n")
    append(root, BONES, RULE)
    return todo_project


def _check(run) -> dict:
    return json.loads(run("check", "--json")[1])


def _failures(run) -> list[str]:
    """What breaks the bones, apart from a shape that is not agreed yet."""
    codes = ("import-not-allowed", "second-writer", "bones-invalid", "undeclared-module")
    return [f["message"] for f in _check(run)["findings"] if f["code"] in codes]


def _dry(run) -> tuple[list[str], bool]:
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    return [c["text"] for c in data["changes"] if c["kind"] != "shape-line"], data["needs_yes"]


def test_each_is_a_table_with_uses_loaded_by_or_both():
    declared = bones.parse('[parts.a]\npurpose = "A"\neach = { loaded_by = "a" }\n')
    assert declared.parts["a"].each == Each((), "a")
    for wrong in ("{}", "{ use = [] }", '"models"'):
        with pytest.raises(Exception, match="parts.a.each must be a table with uses, loaded_by"):
            bones.parse(f'[parts.a]\npurpose = "A"\neach = {wrong}\n')


def test_what_a_rule_and_members_may_name():
    parts = {
        "a": PartSpec("a", "A", members=("c", "nope"), each=Each(("gone",), "nobody")),
        "b": PartSpec("b", "B", members=("c",), each=Each(("a",))),
        "c": PartSpec("c", "C"),
        "out": PartSpec("out", "O", outside=True, each=Each(("a",))),
    }
    said = [f.message for f in bones.findings(Bones(parts)) if f.code == "bones-invalid"]
    assert said == [
        "part a: members names nope, which is not a declared part",
        "part a: each names gone, which is not a declared part",
        "part a: each names nobody, which is not a declared part",
        "part c is a member of more than one part that has an each rule",
        "part out is outside the app; it cannot have an each rule",
    ]
    # without a rule, members only groups: nothing is given, and nothing is checked
    grouped = Bones({"a": PartSpec("a", "A", members=("c",)), "c": PartSpec("c", "C")})
    assert grouped.group_of("c") is None and grouped.needs("c") == []
    assert grouped.holders("c") == ["a"]


def test_a_member_needs_no_entry_and_its_purpose_is_its_docstring(run, grouped):
    root = grouped.root
    assert _failures(run) == [] and run("agree", "a rule")[0] == 0
    out = run("map")[1]
    rows = [line.split("   ")[0] for line in out.splitlines()]
    at = rows.index("  plugins/*")
    assert out.splitlines()[at : at + 2] == [
        "  plugins/*   2 parts   4 lines   27% of the app   2 of 2 keep the rule",
        "    each may use: models; loaded by: plugins",
    ]
    assert [line.split() for line in out.splitlines()[at + 2 : at + 4]] == [
        ["mail", "sends", "mail", "3", "20%"],
        ["sms", "sends", "texts", "1"],
    ]
    card = run("map", "plugins/mail")[1]
    assert "Sends mail.\n" in card and "  NEEDS         models\n" in card
    # the group's own code is its `__init__.py`; it loads its members and uses none
    data = json.loads(run("map", "--json")[1])
    imports = {m["name"]: m["imports"] for m in data["modules"]}
    assert imports["plugins"] == [] and imports["plugins/mail"] == ["models"]
    # a member is reached wherever the part that loads it is
    unused = [f for f in data["findings"] if f["code"] in ("unused-part", "unused-export")]
    assert not [f for f in unused if f["subject"].startswith("plugins")]
    # a new member that keeps the rule: no bones lines, no yes
    write(root, "src/todo/plugins/chat.py", '"""Chats."""\nfrom todo.models import Task\n')
    assert _dry(run) == ([], False)
    assert "  [plugins/chat]\n" in run("agree", "--dry-run")[1]
    assert run("agree", "chat")[0] == 0
    # one with no docstring is a warning, not a stop
    write(root, "src/todo/plugins/bare.py", "X = 1\n")
    found = _check(run)["findings"]
    assert ("missing-description", "warn", "plugins/bare: no docstring says what it is for") in [
        (f["code"], f["severity"], f["message"]) for f in found
    ]
    assert not [f for f in found if f["code"] == "bones-invalid"]


def test_a_member_may_use_only_what_the_rule_or_its_entry_names(run, grouped):
    root = grouped.root
    append(root, "src/todo/plugins/mail/__init__.py", BREAKS)
    said = (
        "plugins/mail imports store, and the rule of plugins does not name store "
        "(src/todo/plugins/mail/__init__.py:5)"
    )
    assert _failures(run)[0] == said
    # a sibling and the parent are used only when the rule names them
    write(root, "src/todo/plugins/sms.py", '"""Texts."""\nfrom todo.plugins import load, mail\n')
    assert _failures(run)[1:3] == [
        "plugins/sms imports plugins, and the rule of plugins does not name plugins "
        "(src/todo/plugins/sms.py:2)",
        "plugins/sms imports plugins/mail, and the rule of plugins does not name plugins/mail "
        "(src/todo/plugins/sms.py:2)",
    ]
    write(root, "src/todo/plugins/sms.py", '"""Texts."""\n')
    # an entry adds to the rule
    append(root, BONES, '\n[parts."plugins/mail"]\nuses = ["store"]\n')
    assert said not in _failures(run)
    assert run("agree", "a rule")[0] == 0
    # the group's own code may use its members
    append(root, "src/todo/plugins/__init__.py", "from todo.plugins import sms\n\nS = sms\n")
    assert _failures(run) == []


def test_only_the_part_the_rule_names_loads_members_by_name(run, grouped):
    root = grouped.root
    assert run("agree", "a rule")[0] == 0
    loads = '\nimport importlib\n\nM = importlib.import_module("todo.plugins.mail")\n'
    append(root, "src/todo/models.py", loads)
    assert _failures(run)[0] == (
        "models loads plugins/mail by name, which only plugins may (src/todo/models.py:9)"
    )
    # also when it may use the group's own code
    text = (root / BONES).read_text()
    write(root, BONES, text.replace('"What a task is"', '"What a task is"\nuses = ["plugins"]'))
    write(root, "src/todo/models.py", '"""Models."""\n\n\nclass Task:\n    """A task."""\n')
    append(
        root, "src/todo/models.py", loads.replace('"todo.plugins.mail"', '"todo.plugins." + "x"')
    )
    assert _failures(run)[0] == (
        "models loads plugins by name, which only plugins may (src/todo/models.py:9)"
    )
    # a member's name in any other string is nothing
    write(root, BONES, text)
    write(root, "src/todo/models.py", '"""Models."""\n\n\nclass Task:\n    """A task."""\n')
    append(root, "src/todo/models.py", '\nNAMES = {"mail": "todo.plugins.mail:send"}\n')
    assert _failures(run) == []


def test_an_entry_about_the_members_accepts_what_was_recorded_and_no_more(run, grouped):
    root = grouped.root
    mail, sms = "src/todo/plugins/mail/__init__.py", "src/todo/plugins/sms.py"
    append(root, mail, BREAKS)
    append(root, BONES, WILD)
    assert _failures(run) == []
    (misfit,) = [m for m in _check(run)["misfits"] if m["about"] == "plugins/* -> store"]
    assert (misfit["part"], misfit["parts"], misfit["files"]) == (
        "plugins/*",
        ["plugins/mail"],
        [mail],
    )
    assert "  plugins/*   uses store against the cutter (1 line)" in run("map")[1]
    assert run("agree", "a rule and what does not fit it")[0] == 0
    recorded = f"misfit import-not-allowed plugins/* -> store: add_task by plugins/mail ({mail})"
    assert recorded in (root / ".seamful/shapes/pointers.txt").read_text().splitlines()
    # another member, and another name of the same member, are not covered
    append(root, sms, BREAKS)
    assert _failures(run)[0] == (
        f"plugins/sms imports store, and the rule of plugins does not name store ({sms}:2)"
    )
    write(root, sms, '"""Sends texts."""\n')
    append(root, mail, "from todo import store\n")
    assert _failures(run)[0].startswith("plugins/mail imports store, and the rule of plugins")
    # an entry of its own accepts it, and needs the yes like any new misfit
    append(root, BONES, WILD.replace("plugins/*", "plugins/mail"))
    assert _dry(run) == (["import-not-allowed (plugins/mail -> store): for now"], True)
    assert run("agree", "mail on its own")[0] == 0
    assert recorded not in (root / ".seamful/shapes/pointers.txt").read_text()
    stale = [f["message"] for f in _check(run)["findings"] if f["code"] == "misfit-stale"]
    assert stale == [
        "misfit import-not-allowed (plugins/* -> store) no longer happens; remove the entry"
    ]


def test_a_repaired_member_that_breaks_the_rule_again_is_not_covered(run, grouped):
    root = grouped.root
    mail = "src/todo/plugins/mail/__init__.py"
    append(root, mail, BREAKS)
    append(root, BONES, WILD)
    assert run("agree", "a rule and what does not fit it")[0] == 0
    write(root, mail, MAIL)
    assert _dry(run) == ([], False)
    assert run("agree", "mail repaired")[0] == 0
    append(root, mail, BREAKS)
    assert run("agree", "--dry-run")[0] == 1
    assert _failures(run)[0].startswith("plugins/mail imports store, and the rule of plugins")


def test_a_second_writer_entry_may_be_about_the_members(run, grouped):
    root = grouped.root
    text = (root / BONES).read_text()
    write(root, BONES, text.replace(RULE, 'keeps = { tasks = "a file" }\n' + RULE))
    writes = "\n\ndef save() -> None:  # seam: writes tasks\n    '''Save.'''\n"
    append(root, "src/todo/plugins/sms.py", writes)
    assert _failures(run)[0] == (
        "plugins/sms writes tasks, which store keeps (src/todo/plugins/sms.py:4)"
    )
    entry = '\n[[misfit]]\nkind = "second-writer"\nabout = "tasks: plugins/*"\nwhy = "soon"\n'
    append(root, BONES, entry)
    assert _failures(run) == []
    (misfit,) = [m for m in _check(run)["misfits"] if m["kind"] == "second-writer"]
    assert (misfit["text"], misfit["parts"]) == ("also written by plugins/*", ["plugins/sms"])
    assert run("agree", "the plugins write tasks")[0] == 0
    assert _failures(run) == []
    append(root, "src/todo/plugins/mail/__init__.py", writes)
    assert _failures(run)[0].startswith("plugins/mail writes tasks, which store keeps")


ENTRIES = """
[parts.models]
purpose = "What a task is"

[parts.plugins]
purpose = "Loads the plugins"

[parts."plugins/mail"]
purpose = "Sends mail."
uses = ["models"]

[parts."plugins/sms"]
purpose = "Sends texts."
uses = ["models"]
"""


def test_the_yes_is_judged_by_what_each_part_may_use_before_and_after(run, grouped):
    root = grouped.root
    text = (root / BONES).read_text()
    write(root, BONES, text.replace(RULE, ENTRIES))
    assert run("agree", "an entry for each plugin")[0] == 0
    # a rule that gives each member exactly what its entry gave it needs no yes
    write(root, BONES, text)
    rule = "New rule for plugins: each member may use models; plugins loads them by name."
    assert _dry(run) == ([rule], False)
    # one that gives any member more needs it, and the line says which
    write(root, BONES, text.replace('uses = ["models"], ', 'uses = ["models", "store"], '))
    changes, needs_yes = _dry(run)
    assert changes == [
        rule.replace("models;", "models, store;"),
        "plugins/mail -> store",
        "plugins/sms -> store",
    ]
    assert needs_yes is True
    out = run("agree", "--dry-run")[1]
    assert "May now use\n  plugins/mail -> store\n  plugins/sms -> store\n" in out
    assert out.splitlines()[-1] == "Needs the person's yes: this changes who may use whom."
    write(root, BONES, text)
    assert run("agree", "a rule")[0] == 0
    # a stricter rule is both: what goes needs no yes, what comes does
    write(root, BONES, text.replace('uses = ["models"], ', 'uses = ["store"], '))
    changes, needs_yes = _dry(run)
    assert changes == [
        "The rule of plugins is now: each member may use store; plugins loads them by name.",
        "plugins/mail -> store",
        "plugins/sms -> store",
        "plugins/mail -> models",
        "plugins/sms -> models",
    ]
    # another part named as the loader may now load them
    write(root, BONES, text.replace('loaded_by = "plugins"', 'loaded_by = "models"'))
    assert _dry(run)[0][1:] == ["models -> plugins/* by name"]
    # a rule that is withdrawn always needs the yes
    write(root, BONES, text.replace('each = { uses = ["models"], loaded_by = "plugins" }\n', ""))
    write(root, "src/todo/plugins/mail/__init__.py", '"""Sends mail."""\n')
    changes, needs_yes = _dry(run)
    assert changes == ["The rule of plugins is withdrawn."] and needs_yes is True


def test_a_part_with_members_and_no_code_is_a_label(run, grouped):
    root = grouped.root
    label = '\n[parts.kept]\npurpose = "What is stored"\nmembers = ["store", "models"]\n'
    append(root, BONES, label)
    assert _failures(run) == [] and run("agree", "a label")[0] == 0
    assert not (root / "src/todo/kept.py").exists()
    data = json.loads(run("map", "--json")[1])
    assert not [f for f in data["findings"] if f["subject"] == "kept"]
    assert [m["drift"] for m in data["modules"] if m["name"] == "kept"] == [None]
    # it is a heading over its members, with no row, and is not counted among the parts
    assert [m["label"] for m in data["modules"] if m["name"] == "kept"] == [True]
    kept = {"name": "kept", "uses": None, "loaded_by": None, "past": {}}
    assert data["groups"][-1] == kept | {"members": ["store", "models"]}
    assert data["weight"]["parts"] == data["fits"]["of"] == len(data["modules"]) - 2
    lines = run("map")[1].splitlines()
    at = next(i for i, line in enumerate(lines) if line.startswith("  kept/*   2 parts   "))
    assert "keep the rule" not in lines[at]
    assert [line.split()[0] for line in lines[at + 1 : at + 3]] == ["store", "models"]
    assert not [line for line in lines if line.startswith("  kept ")]
    assert run("map", "kept")[1] == (
        "kept\nWhat is stored\n\n"
        "  A LABEL       it has no code of its own, and shows its members together\n"
        "  MEMBERS       store, models\n"
    )
    assert "  MEMBER OF     kept\n" in run("map", "store")[1]
    assert (
        "  MEMBER OF     plugins: each may use: models; loaded by: plugins\n"
        in run("map", "plugins/sms")[1]
    )
    # with a rule it has members to give it to, so it needs a folder like any part
    write(root, BONES, (root / BONES).read_text().replace(label, label + "each = { uses = [] }\n"))
    said = [f["message"] for f in _check(run)["findings"] if f["code"] == "module-missing"]
    assert said == ["kept is declared and has no code"]


def test_an_entry_about_the_members_may_be_about_private_names(run, grouped):
    root = grouped.root
    mail, sms = "src/todo/plugins/mail/__init__.py", "src/todo/plugins/sms.py"
    append(root, "src/todo/models.py", "\n_HIDDEN = 1\n_OTHER = 2\n")
    reach = "from todo.models import _HIDDEN\n\nH = _HIDDEN\n"
    append(root, mail, reach)
    append(root, sms, reach)
    append(
        root, BONES, WILD.replace("import-not-allowed", "private-reach").replace("store", "models")
    )
    (misfit,) = _check(run)["misfits"]
    assert (misfit["part"], misfit["text"], misfit["parts"]) == (
        "plugins/*",
        "reaches into models' private names (2 lines)",
        ["plugins/mail", "plugins/sms"],
    )
    assert run("agree", "the plugins read what models hides")[0] == 0
    recorded = (root / ".seamful/shapes/pointers.txt").read_text().splitlines()[2:]
    assert recorded == [
        f"misfit private-reach plugins/* -> models: _HIDDEN by plugins/mail ({mail})",
        f"misfit private-reach plugins/* -> models: _HIDDEN by plugins/sms ({sms})",
    ]
    # another name is not covered: a warning of its own, as before there was an entry
    append(root, mail, "from todo.models import _OTHER\n\nO = _OTHER\n")
    found = [f for f in _check(run)["findings"] if f["code"] == "private-reach"]
    assert [(f["subject"], f["severity"]) for f in found] == [("plugins/mail -> models", "warn")]
    assert "_OTHER (first at" in found[0]["message"] and _dry(run) == ([], False)
    # one member repaired: the entry covers what is left, and agreeing records that
    write(root, sms, '"""Sends texts."""\n')
    assert [m["parts"] for m in _check(run)["misfits"]] == [["plugins/mail"]]
    assert run("agree", "sms repaired")[0] == 0
    assert recorded[1] not in (root / ".seamful/shapes/pointers.txt").read_text()


def test_a_rule_counts_once_among_the_connections_however_many_members_it_has():
    parts = {
        "a": PartSpec("a", "A", uses=("c",), each=Each(("c", "d"))),
        "a/x": PartSpec("a/x", "X"),
        "a/y": PartSpec("a/y", "Y", uses=("e",)),
    }
    assert weight.connections(Bones(parts)) == 4


def test_a_dry_run_says_where_a_new_member_and_a_new_part_fit(run, grouped):
    root = grouped.root
    assert run("agree", "a rule")[0] == 0
    # a new member needs no yes, and is shown under the heading of its group
    write(root, "src/todo/plugins/push.py", '"""Sends a push."""\n')
    out = run("agree", "--dry-run")[1].splitlines()
    assert out[:2] == [
        "Where it fits",
        "  plugins/*   3 parts   5 lines   31% of the app   3 of 3 keep the rule",
    ]
    assert out[2] == "    each may use: models; loaded by: plugins"
    assert out[3].split() == ["+", "push", "sends", "a", "push", "1"]
    assert out[4:6] == ["      uses: what the rule gives", "      used by: nothing"]
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["needs_yes"] is False and data["where"] == [
        {
            "part": "plugins/push",
            "new": True,
            "uses": ["models"],
            "new_uses": [],
            "used_by": [],
            "new_used_by": [],
        }
    ]
    # a new part, and a part that may now use it: what is new is marked
    append(root, BONES, '\n[parts.report]\npurpose = "Counts the tasks"\nuses = ["store"]\n')
    write(root, BONES, (root / BONES).read_text().replace(LOADS, LOADS + 'uses = ["report"]\n'))
    out = [" ".join(line.split()) for line in run("agree", "--dry-run")[1].splitlines()]
    assert out[:7] == [
        "Where it fits",
        "plugins loads the plugins 5 31%",
        "uses: + report",
        "used by: nothing",
        "+ report counts the tasks (no code yet)",
        "uses: + store",
        "used by: + plugins",
    ]
    # a part that only loses an allowed use is not shown, and nothing is before the first agree
    assert run("agree", "more")[0] == 0
    write(root, BONES, (root / BONES).read_text().replace(LOADS + 'uses = ["report"]\n', LOADS))
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["where"] == [] and "Where it fits" not in run("agree", "--dry-run")[1]


LOADS = 'purpose = "Loads the plugins"\n'
