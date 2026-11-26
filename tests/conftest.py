import contextlib
import io
import os
import subprocess
from pathlib import Path

import pytest

from seamful.cli import main
from seamful.project import Project


def _git(root: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)


def invoke(cwd: Path, *argv: str) -> tuple[int, str, str]:
    out, err = io.StringIO(), io.StringIO()
    before = Path.cwd()
    os.chdir(cwd)
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                code = main(list(argv))
            except SystemExit as exit_:
                code = int(exit_.code or 0)
    finally:
        os.chdir(before)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(autouse=True)
def _git_identity(monkeypatch, tmp_path_factory):
    home = tmp_path_factory.mktemp("home")
    for key, value in {
        "GIT_AUTHOR_NAME": "Test",
        "GIT_AUTHOR_EMAIL": "test@example.com",
        "GIT_COMMITTER_NAME": "Test",
        "GIT_COMMITTER_EMAIL": "test@example.com",
        "GIT_CONFIG_GLOBAL": str(home / "gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("SEAMFUL_RECIPES_PATH", raising=False)


@pytest.fixture
def repo(tmp_path) -> Path:
    root = tmp_path / "proj"
    root.mkdir()
    _git(root, "init", "-q", "-b", "main")
    return root


@pytest.fixture
def run(repo):
    return lambda *argv: invoke(repo, *argv)


@pytest.fixture
def project(repo, run) -> Project:
    assert run("init")[0] == 0
    return Project(repo)


FIX = Path(__file__).parent / "fixtures" / "recipes"
BONES = ".seamful/bones.toml"
INTERFACES = ".seamful/shapes/interfaces.txt"

STUB = '''def add_task(title: str) -> int:
    """Add a task and return its id."""
    raise NotImplementedError
'''
ENTRY = """import argparse
import sys

from todo.store import add_task


def main(argv: list[str] | None = None) -> int:
    \"\"\"Run the command line.\"\"\"
    parser = argparse.ArgumentParser(prog="todo")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("add", help="add a task").add_argument("title")
    args = parser.parse_args(argv)
    if args.command == "add":
        print(add_task(args.title))
    return 0


if __name__ == "__main__":
    sys.exit(main())
"""
CONTRACT_TEST = """from todo.store import add_task


def test_add_task_returns_an_id():
    assert add_task("x") == 1
"""


def write(root: Path, relative: str, text: str) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def append(root: Path, relative: str, text: str) -> None:
    write(root, relative, (root / relative).read_text() + text)


@pytest.fixture
def todo_project(project, run, monkeypatch) -> Project:
    monkeypatch.setenv("SEAMFUL_RECIPES_PATH", str(FIX))
    # same-size edits within one second would otherwise run from stale bytecode
    monkeypatch.setenv("PYTHONDONTWRITEBYTECODE", "1")
    assert run("add", "pylang", "pycli", "pystore", "--param", "package=todo")[0] == 0
    # pystore suggested `store`; here it names a test of its own
    append(project.root, BONES, 'test = "tests/seams/test_store.py"\n')
    write(project.root, "src/todo/store.py", STUB)
    write(project.root, "src/todo/__main__.py", ENTRY)
    write(project.root, "tests/seams/test_store.py", CONTRACT_TEST)
    return project


# Recipe templates under fixtures/ contain test files that are not tests of seamful.
collect_ignore = ["fixtures"]
