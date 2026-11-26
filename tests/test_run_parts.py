"""Parts whose code lives outside the package (run, not imported), and Python files that
belong to no part."""

import json

from conftest import BONES, INTERFACES, append, write

from seamful import bones, check, gitops, manifest
from seamful.extract import extract

JOBS = """
[parts.jobs]
purpose = "Loads tasks from a file, by hand"
path = "scripts"
"""
LOAD = """import yaml
from todo.store import add_task

from . import helpers
from .helpers import clean


def load(path: str) -> int:
    return add_task(clean(yaml.safe_load(path)))


def _private() -> None:
    raise NotImplementedError
"""
HELPERS = "def clean(text):\n    return text.strip()\n\n\ndef spare():\n    return 1\n"


def _with_jobs(root, uses: bool = True) -> None:
    append(root, BONES, JOBS + ('uses = ["store"]\n' if uses else ""))
    write(root, "scripts/load.py", LOAD)
    write(root, "scripts/deep/helpers.py", HELPERS)


def _found(project) -> list[tuple[str, str, str]]:
    return [
        (f.code, f.severity, f.message) for f in check.run_checks(project, commands=False).findings
    ]


def _codes(project) -> set[str]:
    return {code for code, _, _ in _found(project)}


def test_a_path_is_parsed_and_checked(todo_project):
    root = todo_project.root
    parsed = bones.parse(JOBS)
    assert parsed.parts["jobs"].path == "scripts"
    layout = manifest.load(todo_project).layout()
    assert bones.findings(parsed, layout) == []

    def problems(text: str) -> list[str]:
        return [f.message for f in bones.findings(bones.parse(text), layout)]

    assert problems(JOBS.replace('"scripts"', '"src/todo/jobs"')) == [
        "part jobs: path src/todo/jobs is inside the package folder src/todo"
    ]
    assert problems(JOBS.replace('"scripts"', '"src"')) == [
        "part jobs: path src holds the package folder src/todo"
    ]
    assert problems(JOBS.replace('"scripts"', '"../elsewhere"')) == [
        "part jobs: path ../elsewhere is not a path inside the project"
    ]
    assert problems(JOBS + '\n[parts.web]\npurpose = "Pages"\nuses = ["jobs"]\n') == [
        "part web: uses names jobs, which is run, not imported"
    ]
    assert problems(JOBS + "outside = true\n") == [
        "part jobs is outside the app; it cannot have a path"
    ]
    two = JOBS + '\n[parts.more]\npurpose = "More"\npath = "scripts/deep"\n'
    assert problems(two) == ["parts jobs and more have paths that overlap: scripts, scripts/deep"]
    assert root.is_dir()


def test_a_run_part_has_no_interface_and_imports_the_parts_it_names(todo_project):
    root = todo_project.root
    _with_jobs(root)
    jobs = extract(root, manifest.load(todo_project)).module("jobs")
    assert jobs.run is True and jobs.path == "scripts"
    assert jobs.symbols == () and jobs.imports == ("store",)
    assert jobs.functions == 3  # load, clean, spare; not the private one
    codes = _codes(todo_project)
    assert not codes & {
        "missing-description",
        "import-not-allowed",
        "unused-part",
        "unused-export",
        "module-missing",
        "undeclared-module",
        "code-outside",
    }


def test_a_run_part_needs_uses_like_any_part(todo_project):
    _with_jobs(todo_project.root, uses=False)
    assert (
        "import-not-allowed",
        "fail",
        "jobs imports store, and jobs' uses does not name store (scripts/load.py:2)",
    ) in _found(todo_project)


def test_a_run_part_is_a_user_of_what_it_imports(todo_project):
    root = todo_project.root
    _with_jobs(root)
    write(root, "src/todo/__main__.py", "")
    write(root, "tests/seams/test_store.py", "def test_x():\n    pass\n")
    assert "unused-export" not in _codes(todo_project)
    write(root, "scripts/load.py", "import todo.store\n")
    assert "unused-export" in _codes(todo_project)


def test_a_run_part_reaching_into_private_names_is_warned(todo_project):
    root = todo_project.root
    _with_jobs(root)
    append(root, "src/todo/store.py", "\n_DB = {}\n")
    append(root, "scripts/load.py", "\nfrom todo.store import _DB\nfrom .helpers import _x\n")
    reaches = [m for c, _, m in _found(todo_project) if c == "private-reach"]
    assert reaches == [
        "jobs reaches into store's private names 1 time: _DB (first at scripts/load.py:15)"
    ]


