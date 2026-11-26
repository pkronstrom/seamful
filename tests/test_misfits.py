"""One mechanism for what does not fit the cutter: a `[[misfit]]` entry in the bones. A
misfit does not fail; `map` shows them in one block; the list grows only with the person's
yes."""

import json

import pytest
from conftest import BONES, append, write
from test_pointers import WHY as COUNTS
from test_pointers import pointed  # noqa: F401

from seamful import bones, gitops, misfits, pointers, shapediff
from seamful.appmap import AppMap, Finding
from seamful.commands import map as map_command

CYCLE_BONES = """
[parts.a]
purpose = "One half"
uses = ["b"]

[parts.b]
purpose = "The other half"
uses = ["a"]
"""
WHY = "b loads a lazily; splitting b is planned"
CYCLE = f'\n[[misfit]]\nkind = "cycle"\nabout = "a, b"\nwhy = "{WHY}"\n'
A = 'from todo import b\n\n\ndef one() -> int:\n    """One."""\n    return b.two() - 1\n'
A += '\n\ndef spare() -> int:\n    """Spare."""\n    return 0\n'
B = 'from todo import a\n\n\ndef two() -> int:\n    """Two."""\n    return a.one() + 1\n'


@pytest.fixture
def cycle(run, todo_project):
    root = todo_project.root
    append(root, BONES, CYCLE_BONES)
    write(root, "src/todo/a.py", A)
    write(root, "src/todo/b.py", B)
    return todo_project


def _problems(text: str) -> list[str]:
    return [f.message for f in bones.findings(bones.parse(text)) if f.code == "bones-invalid"]


def _entry(kind: str, about: str = "x", why: str = "because") -> str:
    return f'[[misfit]]\nkind = "{kind}"\nabout = "{about}"\nwhy = "{why}"\n'


def test_every_finding_says_what_it_is_about(run, cycle):
    found = json.loads(run("check", "--json")[1])["findings"]
    assert all(f["subject"] for f in found)
    about = {f["code"]: f["subject"] for f in found}
    assert about["cycle"] == "a, b"
    assert about["stub-unfilled"] == "store: add_task"
    assert about["unused-export"] == "a: spare"
    assert about["bones-changed"] == BONES


def test_a_cycle_the_bones_call_a_misfit_does_not_fail_and_is_listed_apart(run, cycle):
    code, out, _ = run("agree", "--dry-run")
    assert code == 1 and "  cycle: import cycle: a, b" in out
    append(cycle.root, BONES, CYCLE)
    code, out, _ = run("agree", "--dry-run", "--json")
    data = json.loads(out)
    assert code == 0 and not [f for f in data["findings"] if f["code"] == "cycle"]
    listed = [
        {
            "kind": "cycle",
            "about": "a, b",
            "part": "a",
            "text": "in a cycle with b",
            "parts": ["a", "b"],
            "why": WHY,
            "files": [],
            "by": {},
            "enters": [],
        }
    ]
    assert data["misfits"] == listed and "accepted" not in data
    assert run("agree", "with the cycle")[0] == 0
    code, out, _ = run("check")
    assert code == 0 and "cycle: import" not in out
    assert out.splitlines()[-3:-1] == ["does not fit yet (1)", f"  a: in a cycle with b — {WHY}"]
    assert json.loads(run("check", "--json")[1])["misfits"] == listed
    text = run("map")[1]
    assert "Does not fit yet: 1. 1 of 3 parts fit the cutter.\n  a   in a cycle with b\n" in text
    assert WHY not in text and "accepted" not in text
    shown = json.loads(run("map", "--json")[1])
    assert shown["misfits"] == listed and shown["fits"] == {"parts": 1, "of": 3}
    assert "accepted" not in shown


