"""`seam:` pointers: comments that attach code to the cutter where its place cannot say.
And the lines that break the cutter, which the bones accept with a `[[misfit]]` entry."""

import ast
import json

import pytest
from conftest import BONES, INTERFACES, STUB, append, write

from seamful import bones, check, gitops, manifest, misfits, pointers, shapes
from seamful.extract import extract, python, python_calls

POINTERS = ".seamful/shapes/pointers.txt"
FILE = "src/todo/report.py"
# goes into `[parts.store]`, the last table of the fixture's bones
KEEPS = 'keeps = { tasks = "a file" }\n'
REPORT_PART = '\n[parts.report]\npurpose = "Reports"\n'
ALLOWED = REPORT_PART + 'uses = ["store"]\n'
USE = """
[uses.add]
story = "I add a task."
steps = ["types: it"]
stores = ["tasks"]
"""
WHY = "report counts through store for now"
IMPORT_MISFIT = f"""
[[misfit]]
kind = "import-not-allowed"
about = "report -> store"
why = "{WHY}"
"""
WRITER_MISFIT = """
[[misfit]]
kind = "second-writer"
about = "tasks: report"
why = "report still writes the count"
"""
REACH_MISFIT = """
[[misfit]]
kind = "private-reach"
about = "report -> store"
why = "no reader yet"
"""
REPORT = '''from todo.store import add_task


def report() -> int:  # seam: use add
    """Report."""
    # seam: writes tasks
    return add_task("x")
'''
A_TEST = "def test_it():\n    pass\n"


@pytest.fixture
def pointed(run, todo_project):
    """`report` uses `store` against the cutter and writes its data; the bones accept both."""
    root = todo_project.root
    write(root, FILE, REPORT)
    write(root, "src/todo/__main__.py", "from todo import report, store\n\nX = (report, store)\n")
    write(root, "tests/uses/test_add.py", A_TEST)
    append(root, BONES, KEEPS + REPORT_PART + USE + IMPORT_MISFIT + WRITER_MISFIT)
    return todo_project


def _swap(root, old: str, new: str) -> None:
    """Replace a piece of the bones with another."""
    text = (root / BONES).read_text()
    assert old in text
    write(root, BONES, text.replace(old, new))


def _read(project) -> list[tuple]:
    found = manifest.load(project)
    read = pointers.read(project.root, extract(project.root, found))
    return [(p.kind, p.name, p.part, p.file, p.line) for p in read]


def _findings(run, *command) -> dict[str, dict]:
    out = run(*(command or ("check",)), "--json")[1]
    return {f["code"]: f for f in json.loads(out)["findings"]}


def _misfits(run) -> list[tuple]:
    apart = json.loads(run("check", "--json")[1])["misfits"]
    return [(m["kind"], m["about"], m["text"], m["why"]) for m in apart]


def test_a_pointer_is_a_comment_at_the_end_of_its_line_or_alone_above_it(pointed):
    assert _read(pointed) == [
        ("use", "add", "report", FILE, 4),
        ("writes", "tasks", "report", FILE, 7),
    ]


def test_a_pointer_may_name_several_with_commas_between(pointed):
    root = pointed.root
    text = REPORT.replace("seam: use add", "seam: use add, add  then words")
    write(root, FILE, text.replace("seam: writes tasks", "seam: writes tasks,tasks , tasks"))
    assert _read(pointed) == [
        *[("use", "add", "report", FILE, 4)] * 2,
        *[("writes", "tasks", "report", FILE, 7)] * 3,
    ]


def test_a_misfit_about_a_use_case_shows_where_it_enters(run, pointed):
    root = pointed.root
    (root / "tests/uses/test_add.py").unlink()
    append(root, BONES, '\n[[misfit]]\nkind = "use-no-test"\nabout = "add"\nwhy = "soon"\n')
    assert "                use case add has no test — soon\n" in run("map", "report")[1]
    assert "DOES NOT FIT" not in run("map", "store")[1]
    (misfit,) = [m for m in _misfit_data(run) if m["kind"] == "use-no-test"]
    assert (misfit["parts"], misfit["enters"]) == ([], [{"part": "report", "file": FILE}])
    # in the dry run, only where a touched file holds its pointer
    assert misfits.of_part([misfit], "report", {"src/todo/other.py"}) == []
    assert run("agree", "with what does not fit")[0] == 0
    append(root, FILE, "\n# a note\n")
    touches = "This change touches report, which has 3 things that do not fit yet: "
    assert "; and 1 more (seamful map report)." in run("agree", "--dry-run")[1]
    assert touches in run("agree", "--dry-run")[1]


def _misfit_data(run) -> list[dict]:
    return json.loads(run("check", "--json")[1])["misfits"]


def test_seam_misfit_is_a_comment_like_any_other(run, pointed):
    root = pointed.root
    write(root, FILE, REPORT.replace("add_task\n", "add_task  # seam: misfit for now\n", 1))
    assert [kind for kind, *_ in _read(pointed)] == ["use", "writes"]
    assert "pointer-unknown" not in _findings(run)
    # it accepts nothing: only the entry in the bones does
    _swap(root, IMPORT_MISFIT, "")
    assert _findings(run)["import-not-allowed"]["severity"] == "fail"


