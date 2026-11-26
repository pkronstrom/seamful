import hashlib
import json
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

from seamful import bones, gitops, manifest
from seamful.bones import PartSpec
from seamful.cli import main
from seamful.project import BONES, Project

FIX = Path(__file__).parent / "fixtures" / "recipes"
_SET = '[[scaffold]]\nop = "set"\nfile = "pyproject.toml"\nkey = "{key}"\nvalue = "{value}"\n'


@pytest.fixture(autouse=True)
def _fixture_recipes(monkeypatch, project):
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))


def _log(repo):
    return gitops.git(repo, "log", "--format=%s").splitlines()


def _recipe(base: Path, name: str, body: str, files: dict[str, str] | None = None) -> None:
    folder = base / name
    folder.mkdir(parents=True)
    (folder / "recipe.toml").write_text(f'name = "{name}"\nrole = "capability"\n{body}')
    for relative, text in (files or {}).items():
        (folder / relative).parent.mkdir(parents=True, exist_ok=True)
        (folder / relative).write_text(text)


def test_add_scaffolds_in_dependency_order(run, repo):
    code, out, _ = run("add", "pycli", "pylang", "--param", "package=todo", "--json")
    assert code == 0
    assert json.loads(out)["added"] == ["pylang@project", "pycli@project"]
    subjects = _log(repo)
    assert subjects[:2] == ["scaffold: add pycli@project", "scaffold: add pylang@project"]
    # the first agree writes the shape files; add records none
    assert not (repo / ".seamful/shapes").exists()
    assert not (repo / "shapes").exists()
    assert (repo / "src/todo/__main__.py").exists()
    scripts = tomllib.loads((repo / "pyproject.toml").read_text())["project"]["scripts"]
    assert scripts["todo"] == "todo.__main__:main"
    assert gitops.is_clean(repo)


def test_scaffolded_project_tests_pass(run, repo):
    run("add", "pylang", "pycli", "--param", "package=todo")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"],
        cwd=repo,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stdout


def test_manifest_records_what_was_written(run, project):
    run("add", "pylang", "pycli", "--param", "package=todo")
    m = manifest.load(project)
    assert [i.id for i in m.instances] == ["pylang@project", "pycli@project"]
    pylang, pycli = m.instances
    assert pycli.keys == [{"file": "pyproject.toml", "key": "project.scripts.todo"}]
    assert pycli.bound == {"pylang": "pylang@project"}
    assert pycli.params == {"package": "todo"}
    assert pylang.layout["module_root"] == "src/todo"
    assert pylang.commands == {"test": ["python", "-m", "pytest", "-q"]}
    assert pylang.shapes == [
        {
            "name": "interfaces",
            "file": "interfaces.txt",
            "produce": "builtin:python-interfaces",
        }
    ]
    assert pycli.commands == {} and pycli.layout == {} and pycli.shapes == []
    assert pylang.digest.startswith("sha256:") and pylang.source == "path"
    assert {f["path"] for f in pycli.files} == {"src/todo/__main__.py", "tests/test_entry.py"}
    assert "pyproject.toml" in {f["path"] for f in pylang.files}
    # pyproject.toml is later edited by pycli's `set`; every other file is untouched.
    for entry in pylang.files + pycli.files:
        if entry["path"] != "pyproject.toml":
            data = (project.root / entry["path"]).read_bytes()
            assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    for name in ("pylang", "pycli"):
        assert (project.snapshots_dir / name / "recipe.toml.snap").is_file()
    # no file of a snapshot keeps a name a linter, a formatter or a test run would pick up
    kept = [p for p in project.snapshots_dir.rglob("*") if p.is_file()]
    assert kept and all(p.suffix == ".snap" for p in kept)
    template = project.snapshots_dir / "pycli/templates/tests/test_entry.py.snap"
    assert template.read_text() == (FIX / "pycli/templates/tests/test_entry.py").read_text()


