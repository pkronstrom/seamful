"""Output that an adoption stumbled over: what a failed lint shows, the format check, recipes
outside a project, a missing parameter, the map of code with no agreed parts, wide cells."""

import json

import tomlkit
from conftest import BONES, FIX, append, invoke, write

from seamful import gitops, nextstep
from seamful.appmap import Finding
from seamful.cli import main


def _command(project, name: str, command: list[str]) -> None:
    document = tomlkit.parse(project.manifest_path.read_text())
    document["instance"][0]["commands"][name] = command
    project.manifest_path.write_text(tomlkit.dumps(document))


def _findings(run, code: str) -> list[dict]:
    return [f for f in json.loads(run("check", "--json")[1])["findings"] if f["code"] == code]


def test_a_failed_lint_shows_where_it_starts_and_its_summary(run, todo_project):
    script = (
        "for i in range(1, 41): print('line', i)\nprint('Found 40 errors.')\nraise SystemExit(1)"
    )
    _command(todo_project, "lint", ["python", "-c", script])
    (found,) = _findings(run, "check-failed")
    assert found["severity"] == "fail"
    assert found["message"] == "pylang@project lint: " + "\n".join(
        [*(f"line {i}" for i in range(1, 13)), "…", "Found 40 errors."]
    )
    short = (
        "import sys\nprint('one')\nprint('All bad.')\n"
        "print('Installed 3 packages', file=sys.stderr)\nraise SystemExit(1)"
    )
    _command(todo_project, "lint", ["python", "-c", short])
    assert _findings(run, "check-failed")[0]["message"] == "pylang@project lint: one\nAll bad."
    only_errors = "import sys\nprint('no such rule', file=sys.stderr)\nraise SystemExit(2)"
    _command(todo_project, "lint", ["python", "-c", only_errors])
    assert _findings(run, "check-failed")[0]["message"] == "pylang@project lint: no such rule"


def test_check_runs_the_format_command_as_a_warning(run, todo_project):
    assert run("agree", "store")[0] == 0
    _command(todo_project, "format", ["python", "-c", "print('ok')"])
    assert _findings(run, "check-failed") == []
    _command(todo_project, "format", ["python", "-c", "print('Would reformat: a.py')\nexit(1)"])
    code, out, _ = run("check", "--json")
    (found,) = [f for f in json.loads(out)["findings"] if f["code"] == "check-failed"]
    assert code == 0 and found["severity"] == "warn"
    assert found["message"] == "pylang@project format: Would reformat: a.py"
    _command(todo_project, "format", ["no-such-binary"])
    (found,) = _findings(run, "check-failed")
    assert found["severity"] == "warn" and "cannot run `no-such-binary`" in found["message"]
    # the map runs no command
    assert "check-failed" not in {
        f["code"] for f in json.loads(run("map", "--json")[1])["findings"]
    }