def test_a_cycle_entry_accepts_any_cycle_among_the_parts_it_names(run, cycle):
    append(cycle.root, BONES, CYCLE.replace("a, b", "a, b, store"))
    data = json.loads(run("check", "--json")[1])
    found = {f["code"]: f for f in data["findings"]}
    assert "cycle" not in found and "misfit-stale" not in found
    smaller = found["misfit-smaller"]
    assert (smaller["severity"], smaller["subject"]) == ("warn", "cycle: a, b, store")
    said = "misfit cycle (a, b, store) is now smaller; take store out of its about"
    assert smaller["message"] == said
    assert [(m["about"], m["text"], m["parts"]) for m in data["misfits"]] == [
        ("a, b, store", "in a cycle with b", ["a", "b"])
    ]
    assert f"  misfit-smaller: {BONES}: {said}\n" in run("check")[1]
    out = run("agree", "--dry-run")[1]
    assert f"\nmisfit-smaller: {BONES}: {said}\n" in out and "import cycle" not in out
    # the smaller cycle is agreed as it is; taking store out of `about` then needs no yes
    assert run("agree", "with the cycle")[0] == 0
    write(cycle.root, BONES, (cycle.root / BONES).read_text().replace("a, b, store", "b, a"))
    code, out, _ = run("agree", "--dry-run", "--json")
    data = json.loads(out)
    assert (
        code == 0
        and data["needs_yes"] is False
        and data["changes"]
        == [{"kind": "misfit-smaller", "text": "Smaller misfit: cycle (b, a), no longer store."}]
    )
    assert "misfit-smaller" not in [f["code"] for f in data["findings"]]


def test_an_entry_that_names_less_than_the_cycle_covers_nothing(run, cycle):
    append(cycle.root, BONES, CYCLE.replace("a, b", "a"))
    code, out, _ = run("check", "--json")
    found = {f["code"]: f for f in json.loads(out)["findings"]}
    assert code == 1 and found["cycle"]["subject"] == "a, b"
    stale = found["misfit-stale"]
    assert (stale["severity"], stale["subject"]) == ("warn", "cycle: a")
    assert stale["message"] == "misfit cycle (a) no longer happens; remove the entry"
    assert json.loads(out)["misfits"] == []


def _moved(before: str, after: str) -> list[tuple[str, str]]:
    changes = shapediff._misfits(bones.parse(before), bones.parse(after))
    return [(change.kind, change.text) for change in changes]


def test_an_about_may_lose_names_freely_and_gains_one_only_with_a_yes():
    agreed = _entry("cycle", "a, b, c") + _entry("twin", "a, b, c") + _entry("fused", "a, b")
    less = _entry("cycle", "c, a") + _entry("twin", "a, b") + _entry("fused", "b")
    assert _moved(agreed, less) == [
        ("misfit-smaller", "Smaller misfit: cycle (c, a), no longer b."),
        ("misfit-smaller", "Smaller misfit: twin (a, b), no longer c."),
        ("misfit-smaller", "Smaller misfit: fused (b), no longer a."),
    ]
    assert "misfit-smaller" in shapediff.NO_YES
    # the same names in another order are no change
    assert _moved(_entry("cycle", "a, b"), _entry("cycle", "b, a")) == []
    assert _moved(_entry("cycle", "a, b"), _entry("cycle", "a, c")) == [
        ("misfit-added", "cycle (a, c): because"),
        ("misfit-removed", "No longer a misfit: cycle (a, b)."),
    ]
    assert _moved(less, agreed)[0] == ("misfit-added", "cycle (a, b, c): because")
    # of any other finding, `about` is one thing
    assert [
        kind for kind, _ in _moved(_entry("use-no-test", "a: x, y"), _entry("use-no-test", "a: x"))
    ] == ["misfit-added", "misfit-removed"]
    # a warning never fails: accepting one needs no yes
    assert _moved("", _entry("unused-export", "a: x"))[0][0] == "warning-accepted"