def test_a_pointer_is_read_in_any_text_file_and_belongs_to_the_part_of_its_file(pointed):
    root = pointed.root
    write(root, FILE, 'X = "# seam: use add"\n"""# seam: writes tasks"""\n')
    write(root, "src/todo/store/__init__.py", STUB)
    (root / "src/todo/store.py").unlink()
    write(root, "src/todo/store/schema.sql", "-- seam: writes tasks\nCREATE TABLE tasks (id);\n")
    write(root, "src/todo/store/view.js", "save(task) // seam: writes tasks\n/* seam: use add */\n")
    write(root, "src/todo/__main__.py", "def main():  # seam: use add\n    pass\n")
    write(root, "web/app.ts", "// seam: use add\nexport function add() {}\n")
    write(root, ".seamful/notes.md", "# seam: use add\n")
    write(root, "web/logo.png", b"\x89PNG\x00# seam: use add\n".decode("latin-1"))
    assert _read(pointed) == [
        ("use", "add", "entry", "src/todo/__main__.py", 1),
        ("writes", "tasks", "store", "src/todo/store/schema.sql", 2),
        ("writes", "tasks", "store", "src/todo/store/view.js", 1),
        ("use", "add", "store", "src/todo/store/view.js", 3),
        ("use", "add", None, "web/app.ts", 2),
    ]


def test_a_pointer_in_no_part_is_reported_with_code_in_no_part(run, pointed):
    write(pointed.root, "web/app.ts", "// seam: use add\nexport function add() {}\n")
    out = run("map")[1]
    assert "Code in no part\n  seam: use add at web/app.ts:2 is in a file in no part\n" in out
    data = json.loads(run("map", "--json")[1])
    assert data["outside_pointers"] == [
        {"kind": "use", "name": "add", "file": "web/app.ts", "line": 2}
    ]
    # it attaches nothing: it may name anything, and no shape records it
    write(pointed.root, "web/app.ts", "// seam: use nothing-declared\n")
    assert "pointer-unknown" not in _findings(run)
    assert run("agree", "pointers")[0] == 0
    assert "web/app.ts" not in (pointed.root / POINTERS).read_text()


def test_use_and_writes_must_name_what_is_declared(run, pointed):
    root = pointed.root
    write(root, FILE, REPORT.replace("use add", "use ad").replace("writes tasks", "writes task"))
    code, out, _ = run("agree", "--dry-run", "--json")
    said = [f for f in json.loads(out)["findings"] if f["code"] == "pointer-unknown"]
    assert code == 1 and [(f["severity"], f["message"], f["path"], f["subject"]) for f in said] == [
        ("fail", f"seam: use ad at {FILE}:4 names no use case", FILE, f"{FILE}: use ad"),
        (
            "fail",
            f"seam: writes task at {FILE}:7 names nothing a part keeps",
            FILE,
            f"{FILE}: writes task",
        ),
    ]


def test_a_function_with_a_use_pointer_is_in_use_and_its_part_is_started(run, pointed):
    root = pointed.root
    write(root, "src/todo/__main__.py", "from todo import store\n\nX = store\n")
    found = _findings(run)
    assert "unused-export" not in found and "unused-part" not in found
    write(root, FILE, REPORT.replace("  # seam: use add", ""))
    found = _findings(run)
    assert found["unused-export"]["subject"] == "report: report"
    assert found["unused-part"]["subject"] == "report"


def test_an_entry_in_the_bones_accepts_an_import_they_do_not_allow(run, pointed):
    root = pointed.root
    assert "import-not-allowed" not in _findings(run, "agree", "--dry-run")
    assert (
        "import-not-allowed",
        "report -> store",
        "uses store against the cutter (1 line)",
        WHY,
    ) in (_misfits(run))
    assert f"  report: uses store against the cutter (1 line) — {WHY}\n" in run("check")[1]
    # with no entry, the finding names the lines to fix or to accept
    _swap(root, IMPORT_MISFIT, "")
    code, out, _ = run("agree", "--dry-run", "--json")
    found = {f["code"]: f for f in json.loads(out)["findings"]}["import-not-allowed"]
    assert code == 1 and found["severity"] == "fail"
    assert found["message"] == (
        f"report imports store, and report's uses does not name store ({FILE}:1)"
    )
    assert found["path"] == FILE and found["subject"] == "report -> store"
    assert "import-not-allowed" not in [kind for kind, *_ in _misfits(run)]
    # an entry for the pair the other way round accepts nothing, and is stale
    append(root, BONES, IMPORT_MISFIT.replace("report -> store", "store -> report"))
    found = _findings(run)
    assert found["import-not-allowed"]["subject"] == "report -> store"
    assert found["misfit-stale"]["subject"] == "import-not-allowed: store -> report"
    # the part's `uses` allows it, and then nothing is left to accept
    _swap(root, REPORT_PART, ALLOWED)
    assert "import-not-allowed" not in _findings(run)


def test_one_entry_accepts_every_line_between_its_two_parts(run, pointed):
    root = pointed.root
    several = "from todo.store import (\n    add_task,\n)\nfrom todo import store\n\nX = store\n"
    write(root, FILE, several + REPORT.split("\n", 1)[1])
    assert "import-not-allowed" not in _findings(run, "agree", "--dry-run")
    assert (
        "import-not-allowed",
        "report -> store",
        "uses store against the cutter (2 lines)",
        WHY,
    ) in (_misfits(run))
    _swap(root, IMPORT_MISFIT, "")
    assert _findings(run)["import-not-allowed"]["message"] == (
        f"report imports store, and report's uses does not name store ({FILE}:1, 4)"
    )