def test_recipes_lists_outside_a_project(tmp_path, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    code, out, err = invoke(tmp_path, "recipes", "--json")
    assert code == 0 and err == ""
    listed = {r["name"]: r["source"] for r in json.loads(out)["recipes"]}
    assert listed["python"] == "bank" and listed["pylang"] == "path"
    assert "local" not in listed.values()


def test_a_missing_param_says_what_it_is_and_where_the_guide_is(run, project, monkeypatch):
    code, _, err = run("add", "python", "sqlite", "--param", "package=todo", "--dry-run")
    assert code == 1
    assert err == (
        "error: sqlite needs --param module=<value>: the part that owns the database, as "
        "named in the bones. `seamful recipes sqlite` prints its guide.\n"
    )
    code, _, err = run("add", "python", "--dry-run")
    assert err == "error: python needs --param package=<value>: the import name of the package.\n"
    code, out, _ = run("recipes", "sqlite")
    lines = out.splitlines()
    assert code == 0 and lines[0].startswith("sqlite   ")
    assert lines[1] == (
        "  --param module=<value>: the part that owns the database, as named in the bones"
    )
    assert lines[3] == "# SQLite"
    assert run("recipes", "python")[1].splitlines()[-1] == "It has no guide."


ADOPTED = {
    "pyproject.toml": '[project]\nname = "tally"\nversion = "0"\ndependencies = []\n',
    "src/tally/__init__.py": "",
    "src/tally/core.py": 'def total() -> int:\n    """Add up."""\n    return 1\n',
}


def test_the_map_of_code_with_no_agreed_parts(run, repo):
    for path, text in ADOPTED.items():
        write(repo, path, text)
    invoke(repo, "init")
    from seamful import gitops

    gitops.commit(repo, list(ADOPTED), "the app as it was")
    assert run("add", "python", "--adopt", "--param", "package=tally")[0] == 0
    out = run("map")[1]
    assert "\nFindings (lint, format and tests not run; seamful check runs them)\n" in out
    assert (
        "Next (planning)\n"
        "  The parts in .seamful/bones.toml are a draft from the code: give each its purpose "
        'and check its uses, then run `seamful agree "<label>"`. '
        "For an app that already existed, follow the skill's adopting chapter.\n"
    ) in out
    assert out.splitlines()[-1].startswith("The app now:  1 part  0 connections")
    write(repo, BONES, "")
    assert (
        "  Describe the parts in .seamful/bones.toml as they are, then run "
        '`seamful agree "<label>"`. '
        "For an app that already existed, follow the skill's adopting chapter.\n"
    ) in (out := run("map")[1])
    assert out.splitlines()[-1].startswith("The app now:  0 agreed parts  0 connections")
    write(repo, BONES, '[parts.core]\npurpose = "Adds up"\n')
    out = run("map")[1]
    assert out.splitlines()[-1].startswith("The app now:  1 part  0 connections")
    assert "Nothing is agreed yet. Run `seamful agree --dry-run`" in out


def test_a_project_with_no_code_and_no_parts_is_told_to_describe_them(run, project, monkeypatch):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    run("add", "pylang", "--param", "package=todo")
    out = run("map")[1]
    assert "Describe the parts in .seamful/bones.toml, write the stubs" in out
    assert out.splitlines()[-1].startswith("The app now:  0 parts")


def test_a_dry_run_with_only_failing_findings(run, todo_project):
    assert run("agree", "store")[0] == 0
    (todo_project.root / "tests/seams/test_store.py").unlink()
    code, out, _ = run("agree", "--dry-run")
    assert code == 1
    assert out.startswith("fail (1)\n  seam-no-test: ")
    assert out.endswith("\n\nCannot be agreed until the failure above is fixed.\n")


def test_agree_help_says_it_commits_everything(capsys):
    try:
        main(["agree", "--help"])
    except SystemExit:
        pass
    assert "and nothing outside it" in " ".join(capsys.readouterr().out.split())


def test_init_points_at_the_product_file_only_when_present(run, repo):
    assert run("init")[0] == 0
    agents = (repo / "AGENTS.md").read_text()
    assert (
        "- What this is for, and what it must not become: `PRODUCT.md` (when present)\n" in agents
    )


def test_map_lists_every_warning_it_finds_and_no_empty_heading(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/store.py", "def add_task(title: str) -> int:\n    return 1\n")
    write(root, "scripts/job.py", "x = 1\n")
    gitops.git(root, "add", "scripts")
    assert run("agree", "store")[0] == 0
    out = run("map")[1].splitlines()
    warned = json.loads(run("check", "--json")[1])["findings"]
    warned = [f for f in warned if f["severity"] == "warn" and f["code"] != "check-failed"]
    at, end = (
        out.index("Worth a look"),
        next(i for i, line in enumerate(out) if line[:6] == "Next ("),
    )
    # the same warnings as `check`, which also runs the format check; one line each
    assert len(out[at + 1 : end]) == len(warned) == 2
    assert f"  0 fail, {len(warned)} warn, 0 pending" in out
    assert {line.split(":")[0] for line in out[at + 1 : end]} == {
        "  - missing-description",
        "  - code-outside",
    }
    write(
        root,
        "src/todo/store.py",
        'def add_task(title: str) -> int:\n    """Add."""\n    return 1\n',
    )
    (root / "scripts/job.py").unlink()
    assert "Worth a look" not in run("map")[1]


def test_map_counts_the_missing_descriptions_on_one_line(run, todo_project):
    root = todo_project.root
    write(root, "src/todo/store.py", "def add_task(title: str) -> int:\n    return 1\n")
    write(root, "src/todo/__main__.py", "def main():\n    pass\n\n\ndef more():\n    pass\n")
    assert run("agree", "store")[0] == 0
    out = run("map")[1]
    assert out.count("missing-description") == 1
    assert (
        "  - missing-description: 3 with no docstring, in (root), store; "
        "`seamful check` lists each\n"
    ) in out
    assert run("check")[1].count("missing-description: ") == 3


def test_the_first_line_of_a_finding_ends_with_no_colon(run, todo_project):
    assert run("agree", "store")[0] == 0
    append(todo_project.root, BONES, "# a thought\n")
    out = run("map")[1]
    assert "  - bones-changed: .seamful/bones.toml: differs from the agreed bones\n" in out
    assert "differs from the agreed bones:\n    + # a thought" in run("check")[1]


def test_next_says_nothing_is_outstanding_only_with_no_failure(todo_project):
    failing = Finding("check-failed", "fail", "pylang@project lint: Found 3 errors.")
    step = nextstep.next_step(todo_project, [failing], 0, lambda: False)["step"]
    assert step == "Fix the failing checks: check-failed."