def test_what_the_bones_can_hold():
    for code in (*bones.MISFIT_FINDINGS, "twin", "fused"):
        assert _problems(_entry(code)) == [], code
    assert bones.MISFIT_FINDINGS == (
        "cycle",
        "serves-no-use",
        "unused-dependency",
        "unused-part",
        "unused-export",
        "use-too-long",
        "stub-unfilled",
        "missing-description",
        "code-outside",
        "unreadable",
        "use-no-test",
        "write-not-kept",
        "test-reach",
        "entry-no-use",
    )
    # between two parts, `about` names the pair
    for code in ("import-not-allowed", "private-reach"):
        assert bones.PAIRS == ("import-not-allowed", "private-reach")
        assert _problems(_entry(code, "a -> b")) == []
        assert _problems(_entry(code, "shop/orders -> web")) == []
        for about in ("x", "a, b", "a ->", "-> b", "a -> b -> c"):
            assert _problems(_entry(code, about)) == [
                f"misfit {code} ({about}): its about is `<from> -> <to>`, one entry for each pair"
            ]
    for code in ("bones-changed", "misfit-stale", "test-failed", "seam: misfit"):
        assert _problems(_entry(code)) == [
            f"misfit {code} (x): {code} cannot be accepted in the bones"
        ]
    # a second writer is a part: one with code, or a service outside the app
    assert _problems(_entry("second-writer", "tasks: report")) == []
    assert _problems(_entry("second-writer", "tasks: shop/orders")) == []
    for about in ("x", "tasks:", ": sheet", "a: b: c"):
        assert _problems(_entry("second-writer", about)) == [
            f"misfit second-writer ({about}): its about is `<data>: <part>`"
        ]
    assert set(bones.IN_BONES) == {
        *bones.MISFIT_FINDINGS,
        "import-not-allowed",
        "private-reach",
        "twin",
        "fused",
        "second-writer",
    }


def test_an_entry_needs_a_reason_and_is_listed_once():
    entry = '[[misfit]]\nkind = "cycle"\nabout = "a, b"\n'
    assert _problems(entry) == ["misfit cycle (a, b) has no why"]
    assert _problems(entry + 'why = "  "\n') == ["misfit cycle (a, b) has no why"]
    twice = (entry + 'why = "x"\n') * 2
    assert _problems(twice) == ["misfit cycle (a, b) is listed twice"]
    assert _problems('[[misfit]]\nwhy = "x"\n') == ["misfit entry 1 needs a kind and an about"]
    with pytest.raises(Exception, match="unknown field `because`"):
        bones.parse(entry + 'because = "x"\n')
    with pytest.raises(Exception, match=r"unknown section \[accepted\]; expected .* or misfit"):
        bones.parse(entry.replace("[[misfit]]", "[[accepted]]") + 'why = "x"\n')


def test_an_entry_without_a_reason_takes_nothing_out():
    declared = bones.parse('[[misfit]]\nkind = "cycle"\nabout = "a, b"\n')
    found = [Finding("cycle", "fail", "import cycle: a, b", subject="a, b")]
    nothing = pointers.Settled([], [])
    assert misfits.settle(declared, found, nothing, AppMap(()), None) == (found, [])


