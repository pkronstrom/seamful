"""The whole flow, through the CLI as a subprocess, in a directory that starts empty."""

import json
import os
import subprocess
import sys
from pathlib import Path

FIX = Path(__file__).parent.parent / "fixtures" / "recipes"

BONES = """
[parts.store]
purpose = "Keeps the tasks"
test = "tests/seams/test_store.py"
"""
STUB = '''def add_task(title: str) -> int:
    """Add a task and return its id."""
    raise NotImplementedError
'''
FILLED = STUB.replace("raise NotImplementedError", "return 1")
ENTRY = """import argparse

from todo.store import add_task


def main(argv: list[str] | None = None) -> int:
    \"\"\"Run the command line.\"\"\"
    parser = argparse.ArgumentParser(prog="todo")
    parser.add_argument("title", nargs="?")
    args = parser.parse_args(argv)
    if args.title:
        print(add_task(args.title))
    return 0
"""
STORE_TEST = """from todo.store import add_task


def test_add_task_returns_an_id():
    assert add_task("x") == 1
"""


def test_empty_directory_to_finished_work(tmp_path):
    root = tmp_path / "todo"
    root.mkdir()
    env = {
        **os.environ,
        "SEAMFUL_RECIPES_PATH": str(FIX),
        "PYTHONDONTWRITEBYTECODE": "1",
        # the scaffolded project's test command is `python -m pytest`
        "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"],
    }

    def seamful(*args: str, ok: bool = True) -> str:
        result = subprocess.run(
            [sys.executable, "-m", "seamful.cli", *args],
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert "Traceback" not in result.stderr, result.stderr
        assert (result.returncode == 0) == ok, result.stdout + result.stderr
        return result.stdout

    def git(*args: str) -> str:
        result = subprocess.run(
            ["git", *args], cwd=root, env=env, capture_output=True, text=True, check=True
        )
        return result.stdout

    def write(relative: str, text: str) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def next_step() -> str:
        return json.loads(seamful("map", "--json"))["next"]["step"]

    # 1 baseline, in a directory that is not yet a repository
    seamful("init")
    assert "seamful add" in next_step()

    # 2 the blocks
    seamful("add", "pycli", "pylang", "--param", "package=todo")
    assert next_step().startswith("Describe the parts in .seamful/bones.toml")

    # 3 the shape: bones, a stub, the entry point's wiring and the part's own test, then agree
    bones = root / ".seamful/bones.toml"
    write(".seamful/bones.toml", bones.read_text() + BONES)
    write("src/todo/store.py", STUB)
    write("src/todo/__main__.py", ENTRY)
    write("tests/seams/test_store.py", STORE_TEST)
    seamful("agree", "task store")

    # 4 building: nothing fails, the stub and its test are pending
    findings = json.loads(seamful("check", "--json"))["findings"]
    assert findings and {f["severity"] for f in findings} == {"pending"}
    assert next_step() == (
        "Fill the 1 function that is not written yet; run `seamful check` as you go."
    )

    # 5 a public function nobody planned is caught, then taken out again
    write("src/todo/store.py", STUB + '\n\ndef purge() -> None:\n    """Delete everything."""\n')
    caught = json.loads(seamful("check", "--json", ok=False))["findings"]
    assert "shape-changed" in {f["code"] for f in caught}
    write("src/todo/store.py", STUB)
    seamful("check")

    # 6 fill the stub; finished means strict passes
    write("src/todo/store.py", FILLED)
    seamful("check", "--strict")
    git("add", "-A")
    git("commit", "-q", "-m", "feat(store): add tasks")

    # 7 nothing outstanding, the agreement is in the history, no tags
    data = json.loads(seamful("map", "--json"))
    assert data["findings"] == []
    assert data["next"]["step"].startswith("Nothing outstanding in the shape.")
    assert "agree: task store" in git("log", "--format=%s").splitlines()
    assert git("status", "--porcelain") == ""
    assert git("tag") == ""