def test_a_path_that_does_not_exist_is_a_missing_part(run, todo_project):
    root = todo_project.root
    append(root, BONES, JOBS)
    assert ("module-missing", "fail", "jobs is declared at scripts, which does not exist") in (
        _found(todo_project)
    )
    code, out, _ = run("agree", "jobs", "--json")
    assert code == 1 and not (root / "scripts").exists()
    assert not (root / "src/todo/jobs.py").exists()
    assert "module-missing" in {f["code"] for f in json.loads(out)["findings"]}


def test_agree_records_no_interface_for_a_run_part(run, todo_project):
    root = todo_project.root
    _with_jobs(root)
    out = run("agree", "--dry-run")[1]
    assert "New part: jobs. Loads tasks from a file, by hand.\n" in out
    assert "jobs is code at scripts, outside the package: run, not imported.\n" in out
    assert "Needs the person's yes" in out
    assert run("agree", "jobs")[0] == 0
    assert "[jobs]" not in (root / INTERFACES).read_text()
    assert "[store]" in (root / INTERFACES).read_text()
    assert run("check")[0] == 0


def _commit(root) -> None:
    gitops.git(root, "add", "-A")
    gitops.git(root, "commit", "-q", "-m", "wip")


def test_python_files_in_no_part_are_listed_and_warned(run, todo_project):
    root = todo_project.root
    _with_jobs(root)
    write(root, "nodes/a.py", "x = 1\n\ny = 2\n")
    write(root, "nodes/deep/b.py", "z = 3\n")
    write(root, "dags/c.py", "\n".join(f"v{i} = {i}" for i in range(1200)) + "\n")
    write(root, "conftest.py", "import os\n")
    write(root, "nodes/readme.txt", "not code\n")
    write(root, "tests/helpers/extra.py", "x = 1\n")
    _commit(root)
    write(root, "untracked/d.py", "x = 1\n")
    data = json.loads(run("map", "--json")[1])
    assert data["outside_code"] == [
        {"folder": "(top level)", "files": 1, "lines": 1, "paths": ["conftest.py"]},
        {"folder": "dags/", "files": 1, "lines": 1200, "paths": ["dags/c.py"]},
        {"folder": "nodes/", "files": 2, "lines": 3, "paths": ["nodes/a.py", "nodes/deep/b.py"]},
    ]
    warned = [f["message"] for f in data["findings"] if f["code"] == "code-outside"]
    assert warned == [
        "the top level holds 1 Python file (1 line) that belongs to no part",
        "dags/ holds 1 Python file (1,200 lines) that belongs to no part",
        "nodes/ holds 2 Python files (3 lines) that belong to no part",
    ]
    assert {f["severity"] for f in data["findings"] if f["code"] == "code-outside"} == {"warn"}
    out = run("map")[1]
    assert (
        "Code in no part\n"
        "  (top level)   1 file        1 line    conftest.py\n"
        "  dags/         1 file    1,200 lines   dags/c.py\n"
        "  nodes/        2 files       3 lines   nodes/a.py, nodes/deep/b.py\n"
        "Shapes\n"
    ) in out
    assert "code-outside" in {f["code"] for f in json.loads(run("check", "--json")[1])["findings"]}


def test_without_code_outside_map_has_no_such_block(run, todo_project):
    _commit(todo_project.root)
    assert "Code in no part" not in run("map")[1]
    assert json.loads(run("map", "--json")[1])["outside_code"] == []


def test_a_dependency_imported_only_outside_the_package_is_used(todo_project):
    root = todo_project.root
    text = (root / "pyproject.toml").read_text()
    write(
        root,
        "pyproject.toml",
        text.replace("dependencies = []", 'dependencies = ["requests", "rich"]'),
    )
    found = manifest.load(todo_project)
    write(root, "tools/load.py", "import requests\n")
    write(root, "tests/test_rich.py", "import rich\n")
    _commit(root)
    assert [m for c, _, m in _found(todo_project) if c == "unused-dependency"] == [
        "rich is a dependency that no source file imports (as rich)"
    ]
    assert found.layout()["tests"] == "tests"