def test_a_twin_and_a_fused_are_said_by_a_person(run, cycle):
    root = cycle.root
    append(root, BONES, CYCLE + _entry("twin", "a, b", "both count") + _entry("fused", "store"))
    append(root, BONES, _entry("twin", "src/todo/a.py, src/todo/b.py", "two files, one job"))
    shown = json.loads(run("check", "--json")[1])
    said = [(m["kind"], m["part"], m["text"], m["parts"]) for m in shown["misfits"]]
    assert said == [
        ("cycle", "a", "in a cycle with b", ["a", "b"]),
        ("twin", "a", "the same job as b", ["a", "b"]),
        ("fused", "store", "several jobs in one part", ["store"]),
        ("twin", "a", "the same job in src/todo/a.py and src/todo/b.py", ["a", "b"]),
    ]
    assert "misfit-stale" not in [f["code"] for f in shown["findings"]]
    assert "Does not fit yet: 4. 0 of 3 parts fit the cutter.\n" in run("map")[1]
    card = run("map", "store")[1]
    assert "  DOES NOT FIT  several jobs in one part — because\n" in card
    assert json.loads(run("map", "b", "--json")[1])["does_not_fit"][0]["kind"] == "cycle"
    # stale when something it names is gone
    text = (root / BONES).read_text().replace('about = "store"', 'about = "store, gone"')
    write(root, BONES, text.replace("src/todo/b.py", "src/todo/gone.py"))
    stale = [f for f in json.loads(run("check", "--json")[1])["findings"] if f["path"] == BONES]
    assert [f["message"] for f in stale if f["code"].startswith("misfit-")] == [
        "misfit fused (store, gone) names gone, which is no part and no file; take it out of "
        "its about",
        "misfit twin (src/todo/a.py, src/todo/gone.py) names src/todo/gone.py, which is no "
        "part and no file; remove the entry",
    ]


def test_a_file_of_a_part_that_does_not_parse_can_be_a_misfit(run, cycle):
    root = cycle.root
    append(root, BONES, CYCLE)
    write(root, "src/todo/bank/__init__.py", "")
    write(root, "src/todo/bank/templates/t.py", "from {package} import x\n")
    append(root, BONES, '\n[parts.bank]\npurpose = "Holds templates"\n')
    assert run("agree", "--dry-run")[0] == 1
    append(root, BONES, _entry("unreadable", "src/todo/bank/templates/t.py", "a template"))
    code, out, _ = run("agree", "--dry-run", "--json")
    kept = [m for m in json.loads(out)["misfits"] if m["kind"] == "unreadable"]
    assert code == 0 and kept[0]["part"] == "bank" and kept[0]["parts"] == ["bank"]


def test_what_does_not_fit_grows_only_with_a_yes_and_shrinks_freely(run, cycle):
    root = cycle.root
    append(root, BONES, CYCLE)
    out = run("agree", "--dry-run")[1]
    assert f"cycle (a, b): {WHY}" in out and "Needs the person's yes" in out
    assert run("agree", "with the cycle")[0] == 0
    # a warning the bones take as a misfit needs no yes: it never fails
    append(root, BONES, "\n" + _entry("unused-export", "a: spare", "kept for the next feature"))
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and "Warning accepted: unused-export (a: spare): kept for the next" in out
    assert "Needs the person's yes" not in out
    assert run("agree", "one warning less")[0] == 0
    after = json.loads(run("check", "--json")[1])
    assert "a: spare" not in [f["subject"] for f in after["findings"]]
    assert [m["text"] for m in after["misfits"]] == [
        "in a cycle with b",
        "spare is called by nothing (src/todo/a.py:9)",
    ]
    # taking the entry out again needs none
    text = (root / BONES).read_text()
    write(root, BONES, text[: text.index('\n[[misfit]]\nkind = "unused-export"')])
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["needs_yes"] is False and data["changes"] == [
        {"kind": "misfit-removed", "text": "No longer a misfit: unused-export (a: spare)."}
    ]