def test_the_entry_point_may_import_any_part(run, pointed):
    # the fixture's `__main__.py` imports report and store, and nothing says it may
    found = json.loads(run("check", "--json")[1])["findings"]
    assert not [f for f in found if f["code"] == "import-not-allowed"]
    assert bones.load(pointed).users("report") == []


def test_an_entry_in_the_bones_accepts_a_private_reach(run, pointed):
    root = pointed.root
    _swap(root, REPORT_PART, ALLOWED)
    _swap(root, IMPORT_MISFIT + WRITER_MISFIT, "")
    write(root, "src/todo/store.py", STUB + "\n_tasks = []\n_more = []\n")
    reach = "from todo import store\n\nX = store._tasks\n"
    reach += "Y = [\n    store._tasks,\n    store._more,\n]\n"
    write(root, FILE, reach)
    found = _findings(run)["private-reach"]
    assert found["severity"] == "warn" and found["subject"] == "report -> store"
    assert found["message"] == (
        f"report reaches into store's private names 3 times: _more, _tasks (first at {FILE}:3)"
    )
    assert "private-reach" not in [kind for kind, *_ in _misfits(run)]
    append(root, BONES, REACH_MISFIT)
    found = _findings(run)
    assert "private-reach" not in found and "misfit-stale" not in found
    assert _misfits(run)[0] == (
        "private-reach",
        "report -> store",
        "reaches into store's private names (3 lines)",
        "no reader yet",
    )
    # the shape records a line for each name in each file
    assert run("agree", "two names")[0] == 0
    assert (root / POINTERS).read_text().splitlines()[2:4] == [
        f"misfit private-reach report -> store: _more ({FILE})",
        f"misfit private-reach report -> store: _tasks ({FILE}, 2 lines)",
    ]
    # an import the bones allow is no reach, and the entry is then stale
    write(root, FILE, "from todo import store\n\nX = store\n")
    stale = _findings(run)["misfit-stale"]
    assert stale["message"] == (
        "misfit private-reach (report -> store) no longer happens; remove the entry"
    )


def test_an_entry_that_accepts_nothing_any_more_is_stale(run, pointed):
    root = pointed.root
    _swap(root, REPORT_PART, ALLOWED)
    found = _findings(run)["misfit-stale"]
    assert found["severity"] == "warn" and found["path"] == BONES
    assert found["subject"] == "import-not-allowed: report -> store"
    assert found["message"] == (
        "misfit import-not-allowed (report -> store) no longer happens; remove the entry"
    )
    assert "import-not-allowed" not in [kind for kind, *_ in _misfits(run)]
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and f"\nmisfit-stale: {BONES}: {found['message']}\n" in out
    assert run("agree", "the import is allowed")[0] == 0
    assert run("agree", "--dry-run")[1].splitlines() == [
        f"misfit-stale: {BONES}: {found['message']}",
        "Nothing would change in the shape. Remove the stale entry above.",
    ]
    # so is one for a writer that no longer writes
    write(root, FILE, REPORT.replace("    # seam: writes tasks\n", ""))
    said = [f["message"] for f in json.loads(run("check", "--json")[1])["findings"]]
    assert "misfit second-writer (tasks: report) no longer happens; remove the entry" in said


def test_a_writes_pointer_outside_the_owner_is_a_second_writer(run, pointed):
    root = pointed.root
    # the bones accept it: it is a misfit, not a finding
    assert "second-writer" not in _findings(run)
    assert (
        "second-writer",
        "tasks: report",
        "also written by report",
        "report still writes the count",
    ) in _misfits(run)
    assert "\n          also written by: report\n" in run("map", "--data")[1]
    shown = json.loads(run("map", "--data", "--json")[1])
    assert shown["data"][0]["also_written_by"] == ["report"]
    assert "also written by report" in run("map", "store")[1]
    # with no entry it fails
    _swap(root, WRITER_MISFIT, "")
    code, out, _ = run("agree", "--dry-run", "--json")
    found = {f["code"]: f for f in json.loads(out)["findings"]}["second-writer"]
    assert code == 1 and found == {
        "code": "second-writer",
        "severity": "fail",
        "message": f"report writes tasks, which store keeps ({FILE}:7)",
        "path": FILE,
        "subject": "tasks: report",
    }
    assert "second-writer" not in [kind for kind, *_ in _misfits(run)]
    assert run("check")[0] == 1
    # the owner's own pointer is no second writer
    write(root, "src/todo/store.py", STUB + "# seam: writes tasks\nX = 1\n")
    write(root, FILE, REPORT.replace("    # seam: writes tasks\n", ""))
    assert "second-writer" not in _findings(run)
    assert "second-writer" not in [kind for kind, *_ in _misfits(run)]