def test_the_card_and_the_table_of_a_run_part(run, todo_project):
    root = todo_project.root
    _with_jobs(root)
    code, out, _ = run("map", "jobs")
    assert code == 0
    assert out == (
        "jobs\n"
        "Loads tasks from a file, by hand\n"
        "\n"
        "  BUILT WITH    plain code\n"
        "  WHERE         scripts\n"
        "  SIZE          12 lines, 80% of the app; largest file scripts/load.py (8)\n"
        "  RUN, NOT IMPORTED\n"
        "  NEEDS         store\n"
    )
    data = json.loads(run("map", "jobs", "--json")[1])
    assert data["run"] is True and data["offers"] == [] and data["path"] == "scripts"
    assert data["lines"] == 12
    table = run("map")[1]
    assert "  jobs    loads tasks from a file, by hand      12   80%\n" in table
    weight = json.loads(run("map", "--json")[1])["weight"]
    assert weight["lines"] == 29 and weight["parts"] == 2


def test_other_source_the_tool_does_not_read(run, todo_project):
    root = todo_project.root
    assert "Other source the tool does not read" not in run("map")[1]
    assert json.loads(run("map", "--json")[1])["unread_source"] == []
    write(root, "web/src/app.tsx", "export const a = 1\n\nexport const b = 2\n")
    write(root, "web/src/app.css", "a {\n}\n")
    write(root, "web/README.md", "not source\n")
    write(root, "run.sh", "#!/bin/sh\necho hi\n")
    write(root, "src/todo/schema.sql", "create table t (id integer);\n")
    write(root, "untracked/x.go", "package x\n")
    gitops.git(root, "add", "web", "run.sh", "src")
    data = json.loads(run("map", "--json")[1])
    assert data["unread_source"] == [
        {"folder": "(top level)", "files": 1, "lines": 2, "paths": ["run.sh"]},
        {"folder": "src/", "files": 1, "lines": 1, "paths": ["src/todo/schema.sql"]},
        {
            "folder": "web/",
            "files": 2,
            "lines": 4,
            "paths": ["web/src/app.css", "web/src/app.tsx"],
        },
    ]
    assert not [f for f in data["findings"] if "web" in f["message"]]
    assert (
        "Other source the tool does not read\n"
        "  (top level)   1 file    2 lines   run.sh\n"
        "  src/          1 file    1 line    src/todo/schema.sql\n"
        "  web/          2 files   4 lines   web/src/app.css, web/src/app.tsx\n"
    ) in run("map")[1]
    # a folder with more than three files is counted, not listed
    write(root, "web/a.js", "a\n")
    write(root, "web/b.js", "b\n")
    gitops.git(root, "add", "web")
    assert "  web/          4 files   6 lines\n" in run("map")[1]


RULED = JOBS + 'each = { uses = ["store"] }\n'
CRON = '\n[parts.cron]\noutside = true\npurpose = "Runs the jobs on a schedule"\nuses = ["jobs"]\n'


def _with_rule(root) -> None:
    append(root, BONES, RULED)
    write(root, "scripts/load.py", '"""Loads tasks."""\nfrom todo.store import add_task\n')
    write(root, "scripts/sync/main.py", '"""Syncs."""\nimport todo.store\n\n\ndef go(): ...\n')
    write(root, "scripts/sync/run", "#!/bin/sh\n")
    write(root, "scripts/_lib/helpers.py", HELPERS)
    write(root, "scripts/notes.txt", "notes\n")