def test_map_says_how_what_does_not_fit_has_moved_since_the_first_agree(run, cycle):
    root = cycle.root
    append(root, BONES, CYCLE)
    assert run("agree", "with the cycle")[0] == 0
    first = json.loads(run("map", "--json")[1])
    assert first["trend"] is None and "first agree" not in run("map")[1]
    append(root, BONES, "\n" + _entry("unused-export", "a: spare", "kept"))
    append(root, BONES, "\n" + _entry("import-not-allowed", "a -> store", "soon"))
    write(root, "src/todo/a.py", A.replace("import b\n", "import b, store\n"))
    assert run("agree", "more")[0] == 0
    out = run("map")[1]
    # the first line leads with the misfits and how they moved; no part or connection did
    assert "Since the first agree" not in out
    shown = json.loads(run("map", "--json")[1])
    assert shown["trend"] == {"misfits": [1, 3], "parts": [3, 3], "connections": [2, 2]}
    assert (
        "Does not fit yet: 3 (1 at the first agree). 1 of 3 parts fit the cutter.\n"
        "  a   in a cycle with b\n"
        "  a   spare is called by nothing (src/todo/a.py:9)\n"
        "  a   uses store against the cutter (1 line)   src/todo/a.py\n"
    ) in out
    append(root, BONES, '\n[parts.c]\npurpose = "A third"\nuses = ["a"]\n')
    assert run("agree", "a third")[0] == 0
    assert "\nSince the first agree: parts 3 → 4, connections 2 → 3\n" in run("map")[1]
    # a dry run that touches a names two of its three misfits and says where the rest are
    write(root, "src/todo/a.py", (root / "src/todo/a.py").read_text() + "\n# a note\n")
    assert run("agree", "--dry-run")[1].splitlines()[0] == (
        "This change touches a, which has 3 things that do not fit yet: in a cycle with b; "
        "spare is called by nothing (src/todo/a.py:9); and 1 more (seamful map a)."
    )


def test_with_nothing_that_does_not_fit_one_line_says_so():
    data = {"described": True, "fits": {"parts": 1, "of": 1}, "misfits": [], "trend": None}
    data["findings"] = [{"severity": "warn"}]
    assert map_command._fit(data) == ["Everything fits the cutter: 1 part."]
    # while something fails, nothing is said to fit
    failing = data | {"findings": [{"severity": "fail"}, {"severity": "fail"}]}
    assert map_command._fit(failing) == ["2 things fail; nothing is accepted as not fitting."]
    failing["findings"].pop()
    assert map_command._fit(failing) == ["1 thing fails; nothing is accepted as not fitting."]
    trend = {"misfits": [1, 0], "parts": [3, 4], "connections": [2, 2]}
    data |= {"fits": {"parts": 4, "of": 4}, "trend": trend}
    assert map_command._fit(data) == [
        "Everything fits the cutter: 4 parts (1 misfit at the first agree).",
        "Since the first agree: parts 3 → 4",
    ]


def test_a_dry_run_says_what_does_not_fit_in_the_parts_it_touches(run, cycle):
    root = cycle.root
    append(root, BONES, CYCLE)
    assert "This change touches" not in run("agree", "--dry-run")[1]  # nothing agreed yet
    assert run("agree", "with the cycle")[0] == 0
    assert "This change touches" not in run("agree", "--dry-run")[1]
    write(root, "src/todo/b.py", B.replace("+ 1", "+ 2"))
    write(root, "src/todo/store.py", (root / "src/todo/store.py").read_text() + "\nX = 1\n")
    code, out, _ = run("agree", "--dry-run")
    line = "This change touches b, which has 1 thing that does not fit yet: in a cycle with a."
    assert code == 0 and out.splitlines() == [line, "Nothing would change in the shape."]
    data = json.loads(run("agree", "--dry-run", "--json")[1])
    assert data["touches"] == [{"part": "b", "misfits": ["in a cycle with a"]}]
    # an ordinary commit later, the tree is clean and this change touches nothing
    gitops.git(root, "commit", "-qam", "ordinary work")
    assert run("agree", "--dry-run")[1] == "Nothing would change in the shape.\n"
    # what was committed since still counts in the weight, and the line says since when
    write(root, "src/todo/b.py", B + "\n\ndef more() -> int:\n    return 1\n")
    lines = run("agree", "--dry-run")[1].splitlines()
    assert lines[:3] == ["Functions and fields", "  [b]", "  + more() -> int"]
    assert lines[3] == line and lines[4] == "Since the last agree:  +1 function  +3 lines"


