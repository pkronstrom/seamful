"""What a first survey and a first dry run print: counts where there would be a line per
part, who imports whom, a summary of a long change, what ran, what was committed."""

import json

import pytest
import tomlkit
from conftest import BONES, FIX, append, invoke, write
from test_map import _overview

from seamful import gitops, mapview
from seamful.cli import main

APP = {
    "pyproject.toml": '[project]\nname = "tally"\nversion = "0"\ndependencies = []\n',
    "src/tally/__init__.py": "",
    "src/tally/__main__.py": "from tally import cli\n",
    "src/tally/cli.py": "from tally import core, report\n",
    "src/tally/core.py": 'def total() -> int:\n    """Add up."""\n    return 1\n',
    "src/tally/report.py": "from tally.core import total\n\nX = total\n",
    "src/tally/zebra.py": "",
}


@pytest.fixture
def survey(repo, run, monkeypatch):
    """An app that existed, with its recipe recorded and no part in the bones."""
    for path, text in APP.items():
        write(repo, path, text)
    gitops.commit(repo, list(APP), "the app as it was")
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))  # its commands need no network
    assert run("init")[0] == 0
    assert run("add", "pylang", "--adopt", "--param", "package=tally")[0] == 0
    write(repo, BONES, "")
    return repo


def test_before_any_part_is_described_each_code_is_one_line_with_its_count(run, survey):
    code, out, _ = run("check")
    assert code == 1
    assert "  undeclared-module: 4 parts in the code are not declared yet\n" in out
    assert "  import-not-allowed: 3 imports between parts are not allowed yet\n" in out
    assert out.count("undeclared-module") == 1 and out.count("import-not-allowed") == 1
    found = json.loads(run("check", "--json")[1])["findings"]
    assert [f["code"] for f in found].count("undeclared-module") == 4
    out = run("map")[1]
    assert "  - undeclared-module: 4 parts in the code are not declared yet\n" in out
    assert out.count("import-not-allowed") == 1
    # a draft: every part declared, none described
    names = ("cli", "core", "report", "zebra")
    draft = "".join(f'[parts.{n}]\npurpose = ""\nuses = []\n\n' for n in names)
    draft = draft.replace("uses = []", 'uses = ["core", "report"]', 1)
    write(survey, BONES, draft)
    out = run("check")[1]
    assert "  bones-invalid: 4 parts have no purpose yet\n" in out
    assert out.count("bones-invalid") == 1 and out.startswith("fail (")
    assert "- bones-invalid: 4 parts have no purpose yet\n" in run("map")[1]
    found = json.loads(run("check", "--json")[1])["findings"]
    assert "cli: purpose" in [f["subject"] for f in found if f["code"] == "bones-invalid"]
    # one part described: every case is its own line again
    write(survey, BONES, '[parts.core]\npurpose = "Adds up"\n')
    out = run("check")[1]
    assert out.count("undeclared-module: ") == 3 and "not declared yet" not in out


def test_the_first_map_says_who_imports_whom(run, survey):
    out = run("map")[1]
    assert ("Who imports whom\n  cli      → core, report\n  report   → core\nShapes\n") in out
    data = json.loads(run("map", "--json")[1])
    assert {m["name"]: m["imports"] for m in data["modules"]}["cli"] == ["core", "report"]
    # bones order first, then by name; a draft with empty purposes is still a first survey
    draft = '[parts.report]\npurpose = ""\nuses = ["core"]\n\n[parts.cli]\npurpose = ""\n'
    write(survey, BONES, draft)
    assert "Who imports whom\n  report   → core\n  cli      → core, report\n" in run("map")[1]
    write(survey, BONES, draft.replace('purpose = ""\nuses', 'purpose = "Prints"\nuses'))
    assert "Who imports whom" not in run("map")[1]


MANY = "".join(
    f'\n[parts.part{i}]\npurpose = "Part {i}"\ntest = "tests/seams/test_store.py"\n'
    for i in range(40)
)
MAIL = '\n[parts.mail]\noutside = true\npurpose = "Sends mail"\ntest = "tests/test_mail.py"\n'