def test_add_drafts_suggestions_into_the_bones(run, repo):
    assert run("add", "pylang", "pystore", "--param", "package=todo")[0] == 0
    drafted = bones.load(Project(repo))
    assert drafted.parts["store"] == PartSpec("store", "Keeps the tasks")
    assert bones.findings(drafted) == []
    assert _log(repo)[0] == "scaffold: add pystore@project"
    changed = gitops.git(repo, "show", "--name-only", "--format=", "HEAD").splitlines()
    assert ".seamful/bones.toml" in changed
    assert gitops.is_clean(repo)


def test_a_fresh_scaffold_is_not_agreed_yet_and_nothing_else(run, repo):
    run("add", "pylang", "pycli", "--param", "package=todo")
    code, out, _ = run("check", "--json")
    found = [(f["code"], f["path"], f["message"]) for f in json.loads(out)["findings"]]
    assert code == 1 and found == [
        ("bones-changed", ".seamful/bones.toml", "not agreed yet"),
        ("shape-changed", ".seamful/shapes/interfaces.txt", "not agreed yet"),
    ]


def test_add_without_suggestions_leaves_the_bones_alone(run, repo):
    assert run("add", "pylang", "--param", "package=todo")[0] == 0
    assert (repo / ".seamful/bones.toml").read_text() == bones.HEADER
    changed = gitops.git(repo, "show", "--name-only", "--format=", "HEAD").splitlines()
    assert ".seamful/bones.toml" not in changed


def test_dry_run_writes_nothing(run, repo):
    before = _log(repo)
    code, out, _ = run("add", "pylang", "pycli", "--param", "package=todo", "--dry-run")
    assert code == 0
    assert "pylang@project" in out and "src/todo/__main__.py" in out
    assert "pyproject.toml:project.scripts.todo" in out
    assert _log(repo) == before and not (repo / "src").exists()
    assert gitops.is_clean(repo)


@pytest.mark.parametrize(
    "args, message",
    [
        (["add", "nope"], "no recipe named 'nope'"),
        (["add", "pycli", "--param", "package=todo"], "pycli needs 'pylang'"),
        (["add", "pylang"], "pylang needs --param package="),
        (["add", "pylang", "--param", "package"], "name=value"),
    ],
)
def test_plan_errors_write_nothing(run, repo, args, message):
    before = _log(repo)
    code, _, err = run(*args)
    assert code == 1 and message in err
    assert _log(repo) == before and gitops.is_clean(repo)


def test_dirty_tree_refused(run, repo):
    (repo / "stray.txt").write_text("x")
    code, _, err = run("add", "pylang", "--param", "package=todo")
    assert code == 1 and "working tree is not clean" in err
    assert not (repo / "src").exists()


def test_existing_file_refused(run, repo):
    (repo / "pyproject.toml").write_text("[project]\n")
    gitops.commit(repo, ["pyproject.toml"], "mine")
    code, _, err = run("add", "pylang", "--param", "package=todo")
    assert code == 1 and "pyproject.toml" in err
    assert not (repo / "src").exists() and not (repo / ".gitignore").exists()
    assert _log(repo)[0] == "mine" and gitops.is_clean(repo)


def test_conflicting_key_refused(run, repo, tmp_path, monkeypatch):
    _recipe(
        tmp_path,
        "setter",
        'needs = ["pylang"]\n' + _SET.format(key="project.name", value="other"),
    )
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", os.pathsep.join([str(FIX), str(tmp_path)]))
    code, _, err = run("add", "pylang", "setter", "--param", "package=todo")
    assert code == 1 and "project.name" in err
    assert not (repo / "src").exists()


def test_key_under_an_owned_key_refused(run, repo, tmp_path, monkeypatch):
    _recipe(
        tmp_path,
        "nested",
        'needs = ["pycli"]\n' + _SET.format(key="project.scripts.todo.x", value="y"),
    )
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", os.pathsep.join([str(FIX), str(tmp_path)]))
    assert run("add", "pylang", "pycli", "--param", "package=todo")[0] == 0
    code, _, err = run("add", "nested")
    assert code == 1 and "project.scripts.todo" in err