def test_agree_records_the_pointers_without_line_numbers(run, pointed):
    root = pointed.root
    assert run("agree", "with pointers")[0] == 0
    assert (root / POINTERS).read_text() == (
        "# Produced by seamful from the `seam:` pointers in the code, and from what the bones "
        "accept of it as not fitting. Changes only through `seamful agree`.\n"
        "\n"
        f"misfit import-not-allowed report -> store: add_task ({FILE})\n"
        f"use add in report ({FILE})\n"
        f"writes tasks in report ({FILE}), not its owner\n"
    )
    assert run("check")[0] == 0
    shapes = json.loads(run("map", "--json")[1])["shapes"]
    assert shapes == [
        {"file": INTERFACES, "state": "current"},
        {"file": POINTERS, "state": "current"},
    ]
    # a pointer that moves with its line changes nothing
    write(root, FILE, '"""Reports."""\n\n' + REPORT)
    assert run("check")[0] == 0
    code, _, err = run("agree", "moved")
    assert code == 1 and "nothing to agree" in err
    # one that goes does
    write(root, FILE, REPORT.replace("  # seam: use add", ""))
    found = _findings(run)["shape-changed"]
    assert found["path"] == POINTERS and "- use add in report" in found["message"]


def test_no_pointers_file_before_there_is_a_pointer(run, todo_project):
    assert run("agree", "store")[0] == 0
    assert not (todo_project.root / POINTERS).exists()
    assert [s["file"] for s in json.loads(run("map", "--json")[1])["shapes"]] == [INTERFACES]


def _dry(run) -> dict:
    return json.loads(run("agree", "--dry-run", "--json")[1])


def test_a_new_misfit_and_a_new_second_writer_need_the_persons_yes(run, pointed):
    root = pointed.root
    plain = REPORT.replace("    # seam: writes tasks\n", "").replace("  # seam: use add", "")
    write(root, FILE, plain)
    _swap(root, REPORT_PART, ALLOWED)
    _swap(root, IMPORT_MISFIT + WRITER_MISFIT, "")
    assert run("agree", "as it should be")[0] == 0
    # a use pointer comes and goes without a yes
    write(root, FILE, plain.replace("-> int:", "-> int:  # seam: use add"))
    dry = _dry(run)
    assert dry["needs_yes"] is False and dry["changes"] == [
        {"kind": "shape-line", "text": f"+ use add in report ({FILE})", "shape": "Pointers"}
    ]
    assert run("agree", "an entry")[0] == 0
    # a second writer fails until the bones accept it, and the entry needs a yes
    write(root, FILE, plain.replace("    return", "    # seam: writes tasks\n    return"))
    assert _findings(run, "agree", "--dry-run")["second-writer"]["severity"] == "fail"
    append(root, BONES, WRITER_MISFIT)
    dry = _dry(run)
    assert dry["needs_yes"] is True and dry["changes"] == [
        {
            "kind": "misfit-added",
            "shape": "Newly accepted as not fitting",
            "text": "second-writer (tasks: report): report still writes the count",
        },
        {"kind": "shape-line", "text": f"- use add in report ({FILE})", "shape": "Pointers"},
        {
            "kind": "shape-line",
            "text": f"+ writes tasks in report ({FILE}), not its owner",
            "shape": "Pointers",
        },
    ]
    _swap(root, WRITER_MISFIT, "")
    write(root, FILE, plain)
    # so does a new misfit between two parts; the lines it accepts are lines of the shape
    _swap(root, ALLOWED, REPORT_PART)
    append(root, BONES, IMPORT_MISFIT)
    dry = _dry(run)
    assert dry["needs_yes"] is True and dry["changes"] == [
        {"kind": "uses-lost", "text": "report -> store", "shape": "May no longer use"},
        {
            "kind": "misfit-added",
            "shape": "Newly accepted as not fitting",
            "text": f"import-not-allowed (report -> store): {WHY}",
        },
        {"kind": "shape-line", "text": f"- use add in report ({FILE})", "shape": "Pointers"},
        {
            "kind": "shape-line",
            "text": f"+ misfit import-not-allowed report -> store: add_task ({FILE})",
            "shape": "Pointers",
        },
    ]
    assert run("agree", "a misfit")[0] == 0
    # one that goes needs none: here the yes is for what report may now use
    _swap(root, REPORT_PART, ALLOWED)
    _swap(root, IMPORT_MISFIT, "")
    dry = _dry(run)
    assert [(c["kind"], c["text"]) for c in dry["changes"]] == [
        ("misfit-removed", "No longer a misfit: import-not-allowed (report -> store)."),
        ("uses-gained", "report -> store"),
        ("shape-line", f"- misfit import-not-allowed report -> store: add_task ({FILE})"),
    ]
    # taking the entry out with the import it accepted needs no yes at all
    _swap(root, ALLOWED, REPORT_PART)
    write(
        root,
        FILE,
        plain.replace("from todo.store import add_task\n", "").replace('add_task("x")', "1"),
    )
    dry = _dry(run)
    assert dry["needs_yes"] is False
    assert [c["kind"] for c in dry["changes"] if c.get("shape") != "Functions and fields"] == [
        "misfit-removed",
        "shape-line",
    ]


def test_a_new_misfit_is_said_once_however_many_lines_it_accepts(run, pointed):
    root = pointed.root
    write(root, FILE, REPORT + "\nfrom todo import store\n\nX = store\n")
    dry = _dry(run)
    said = [c["text"] for c in dry["changes"] if c["kind"] == "misfit-added"]
    assert said == [
        f"import-not-allowed (report -> store): {WHY}",
        "second-writer (tasks: report): report still writes the count",
    ]
    assert [c["text"] for c in dry["changes"] if c.get("shape") == "Pointers"] == [
        f"+ misfit import-not-allowed report -> store: add_task ({FILE})",
        f"+ misfit import-not-allowed report -> store: store ({FILE})",
        f"+ use add in report ({FILE})",
        f"+ writes tasks in report ({FILE}), not its owner",
    ]