def test_a_long_dry_run_is_a_summary_and_all_shows_every_line(run, todo_project):
    root = todo_project.root
    used = [*(f"part{i}" for i in range(40)), "mail"]
    append(root, BONES, f'uses = {json.dumps(used)}\nkeeps = {{ tasks = "a file" }}\n')
    append(root, BONES, MANY + MAIL)
    append(root, BONES, '\n[uses.add]\nstory = "I add."\n')
    write(root, "tests/uses/test_add.py", "def test_add():\n    pass\n")
    append(root, BONES, '\n[[misfit]]\nkind = "serves-no-use"\nabout = "mail"\nwhy = "later"\n')
    code, out, _ = run("agree", "--dry-run")
    lines = out.splitlines()
    assert code == 1 and lines[0] == "fail (1)"
    assert lines[1].startswith("  seam-no-test: ") and lines[2] == ""
    assert lines[3] == (
        "41 new parts, 1 new outside service, 1 new stored data, 1 new use case, "
        "1 accepted warning, 41 connections, and 6 other lines"
    )
    assert lines[4] == "`seamful agree --dry-run --all` shows every line."
    assert lines[5].startswith("This change:  +41 parts")
    assert lines[-1] == "Cannot be agreed until the failure above is fixed."
    assert "New part: part3." not in out and "warn (" not in out
    code, out, _ = run("agree", "--dry-run", "--all")
    assert "New part: part3. Part 3." in out and "shows every line" not in out
    assert len(json.loads(run("agree", "--dry-run", "--json")[1])["changes"]) > 40
    code, _, err = run("agree", "label", "--all")
    assert code == 1 and "--all goes with --dry-run" in err


def test_a_dry_run_never_prints_warnings(run, todo_project):
    root = todo_project.root
    append(root, BONES, '\n[uses.half]\nstory = "Half"\nsteps = ["a"]\n')
    write(root, "tests/uses/test_half.py", "def test_half():\n    pass\n")
    code, out, _ = run("agree", "--dry-run")
    assert code == 0 and "warn" not in out and "use-half-described" not in out
    (root / "tests/seams/test_store.py").unlink()
    code, out, _ = run("agree", "--dry-run")
    assert code == 1 and out.startswith("fail (1)\n  seam-no-test: ")
    assert "warn" not in out and "use-half-described" not in out
    found = json.loads(run("agree", "--dry-run", "--json")[1])["findings"]
    assert "warn" in {f["severity"] for f in found}


def _command(project, name: str, command: list[str]) -> None:
    document = tomlkit.parse(project.manifest_path.read_text())
    document["instance"][0]["commands"][name] = command
    project.manifest_path.write_text(tomlkit.dumps(document))


def test_a_check_says_what_ran_and_how_it_went(run, todo_project):
    assert run("agree", "store")[0] == 0
    passing = "print('..')\nprint('347 passed, 1 deselected in 42.91s')"
    _command(todo_project, "test", ["python", "-c", passing])
    _command(todo_project, "lint", ["python", "-c", "print('All checks passed!')"])
    _command(todo_project, "format", ["python", "-c", "print('ok')"])
    code, out, _ = run("check")
    assert code == 0
    start = "Checked: structure, shapes, "
    assert out.splitlines()[-1] == f"{start}lint passed, format passed, tests passed (347)."
    data = json.loads(run("check", "--json")[1])
    ran = ["structure", "shapes", "lint passed", "format passed", "tests passed (347)"]
    assert data["ran"] == ran
    _command(todo_project, "test", ["python", "-c", "print('ok')"])
    assert run("check")[1].splitlines()[-1] == f"{start}lint passed, format passed, tests passed."
    # a check that fails says so too, with the count the command printed when it printed one
    _command(todo_project, "lint", ["python", "-c", "raise SystemExit(1)"])
    _command(todo_project, "format", ["python", "-c", "raise SystemExit(1)"])
    code, out, _ = run("check")
    assert code == 1
    assert out.splitlines()[-1] == f"{start}lint failed, format failed, tests passed."
    failing = "print('Found 58 errors.')\nraise SystemExit(1)"
    _command(todo_project, "lint", ["python", "-c", failing])
    failing = "print('3 failed, 344 passed in 1.02s')\nraise SystemExit(1)"
    _command(todo_project, "test", ["python", "-c", failing])
    last = run("check")[1].splitlines()[-1]
    assert last == f"{start}lint failed (58), format failed, tests failed (3)."
    _command(todo_project, "test", ["no-such-command-of-seamful"])
    assert run("check")[1].splitlines()[-1].endswith(", tests not run.")