def test_adding_twice_refused(run):
    assert run("add", "pylang", "--param", "package=todo")[0] == 0
    code, _, err = run("add", "pylang", "--param", "package=todo")
    assert code == 1 and "already added" in err


def test_later_add_binds_to_manifest_and_inherits_params(run, repo):
    assert run("add", "pylang", "--param", "package=todo")[0] == 0
    assert run("add", "pycli")[0] == 0
    assert (repo / "src/todo/__main__.py").exists()


def test_optional_need_that_nothing_provides_is_not_an_error(run, tmp_path, monkeypatch):
    _recipe(tmp_path, "relaxed", 'needs = ["pylang", "nothing?"]\n')
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", os.pathsep.join([str(FIX), str(tmp_path)]))
    code, out, _ = run("add", "pylang", "relaxed", "--param", "package=todo", "--json")
    assert code == 0 and json.loads(out)["added"] == ["pylang@project", "relaxed@project"]


def test_optional_need_binds_when_provided(run, project, tmp_path, monkeypatch):
    _recipe(tmp_path, "relaxed", 'needs = ["pylang?"]\n')
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", os.pathsep.join([str(FIX), str(tmp_path)]))
    assert run("add", "relaxed", "pylang", "--param", "package=todo")[0] == 0
    relaxed = manifest.load(project).instances[-1]
    assert relaxed.id == "relaxed@project" and relaxed.bound == {"pylang": "pylang@project"}


def test_required_need_that_nothing_provides_is_an_error(run, tmp_path, monkeypatch):
    _recipe(tmp_path, "strict", 'needs = ["nothing"]\n')
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(tmp_path))
    code, _, err = run("add", "strict")
    assert code == 1 and "strict needs 'nothing'" in err


def test_needs_cycle_refused(run, repo, tmp_path, monkeypatch):
    _recipe(tmp_path, "a", 'needs = ["b"]\n')
    _recipe(tmp_path, "b", 'needs = ["a"]\n')
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(tmp_path))
    before = _log(repo)
    code, _, err = run("add", "a", "b")
    assert code == 1 and "cycle" in err
    assert _log(repo) == before


def test_failed_step_is_undone(run, repo, project, tmp_path, monkeypatch):
    recipes = tmp_path / "recipes"
    _recipe(
        recipes,
        "needsuv",
        '[[scaffold]]\nop = "files"\nfrom = "templates/"\n'
        '[[scaffold]]\nop = "deps"\nadd = ["requests"]\n',
        {"templates/hello/world.txt": "hi\n"},
    )
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(recipes))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "git").symlink_to(shutil.which("git"))
    monkeypatch.setenv("PATH", str(bin_dir))
    before = _log(repo)
    code, _, err = run("add", "needsuv")
    assert code == 1 and "uv is required" in err
    assert not (repo / "hello").exists()
    assert not (project.snapshots_dir / "needsuv").exists()
    assert gitops.is_clean(repo) and _log(repo) == before
    assert manifest.load(project).instances == []


# ---------- adopting a project whose code already exists ----------

_EXISTING = {
    "pyproject.toml": '[project]\nname = "tally"\nversion = "0.1.0"\ndependencies = []\n',
    ".gitignore": "__pycache__/\n",
    "src/tally/core.py": 'def total(numbers: list[int]) -> int:\n    """Add them up."""\n'
    "    return sum(numbers)\n",
}


@pytest.fixture
def existing(repo):
    for relative, text in _EXISTING.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(text)
    gitops.commit(repo, list(_EXISTING), "the app as it was")
    return repo