def test_what_the_code_shows_of_an_entry_is_in_the_same_block(run, pointed):  # noqa: F811
    out = run("map")[1]
    assert (
        "Does not fit yet: 2. 1 of 2 parts fit the cutter.\n"
        "  report   uses store against the cutter (1 line)   src/todo/report.py\n"
        "  tasks    also written by report                   src/todo/report.py\n"
    ) in out
    shown = json.loads(run("check", "--json")[1])["misfits"]
    assert shown == [
        {
            "kind": "import-not-allowed",
            "about": "report -> store",
            "part": "report",
            "text": "uses store against the cutter (1 line)",
            "parts": ["report"],
            "why": COUNTS,
            "files": ["src/todo/report.py"],
            "by": {"report": ["add_task"]},
            "enters": [],
        },
        {
            "kind": "second-writer",
            "about": "tasks: report",
            "part": "tasks",
            "text": "also written by report",
            "parts": ["report"],
            "why": "report still writes the count",
            "files": ["src/todo/report.py"],
            "by": {},
            "enters": [],
        },
    ]
    out = run("check")[1]
    assert f"  report: uses store against the cutter (1 line) — {COUNTS}\n" in out
    assert "  tasks: also written by report — report still writes the count\n" in out
    card = run("map", "src/todo/report.py")[1]
    assert (
        f"  DOES NOT FIT  uses store against the cutter (1 line) — {COUNTS}\n"
        "                also writes tasks — report still writes the count\n"
    ) in card


def test_an_outside_part_that_writes_stored_data_is_on_its_row(run, pointed):  # noqa: F811
    root = pointed.root
    assert run("agree", "as it is")[0] == 0
    append(root, BONES, '\n[parts.sheet]\noutside = true\npurpose = "The shared sheet"\n')
    # nothing in the code says an outside part writes: the entry alone does
    append(root, BONES, _entry("second-writer", "tasks: sheet", "the sheet syncs"))
    found = json.loads(run("check", "--json")[1])
    assert not [f for f in found["findings"] if f["code"] in ("second-writer", "misfit-stale")]
    assert found["misfits"][-1] == {
        "kind": "second-writer",
        "about": "tasks: sheet",
        "part": "tasks",
        "text": "also written by sheet, outside the app",
        "parts": [],
        "why": "the sheet syncs",
        "files": [],
        "by": {},
        "enters": [],
    }
    out = run("map")[1]
    assert (
        "  tasks    also written by report                   src/todo/report.py\n"
        "  tasks    also written by sheet, outside the app\n"
    ) in out
    assert "  tasks: also written by sheet, outside the app — the sheet syncs\n" in run("check")[1]
    out = run("agree", "--dry-run")[1]
    assert "New outside service: sheet.\n" in out
    assert "Newly accepted as not fitting\n  second-writer (tasks: sheet): the sheet syncs\n" in out
    assert out.splitlines()[-1].startswith("Needs the person's yes: this changes")
    assert "what does not fit" in out.splitlines()[-1]
    # stale when the data it names is kept by no part any more
    append(root, BONES, _entry("second-writer", "gone: sheet", "it was moved"))
    assert (
        "Can be tightened, no yes needed\n  misfit second-writer (gone: sheet) names what is "
        "no longer declared; remove the entry\n"
    ) in run("map")[1]
    # and one that names a part that is not declared is like any writer that does not write
    append(root, BONES, _entry("second-writer", "tasks: nobody", "it was moved"))
    assert ("  misfit second-writer (tasks: nobody) no longer happens; remove the entry\n") in run(
        "map"
    )[1]


def test_the_entries_about_the_members_of_a_part_stand_together():
    def row(about: str) -> dict:
        return {"part": about.split()[0], "about": about, "text": "uses it", "files": []}

    listed = [row("plugins/* -> ui"), row("cli -> ui"), row("plugins/* -> core"), row("ui -> db")]
    rows = misfits.rows(listed)
    assert [line.split()[0] for line in rows] == ["plugins/*", "plugins/*", "cli", "ui"]