def test_init_and_add_say_what_they_committed(repo, run, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    code, out, _ = run("init")
    assert out.splitlines()[-1] == "Committed: chore: seamful init"
    code, out, _ = run("add", "pylang", "pystore", "--param", "package=todo")
    assert out.splitlines()[-2:] == [
        "Committed: scaffold: add pylang@project",
        "Committed: scaffold: add pystore@project",
    ]
    assert gitops.git(repo, "log", "--format=%s").splitlines() == [
        "scaffold: add pystore@project",
        "scaffold: add pylang@project",
        "chore: seamful init",
    ]
    data = json.loads(run("add", "pycli", "--json")[1])
    assert data["committed"] == ["scaffold: add pycli@project"]


def test_help_describes_each_subcommand(capsys, tmp_path):
    with pytest.raises(SystemExit):
        main(["--help"])
    said = capsys.readouterr().out
    for name in ("init", "add", "recipes", "agree", "check", "map", "view"):
        line = next(line for line in said.splitlines() if line.strip().startswith(name + " "))
        assert len(line.split()) > 3, line
    assert invoke(tmp_path, "nope")[0] != 0


def test_a_long_where_of_stored_data_is_cut():
    data = _overview(True)
    long = "the SQLite file under the data folder of the user, " * 4
    entry = data["data"][0]
    entry["stored_in"] = long.strip()
    shown, text = mapview.data_view(data)
    lines = text.splitlines()
    assert sum(line.endswith(long[:59] + "…") for line in lines) == 1
    assert entry in shown["data"] and long.strip() in mapview.card(data, entry["owner"])[1]


@pytest.mark.parametrize(
    "purpose, shown",
    [
        ("Keeps the tasks", "keeps the tasks"),
        ("TodoService and its helpers", "TodoService and its helpers"),
        ("OpenRouter calls", "OpenRouter calls"),
        ("SQLite storage", "SQLite storage"),
        ("Typer, Rich and Click wiring", "Typer, Rich and Click wiring"),
        ("Products, prices and stock", "products, prices and stock"),
        ("A", "A"),
    ],
)
def test_a_name_at_the_start_keeps_its_capital(purpose, shown):
    assert mapview.cut(purpose) == shown


def test_the_lint_summary_is_the_line_that_counts_the_errors(run, todo_project):
    script = (
        "for i in range(1, 41): print('line', i)\nprint('Found 40 errors.')\n"
        "print('[*] 12 fixable with the `--fix` option.')\nraise SystemExit(1)"
    )
    _command(todo_project, "lint", ["python", "-c", script])
    found = json.loads(run("check", "--json")[1])["findings"]
    (lint,) = [f for f in found if f["code"] == "check-failed"]
    assert lint["message"].splitlines()[-2:] == ["…", "Found 40 errors."]


def test_where_stored_data_is_kept_is_said_as_written(run, todo_project):
    root = todo_project.root
    append(root, BONES, 'keeps = { tasks = "a file" }\n')
    assert run("agree", "tasks")[0] == 0
    text = (root / BONES).read_text()
    write(root, BONES, text.replace('"a file"', '"in memory, per run"'))
    out = run("agree", "--dry-run")[1]
    assert "Stored data tasks is now kept: in memory, per run." in out
    assert "stored in in" not in out