def test_adopt_records_the_recipe_and_writes_no_scaffold(run, existing):
    code, out, _ = run("add", "python", "--adopt", "--param", "package=tally", "--json")
    assert code == 0 and json.loads(out)["added"] == ["python@project"]
    assert {p: (existing / p).read_text() for p in _EXISTING} == _EXISTING
    assert not (existing / "tests").exists() and not (existing / "uv.lock").exists()
    assert _log(existing)[0] == "scaffold: adopt python@project"
    instance = manifest.load(Project(existing)).instances[0]
    assert (instance.files, instance.keys, instance.deps, instance.dev_deps) == ([], [], [], [])
    assert instance.params == {"package": "tally"}
    assert instance.layout["module_root"] == "src/tally"
    assert instance.commands["test"] == ["uv", "run", "pytest", "-q"]
    assert (existing / ".seamful/recipes/snapshots/python/recipe.toml.snap").is_file()
    assert not (existing / ".seamful/shapes").exists()
    assert gitops.is_clean(existing)
    code, out, _ = run("map", "--json")
    core = next(m for m in json.loads(out)["modules"] if m["name"] == "core")
    # the part found in the code is drafted into the bones: declared, and not described yet
    assert code == 0 and core["path"] == "src/tally/core.py"
    assert (core["drift"], core["declared"], core["purpose"]) == (None, True, "")
    assert "core" in run("map")[1]


def test_adopt_refuses_a_recipe_whose_shape_source_the_app_does_not_have(run, existing):
    argv = ("add", "python", "sqlite", "--adopt", "--param", "package=tally", "--param")
    said = (
        "error: sqlite is not adopted: its shape schema is the text of src/tally/core.sql, "
        "which the app does not have\n"
    )
    for more in ((), ("--dry-run",)):
        code, out, err = run(*argv, "module=core", *more)
        assert (code, out, err) == (1, "", said)
    # nothing was written or committed, not for the recipe before it either
    assert gitops.is_clean(existing) and _log(existing) == [
        "the app as it was",
        "chore: seamful init",
    ]
    assert manifest.load(Project(existing)).instances == []
    (existing / "src/tally/core.sql").write_text("create table t (id integer);\n")
    gitops.commit(existing, ["src/tally/core.sql"], "the tables")
    assert run(*argv, "module=core")[0] == 0


def test_without_adopt_an_existing_project_is_refused(run, existing):
    code, _, err = run("add", "python", "--param", "package=tally")
    assert code == 1 and "python would create .gitignore, which exists" in err
    assert _log(existing) == ["the app as it was", *_log(existing)[1:]]
    assert gitops.is_clean(existing)


def test_adopt_without_code_drafts_nothing_and_no_suggestion(run, repo):
    code, out, _ = run("add", "pylang", "pystore", "--adopt", "--param", "package=todo", "--json")
    assert code == 0 and json.loads(out)["drafted"] == []
    assert (repo / ".seamful/bones.toml").read_text() == bones.HEADER
    assert not (repo / "src").exists() and not (repo / "pyproject.toml").exists()
    assert _log(repo)[:2] == ["scaffold: adopt pystore@project", "scaffold: adopt pylang@project"]


def test_adopt_dry_run_says_what_will_be_written(run, existing):
    before = _log(existing)
    code, out, _ = run("add", "python", "--adopt", "--dry-run", "--param", "package=tally")
    assert code == 0
    assert out.splitlines() == [
        "python@project",
        "  adopt     writes its manifest entry and its snapshot under "
        ".seamful/recipes/snapshots/python/; no scaffold file, key or dependency",
        "  draft     1 part into .seamful/bones.toml, with an empty purpose to fill in",
    ]
    data = json.loads(
        run("add", "python", "--adopt", "--dry-run", "--param", "package=x", "--json")[1]
    )
    assert data["plan"][:1] == [
        {
            "instance": "python@project",
            "op": "adopt",
            "target": "writes its manifest entry and its snapshot under "
            ".seamful/recipes/snapshots/python/; no scaffold file, key or dependency",
        }
    ]
    assert data["plan"][1:] == []  # no package named x: nothing to draft
    assert _log(existing) == before and gitops.is_clean(existing)


def test_adopt_still_needs_required_params_and_a_clean_tree(run, existing):
    code, _, err = run("add", "python", "--adopt")
    assert code == 1 and "python needs --param package=" in err
    (existing / "notes.txt").write_text("x")
    code, _, err = run("add", "python", "--adopt", "--param", "package=tally")
    assert code == 1 and "working tree is not clean" in err