def test_a_part_at_a_path_may_have_a_rule(run, todo_project):
    root = todo_project.root
    _with_rule(root)
    found = extract(root, manifest.load(todo_project))
    parts = {m.name: (m.path, m.run, m.functions) for m in found.modules if "jobs" in m.name}
    # every folder and source file directly under the path is a member; the rest is its own
    assert parts == {
        "jobs": ("scripts", True, 2),
        "jobs/load": ("scripts/load.py", True, 0),
        "jobs/sync": ("scripts/sync", True, 1),
    }
    assert found.part_of("scripts/sync/main.py") == "jobs/sync"
    # a folder with no `__init__.py` says what it is for in the one file directly in it
    assert [found.module(name).doc for name in ("jobs/load", "jobs/sync")] == [
        "Loads tasks.",
        "Syncs.",
    ]
    assert found.part_of("scripts/_lib/helpers.py") == "jobs"
    assert not _codes(todo_project) & {
        "bones-invalid",
        "import-not-allowed",
        "unused-part",
        "module-missing",
        "undeclared-module",
        "code-outside",
    }
    # a member may use what the rule names, and what its own entry adds
    write(root, "src/todo/extra.py", '"""Extra."""\n')
    write(root, "src/todo/__main__.py", "from todo import extra\n")
    append(root, BONES, '\n[parts.extra]\npurpose = "Extra"\n')
    append(root, "scripts/load.py", "from todo import extra\n")
    assert (
        "import-not-allowed",
        "fail",
        "jobs/load imports extra, and the rule of jobs does not name extra (scripts/load.py:3)",
    ) in _found(todo_project)
    # one entry may be about the members, as for any group
    wild = '\n[[misfit]]\nkind = "import-not-allowed"\nabout = "jobs/* -> extra"\nwhy = "soon"\n'
    append(root, BONES, wild)
    assert "import-not-allowed" not in _codes(todo_project)
    (misfit,) = json.loads(run("check", "--json")[1])["misfits"]
    assert (misfit["about"], misfit["parts"]) == ("jobs/* -> extra", ["jobs/load"])
    (root / BONES).write_text((root / BONES).read_text().replace(wild, ""))
    append(root, BONES, '\n[parts."jobs/load"]\nuses = ["extra"]\n')
    assert "import-not-allowed" not in _codes(todo_project)


def test_what_a_rule_at_a_path_may_not_say(todo_project):
    layout = manifest.load(todo_project).layout()

    def problems(text: str) -> list[str]:
        store = '[parts.store]\npurpose = "Stores"\n'
        return [f.message for f in bones.findings(bones.parse(store + text), layout)]

    assert problems(RULED.replace("}", ', loaded_by = "jobs" }')) == [
        "part jobs: its members are run, not imported; its rule cannot have loaded_by"
    ]
    web = '\n[parts.web]\npurpose = "Pages"\nuses = ["jobs/load"]\n'
    member = '\n[parts."jobs/load"]\npurpose = "Loads"\n'
    assert problems(RULED + member + web) == [
        "part web: uses names jobs/load, which is run, not imported"
    ]


def test_an_outside_part_may_run_a_part_at_a_path(run, todo_project):
    root = todo_project.root
    layout = manifest.load(todo_project).layout()
    assert [f.message for f in bones.findings(bones.parse(JOBS + CRON), layout)] == []
    _with_rule(root)
    use = '\n[uses.nightly]\nstory = "The jobs run at night."\ntrigger = "the schedule"\n'
    append(root, BONES, CRON + use + 'through = ["cron"]\ntest = "tests/seams/test_store.py"\n')
    write(root, "tests/seams/test_store.py", "def test_x():\n    pass\n")
    found = [f for f in check.run_checks(todo_project, commands=False).findings]
    idle = [f.subject for f in found if f.code == "serves-no-use"]
    # what it runs serves the use case it serves, and so does what that imports
    assert not {"jobs", "jobs/load", "jobs/sync", "store", "cron"} & set(idle)
    assert "bones-invalid" not in {f.code for f in found}
    # its card says what it runs, and a member's that it is run
    cron = run("map", "cron")[1]
    assert "  WHERE         outside the app\n  RUNS          jobs\n" in cron and "CALLS" not in cron
    sync = run("map", "jobs/sync")[1]
    assert "  RUN, NOT IMPORTED\n" in sync and "  USED BY       cron (outside)\n" in sync
    assert "  USED BY       cron (outside)\n" in run("map", "jobs")[1]


def test_an_agreed_member_at_a_path_is_not_new(run, todo_project):
    root = todo_project.root
    assert run("agree", "the start")[0] == 0
    _with_rule(root)
    append(root, BONES, CRON)
    assert "+   load" in run("agree", "--dry-run")[1]
    assert run("agree", "jobs have a rule")[0] == 0
    assert "Where it fits" not in run("agree", "--dry-run")[1]
    write(root, "scripts/more.py", '"""More."""\n')
    shown = run("agree", "--dry-run")[1]
    assert "+   more" in shown and "+   load" not in shown