def test_the_same_pointer_on_several_lines_is_one_line_that_counts_them(run, pointed):
    root = pointed.root
    more = "\nfrom todo.store import add_task\n"
    again = '\n\ndef again() -> int:\n    """Again."""\n    # seam: writes tasks\n    return 1\n'
    write(root, FILE, REPORT + more + again)
    assert run("agree", "twice each")[0] == 0
    assert (root / POINTERS).read_text().splitlines()[2:] == [
        f"misfit import-not-allowed report -> store: add_task ({FILE}, 2 lines)",
        f"use add in report ({FILE})",
        f"writes tasks in report ({FILE}, 2 lines), not its owner",
    ]
    assert run("agree", "--dry-run")[1] == "Nothing would change in the shape.\n"
    # more lines of what was agreed need the person's yes
    third = more.replace("add_task\n", "add_task as kept\n") + again.replace("again", "more")
    write(root, FILE, REPORT + more + again + third)
    dry = _dry(run)
    assert dry["needs_yes"] is True
    assert [(c["kind"], c["text"]) for c in dry["changes"] if c["kind"] != "shape-line"] == [
        (
            "misfit-added",
            f"more of import-not-allowed (report -> store): add_task on 2 → 3 lines in {FILE}",
        ),
        (
            "second-writer-added",
            f"tasks is written on more lines by report ({FILE}, 2 → 3 lines).",
        ),
    ]
    assert not [c for c in dry["changes"] if c["text"].startswith("- misfit")]
    # fewer need none
    write(root, FILE, REPORT)
    dry = _dry(run)
    assert dry["needs_yes"] is False and {c["kind"] for c in dry["changes"]} == {"shape-line"}
    assert f"+ writes tasks in report ({FILE}), not its owner" in [
        c["text"] for c in dry["changes"]
    ]


def test_a_part_that_writes_again_under_an_agreed_entry_needs_the_persons_yes(run, pointed):
    root = pointed.root
    write(root, FILE, REPORT.replace("    # seam: writes tasks\n", ""))
    assert run("agree", "report writes nothing now")[0] == 0
    write(root, FILE, REPORT)
    dry = _dry(run)
    assert dry["needs_yes"] is True and dry["changes"] == [
        {
            "kind": "second-writer-added",
            "shape": "Newly accepted as not fitting",
            "text": f"tasks is now also written by report ({FILE}).",
        }
    ]
    assert "Needs the person's yes: this changes what does not fit." in (
        run("agree", "--dry-run")[1].splitlines()
    )


def test_more_names_under_an_agreed_entry_need_the_persons_yes(run, pointed):
    root = pointed.root
    write(root, "src/todo/store.py", STUB + "\n_tasks = []\n_more = []\n")
    several = "from todo.store import (\n    add_task,\n)\n"
    body = REPORT.split("\n", 1)[1]
    write(root, FILE, several + body)
    assert run("agree", "one name")[0] == 0
    assert (root / POINTERS).read_text().splitlines()[2] == (
        f"misfit import-not-allowed report -> store: add_task ({FILE})"
    )
    # another name on a new line of the same statement
    write(root, FILE, several.replace("add_task,\n", "add_task,\n    other,\n") + body)
    found = _findings(run)["shape-changed"]
    assert (
        found["path"] == POINTERS
        and "+ misfit import-not-allowed report -> store: other" in (found["message"])
    )
    dry = _dry(run)
    assert dry["needs_yes"] is True and [c["text"] for c in dry["changes"]] == [
        f"more of import-not-allowed (report -> store): other in {FILE}"
    ]
    # a private name is one more name imported, and a reach the bones do not accept yet
    private = several.replace("add_task,\n", "add_task,\n    _tasks,\n")
    write(root, FILE, private + body)
    dry = _dry(run)
    assert dry["needs_yes"] is True and [c["text"] for c in dry["changes"]] == [
        f"more of import-not-allowed (report -> store): _tasks in {FILE}"
    ]
    assert _findings(run)["private-reach"]["subject"] == "report -> store"
    # the entry that accepts the reach is new, and what it accepts is a line of the shape
    append(root, BONES, REACH_MISFIT)
    dry = _dry(run)
    assert dry["needs_yes"] is True and [c["text"] for c in dry["changes"]] == [
        "private-reach (report -> store): no reader yet",
        f"more of import-not-allowed (report -> store): _tasks in {FILE}",
        f"+ misfit private-reach report -> store: _tasks ({FILE})",
    ]
    assert "private-reach" not in _findings(run)
    assert run("agree", "a private name")[0] == 0
    # a second private name is more of both
    write(root, FILE, private.replace("_tasks,\n", "_tasks,\n    _more,\n") + body)
    dry = _dry(run)
    assert dry["needs_yes"] is True and [c["text"] for c in dry["changes"]] == [
        f"more of import-not-allowed (report -> store): _more in {FILE}",
        f"more of private-reach (report -> store): _more in {FILE}",
    ]
    # fewer names need none, and neither does the same statement on other lines
    write(root, FILE, "from todo.store import add_task, _tasks\n" + body)
    assert run("agree", "--dry-run")[1].endswith("\nNothing would change in the shape.\n")
    write(root, FILE, "from todo.store import add_task\n" + body)
    dry = _dry(run)
    assert dry["needs_yes"] is False and [c["text"] for c in dry["changes"]] == [
        f"- misfit import-not-allowed report -> store: _tasks ({FILE})",
        f"- misfit private-reach report -> store: _tasks ({FILE})",
    ]