def test_adopt_says_what_it_writes(run, existing):
    code, out, _ = run("add", "python", "--adopt", "--param", "package=tally", "--dry-run")
    assert code == 0
    assert "  adopt     writes its manifest entry and its snapshot under " in out
    assert ".seamful/recipes/snapshots/python/" in out and "writes no file" not in out
    assert gitops.is_clean(existing) and not (existing / ".seamful/recipes").exists()


def test_add_help_says_what_adopt_writes(capsys):
    with pytest.raises(SystemExit):
        main(["add", "--help"])
    said = " ".join(capsys.readouterr().out.split())
    assert "manifest entry" in said and "snapshot" in said


_APP = {
    "pyproject.toml": (
        '[project]\nname = "tally"\nversion = "0.1.0"\ndependencies = []\n\n'
        '[project.scripts]\ntally = "tally.cli:main"\n'
    ),
    "src/tally/__init__.py": "",
    "src/tally/__main__.py": "from tally.cli import main\n\nmain()\n",
    "src/tally/core.py": (
        "import importlib\n\n\ndef total(numbers: list[int]) -> int:\n"
        '    importlib.import_module("tally.plugins.sum")\n    return sum(numbers)\n'
    ),
    "src/tally/cli.py": (
        "from tally import core, report\n\n\ndef main() -> None:\n    core.total([])\n"
    ),
    "src/tally/report.py": "from tally.core import total\n",
    "src/tally/plugins/__init__.py": "",
    "src/tally/plugins/sum.py": "from tally import report\n",
    "scripts/job.py": "from tally import core\n",
}
_DRAFT = """
[parts.cli]
purpose = ""
uses = ["core", "report"]

[parts.core]
purpose = ""
uses = ["plugins"]

[parts.plugins]
purpose = ""
uses = ["report"]

[parts.report]
purpose = ""
uses = ["core"]
"""


@pytest.fixture
def app(repo):
    for relative, text in _APP.items():
        (repo / relative).parent.mkdir(parents=True, exist_ok=True)
        (repo / relative).write_text(text)
    gitops.commit(repo, list(_APP), "the app as it was")
    return repo


def test_adopt_drafts_the_parts_from_the_code(run, app):
    code, out, _ = run("add", "python", "--adopt", "--param", "package=tally", "--dry-run")
    assert (
        "  draft     4 parts into .seamful/bones.toml, each with an empty purpose to fill in" in out
    )
    assert gitops.is_clean(app) and (app / BONES).read_text() == bones.HEADER
    code, out, _ = run("add", "python", "--adopt", "--param", "package=tally")
    assert code == 0
    assert "Drafted 4 parts in .seamful/bones.toml: cli, core, plugins, report." in out
    assert (app / BONES).read_text() == bones.HEADER + _DRAFT
    assert gitops.is_clean(app) and _log(app)[0] == "scaffold: adopt python@project"
    assert gitops.show(app, "HEAD", BONES) == bones.HEADER + _DRAFT
    # a to-do list, not an agreed shape: every purpose is still to write
    code, out, _ = run("agree", "--dry-run", "--json")
    said = [f["message"] for f in json.loads(out)["findings"] if f["code"] == "bones-invalid"]
    assert code == 1 and "part cli has no purpose" in said
    found = {f["code"] for f in json.loads(run("map", "--json")[1])["findings"]}
    assert "bones-changed" in found
    assert not found & {"undeclared-module", "import-not-allowed"}
    # the command that starts it is read from the project, not written in the bones
    card = json.loads(run("map", "cli", "--json")[1])
    assert card["started_by"] == ["the tally command"]


def test_adopt_leaves_bones_that_name_a_part_alone(run, app):
    declared = bones.HEADER + '\n[parts.core]\npurpose = "The sums"\n'
    (app / BONES).write_text(declared)
    gitops.commit(app, [BONES], "one part named by hand")
    code, out, _ = run("add", "python", "--adopt", "--param", "package=tally", "--json")
    assert code == 0 and json.loads(out) == {
        "added": ["python@project"],
        "drafted": [],
        "committed": ["scaffold: adopt python@project"],
    }
    assert (app / BONES).read_text() == declared