NESTED = """
[parts.shop]
purpose = "The shop"

[parts."shop/orders"]
purpose = "Order rules"
"""


@pytest.fixture
def nested(run, pointed):
    """`shop` and, inside its folder, `shop/orders`: two parts."""
    root = pointed.root
    write(
        root,
        "src/todo/shop/__init__.py",
        'def open_shop() -> int:\n    """Open."""\n    return 1\n',
    )
    write(root, "src/todo/shop/orders.py", 'def order() -> int:\n    """Order."""\n    return 1\n')
    append(root, BONES, NESTED)
    return pointed


def _breaks(run) -> list[tuple]:
    found = json.loads(run("check", "--json")[1])["findings"]
    return [(f["subject"], f["message"]) for f in found if f["code"] == "import-not-allowed"]


def test_a_nested_part_is_a_part_the_bones_must_let_another_use(run, nested):
    root = nested.root
    found = json.loads(run("check", "--json")[1])["findings"]
    assert not [f for f in found if f["code"] in ("undeclared-module", "module-missing")]
    write(root, "src/todo/store.py", STUB + "from todo.shop.orders import order\n\nX = order\n")
    said = (
        "store imports shop/orders, and store's uses does not name shop/orders "
        "(src/todo/store.py:4)"
    )
    assert _breaks(run) == [("store -> shop/orders", said)]
    # using the part it is inside is not using it
    _swap(
        root,
        'test = "tests/seams/test_store.py"\n',
        'test = "tests/seams/test_store.py"\nuses = ["shop"]\n',
    )
    assert _breaks(run) == [("store -> shop/orders", said)]
    _swap(root, 'uses = ["shop"]', 'uses = ["shop/orders"]')
    assert _breaks(run) == []
    # and the other way round: its `uses` does not let it import the part around it
    write(root, "src/todo/store.py", STUB + "from todo import shop\n\nX = shop\n")
    assert _breaks(run) == [
        (
            "store -> shop",
            "store imports shop, and store's uses does not name shop (src/todo/store.py:4)",
        )
    ]
    # an entry accepts the pair, named as the parts are
    write(root, "src/todo/store.py", STUB + "from todo.shop import orders\n\nX = orders\n")
    _swap(root, 'uses = ["shop/orders"]\n', "")
    assert _breaks(run) == [("store -> shop/orders", said)]
    append(root, BONES, IMPORT_MISFIT.replace("report -> store", "store -> shop/orders"))
    assert _breaks(run) == []
    apart = json.loads(run("check", "--json")[1])["misfits"]
    assert ("import-not-allowed", "store -> shop/orders", "store", ["store"]) in [
        (m["kind"], m["about"], m["part"], m["parts"]) for m in apart
    ]


def test_a_nested_part_imports_only_what_its_own_uses_names(run, nested):
    root = nested.root
    orders = "from todo.store import add_task\nfrom todo import shop\n\n\n"
    orders += 'def order() -> int:\n    """Order."""\n    return add_task("x") + shop.open_shop()\n'
    write(root, "src/todo/shop/orders.py", orders)
    file = "src/todo/shop/orders.py"
    assert _breaks(run) == [
        (
            "shop/orders -> store",
            f"shop/orders imports store, and shop/orders' uses does not name store ({file}:1)",
        ),
        (
            "shop/orders -> shop",
            f"shop/orders imports shop, and shop/orders' uses does not name shop ({file}:2)",
        ),
    ]
    # what the part around it may use is not what it may use
    _swap(root, 'purpose = "The shop"\n', 'purpose = "The shop"\nuses = ["store"]\n')
    assert [subject for subject, _ in _breaks(run)] == [
        "shop/orders -> store",
        "shop/orders -> shop",
    ]
    _swap(root, 'purpose = "Order rules"\n', 'purpose = "Order rules"\nuses = ["store"]\n')
    assert [subject for subject, _ in _breaks(run)] == ["shop/orders -> shop"]
    # an entry accepts the other pair, and the shape records it under the nested name
    append(root, BONES, IMPORT_MISFIT.replace("report -> store", "shop/orders -> shop"))
    assert _breaks(run) == []
    write(root, "tests/uses/test_add.py", A_TEST)
    assert run("agree", "nested")[0] == 0
    assert f"misfit import-not-allowed shop/orders -> shop: shop ({file})" in (
        (root / POINTERS).read_text().splitlines()
    )
    # the part around it imports it like any other part
    write(root, "src/todo/shop/__init__.py", "from todo.shop.orders import order\n\nX = order\n")
    assert [subject for subject, _ in _breaks(run)] == ["shop -> shop/orders"]


def test_one_run_does_each_piece_of_work_once(run, pointed, monkeypatch):
    """Each pass over the tree, and each look into git for the agreed commit, at most once
    for a tree in one command: the result is passed along."""
    done: list[tuple] = []

    def count(module, name: str) -> None:
        real = getattr(module, name)

        def counted(*args, **kwargs):
            done.append((name, args[0]))  # what was done, and for which tree
            return real(*args, **kwargs)

        monkeypatch.setattr(module, name, counted)

    for name in ("extract_python", "export_uses", "private_reaches", "part_trees"):
        count(python, name)
    for name in ("tests_importing", "imported_packages"):
        count(python, name)
    count(pointers, "_files")
    count(python_calls, "Code")
    count(check, "required")
    count(shapes, "produce")
    count(gitops, "_look_up_agreed")
    root = pointed.root
    for command, least in (
        (["check"], {"extract_python", "export_uses", "private_reaches", "Code", "produce"}),
        (["map"], {"extract_python", "export_uses", "tests_importing", "Code", "required"}),
        (["map", "store"], {"extract_python", "_files"}),
        (["map", "--entries"], {"extract_python", "_files", "Code"}),
        (["map", "--use", "add", "--draft"], {"extract_python", "_files", "Code"}),
        (["agree", "--dry-run"], {"extract_python", "required", "produce", "_look_up_agreed"}),
        (["agree", "with pointers"], {"extract_python", "required", "produce", "Code"}),
        (["agree", "--dry-run"], {"extract_python", "required", "produce", "Code"}),
        (["view", "--no-open", "--out", str(root.parent / "view.html")], {"extract_python"}),
    ):
        del done[:]
        run(*command)
        assert len(done) == len(set(done)), (command, sorted(map(str, done)))
        assert least <= {name for name, _ in done}, command
    # after an agree, the dry run weighs the agreed tree too: another tree, read once
    del done[:]
    run("agree", "--dry-run")
    assert len([tree for name, tree in done if name == "extract_python"]) == 2
    del done[:]
    run("recipes")
    assert done == []


def test_whoever_keeps_a_project_across_agrees_sees_each_new_agree(run, pointed):
    root = pointed.root
    assert gitops.agreed(root) is None and bones.agreed_text(pointed) is None
    assert run("agree", "first")[0] == 0
    first = gitops.agreed(root)
    assert first is not None and bones.agreed_text(pointed) == (root / BONES).read_text()
    append(root, BONES, '\n[parts.later]\npurpose = "Later"\n')
    assert bones.agreed_text(pointed) != (root / BONES).read_text()
    assert run("agree", "second")[0] == 0
    assert gitops.agreed(root) != first
    assert bones.agreed_text(pointed) == (root / BONES).read_text()
    # inside one command it is looked up once, and the commit a command makes forgets it
    with gitops.one_command():
        second = gitops.agreed(root)
        gitops.git(root, "commit", "-q", "--allow-empty", "-m", "agree: behind its back")
        assert gitops.agreed(root) == second
        gitops.commit_all(root, "agree: its own")
        assert gitops.agreed(root) not in (first, second)
    assert gitops.agreed(root) == gitops.git(root, "rev-parse", "HEAD")


@pytest.mark.parametrize(
    "source, lines",
    [
        ("p.write_text('x')\np.write_bytes(b'x')\np.read_text()\n", [1, 2]),
        ("open(p, 'w')\nopen(p, mode='ab')\nopen(p)\nopen(p, 'rb')\nopen(p, how)\n", [1, 2]),
        # a path opens with its mode first; a module's `open` with a mode second is not told
        ("p.open('a')\np.open()\nwave.open(buffer, 'wb')\n", [1]),
        ("json.dump(data, file)\njson.dumps(data)\nyaml.dump(data)\n", [1]),
        (
            "db.execute('INSERT INTO t VALUES (1)')\ndb.execute('SELECT 1')\n"
            "db.executemany('  update t set a = ?', rows)\ndb.execute(f'DELETE FROM {table}')\n"
            "db.execute(statement)\nexecute('DROP TABLE t')\n",
            [(1, "t"), (3, "t"), 4],
        ),
        (
            "SCHEMA = '''\nCREATE TABLE t (a)\n'''\nQUERY = 'SELECT 1'\n\n"
            "db.executescript(SCHEMA)\ndb.execute(QUERY)\n",
            [(6, "t")],
        ),
        # what is written to standard output or standard error is no store
        (
            "import sys\nfrom sys import stderr\nout = sys.stdout\n"
            "json.dump(x, sys.stdout)\njson.dump(x, out)\njson.dump(x, stderr)\n"
            "json.dump(x, sys.stdout.buffer)\nsys.stdout.write('x')\nsys.stderr.write('x')\n"
            "print('x', file=sys.stderr)\nprint('x', file=log)\njson.dump(x, log)\n",
            [12],
        ),
    ],
)
def test_what_plainly_writes(source, lines):
    found = python._writes(ast.parse(source))
    wrote = [line if table == "" else (line, table) for line, table in found]
    assert wrote == lines


@pytest.mark.parametrize(
    "statement, tables",
    [
        ("INSERT INTO outbox (a) VALUES (1)", ["outbox"]),
        ("insert or ignore into seen(key) values (?)", ["seen"]),
        ("REPLACE INTO kv VALUES (?, ?)", ["kv"]),
        ("UPDATE runs SET a = 1", ["runs"]),
        ("UPDATE OR REPLACE runs SET a = 1", ["runs"]),
        ("DELETE FROM seen WHERE a", ["seen"]),
        ("CREATE TABLE IF NOT EXISTS main.kv (k, v)", ["kv"]),
        ('ALTER TABLE "main"."runs" ADD COLUMN x', ["runs"]),
        ("INSERT INTO [kv] VALUES (1); delete from `seen`", ["kv", "seen"]),
        ("CREATE INDEX i ON kv (k)", [""]),
        ("DELETE FROM kv; DELETE FROM kv", ["kv"]),
    ],
)
def test_the_table_a_statement_writes(statement, tables):
    def wrote(source: str) -> list[tuple[int, str]]:
        return python._writes(ast.parse(source))

    assert [table for _, table in wrote(f"db.executescript({statement!r})\n")] == tables
    # the start of an f-string names a table only when the name ends there
    assert wrote("db.execute(f'INSERT INTO out{x} VALUES (1)')\n") == [(1, "")]
    assert wrote("db.execute(f'INSERT INTO out VALUES ({x})')\n") == [(1, "out")]


def test_a_write_with_no_pointer_is_worth_a_look(run, pointed):
    root = pointed.root
    saves = '\n\ndef save(path) -> None:\n    """Save."""\n    path.write_text(\'x\')\n'
    append(root, "src/todo/store.py", saves)
    append(root, FILE, saves)  # report holds a `seam: writes` pointer: it says what it writes
    found = [f for f in check.run_checks(pointed, commands=False).findings]
    (warning,) = [f for f in found if f.code == "write-not-kept"]
    assert (warning.severity, warning.subject) == ("warn", "src/todo/store.py")
    assert warning.message == (
        "store writes a file or a database that no part keeps (src/todo/store.py:8)"
    )
    assert "write-not-kept: store writes a file" in run("map")[1]
    assert run("agree", "--dry-run")[0] == 0
    why = "the cache is thrown away"
    append(
        root,
        BONES,
        f'\n[[misfit]]\nkind = "write-not-kept"\nabout = "src/todo/store.py"\nwhy = "{why}"\n',
    )
    checked = check.run_checks(pointed, commands=False)
    assert not [f for f in checked.findings if f.code == "write-not-kept"]
    assert [m.why for m in checked.misfits if m.kind == "write-not-kept"] == [why]


def test_a_statement_that_writes_a_kept_table_counts_as_a_writes_pointer(run, pointed):
    root = pointed.root
    saves = (
        '\n\ndef save(db) -> None:\n    """Save."""\n'
        "    db.execute('INSERT INTO tasks VALUES (1)')\n"
    )
    append(root, "src/todo/store.py", saves)  # in the part that keeps it: its own write
    append(root, FILE, saves.replace("(1)')", "(1)')  # seam: writes tasks"))
    assert not {"write-not-kept", "second-writer"} & set(_findings(run))
    assert run("agree", "kept")[0] == 0
    recorded = (root / POINTERS).read_text()
    assert "writes tasks in store (src/todo/store.py)\n" in recorded
    # a comment on the line of the statement is the same pointer, once
    assert f"writes tasks in report ({FILE}, 2 lines), not its owner\n" in recorded
    # in another part it is a second writer with no comment, and fails until it is accepted
    other = saves.replace("INSERT INTO", "DELETE FROM")
    other += "    db.execute('UPDATE cache SET a = 1')\n"
    write(root, "src/todo/other.py", other.lstrip())
    append(root, BONES, '\n[parts.other]\npurpose = "Other"\n')
    append(root, "src/todo/__main__.py", "from todo import other\n")
    found = _findings(run, "agree", "--dry-run")
    assert found["second-writer"]["message"] == (
        "other writes tasks, which store keeps (src/todo/other.py:3)"
    )
    # a table that is no kept name is a write nothing keeps, as before
    assert _findings(run)["write-not-kept"]["message"] == (
        "other writes a file or a database that no part keeps (src/todo/other.py:4)"
    )
    append(root, BONES, WRITER_MISFIT.replace("report", "other"))
    assert "second-writer" not in _findings(run, "agree", "--dry-run")
    assert ("second-writer", "tasks: other") in [m[:2] for m in _misfits(run)]


def test_a_file_of_a_part_that_git_ignores_is_read_like_any_other(run, pointed):
    root = pointed.root
    write(root, ".gitignore", "report.py\n")
    assert run("agree", "pointed")[0] == 0
    assert FILE not in gitops.tracked(root)
    # the pointers in it are still read, and what it offers is still in the shape
    assert ("use", "add", "report", FILE, 4) in _read(pointed)
    code, out, _ = run("agree", "--dry-run")
    assert (code, out) == (0, "Nothing would change in the shape.\n")
    out = run("map")[1]
    assert "  Git ignores 1 file of report (5 lines): read here, and not in what was agreed." in out
    assert json.loads(run("map", "--json")[1])["ignored"] == [
        {"part": "report", "files": 1, "lines": 5}
    ]
    # a change of something else weighs what it weighs: the ignored file is no part of it
    append(root, "src/todo/store.py", '\n\ndef more() -> None:\n    """More."""\n')
    assert "This change:  +1 function  +2 lines\n" in run("agree", "--dry-run")[1]


def test_an_accepted_warning_is_listed_by_what_it_is_without_the_advice(run, pointed):
    root = pointed.root
    append(root, "src/todo/store.py", '\n\ndef only() -> None:\n    """Only."""\n\n\nonly()\n')
    append(root, BONES, '\n[[misfit]]\nkind = "unused-export"\nabout = "store: only"\nwhy = "w"\n')
    checked = check.run_checks(pointed, commands=False)
    assert [m.text for m in checked.misfits if m.kind == "unused-export"] == [
        "only is used only inside store"
    ]
