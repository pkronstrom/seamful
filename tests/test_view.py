import json
import re
import shutil
import subprocess
from html import unescape
from pathlib import Path

import pytest
from conftest import write

from seamful import gitops, viewpage

REPORT = '"""Reports."""\n\n\ndef total() -> int:\n    """Count."""\n    return 1\n'


def _embedded(page: str) -> dict:
    match = re.search(r'<script type="application/json" id="overview">(.*?)</script>', page, re.S)
    return json.loads(match.group(1))


def test_writes_the_page_to_out(run, todo_project, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("webbrowser.open", opened.append)
    out = tmp_path / "page.html"
    code, stdout, _ = run("view", "--out", str(out))
    assert code == 0 and stdout.strip() == str(out)
    assert out.read_text().startswith("<!DOCTYPE html>")
    assert opened == [out.as_uri()]


def test_json_never_opens(run, todo_project, tmp_path, monkeypatch):
    monkeypatch.setattr("webbrowser.open", lambda url: (_ for _ in ()).throw(AssertionError))
    out = tmp_path / "page.html"
    code, stdout, _ = run("view", "--out", str(out), "--json")
    assert code == 0 and json.loads(stdout) == {"path": str(out), "ref": None}


def test_default_path_is_outside_the_project(run, todo_project):
    code, stdout, _ = run("view", "--no-open")
    path = Path(stdout.strip())
    assert code == 0 and path.name == "todo.html"
    assert path.parent.name == "seamful-view" and todo_project.root not in path.parents
    assert path.is_file()


def test_at_an_earlier_agreement(run, todo_project, tmp_path):
    root = todo_project.root
    run("agree", "store")
    first = gitops.git(root, "rev-parse", "--short", "HEAD")
    write(root, "src/todo/report.py", REPORT)
    with (root / ".seamful/bones.toml").open("a") as bones:
        bones.write('\n[parts.report]\npurpose = "Reports"\n')
    run("agree", "report")
    out = tmp_path / "page.html"
    code, stdout, _ = run("view", "--at", first, "--out", str(out), "--json")
    assert code == 0 and json.loads(stdout)["ref"] == first
    data = _embedded(out.read_text())
    assert data["ref"] == first
    assert "report" not in {m["name"] for m in data["modules"]}
    assert "report" in {m["name"] for m in _embedded(_now(run, tmp_path))["modules"]}


def test_the_page_reads_only_what_it_is_given(run, todo_project, tmp_path):
    script = (viewpage.ASSETS / "view.js").read_text()
    given = set(_embedded(_now(run, tmp_path)))
    read = set(re.findall(r"\bdata\.(\w+)", script))
    assert {"tighten", "rules", "seen", "missing_seams", "groups", "agreements"} <= read <= given
    assert "worth" in read


def test_the_page_lists_what_map_finds_worth_a_look(run, todo_project, tmp_path):
    write(todo_project.root, "src/todo/report.py", "def total():\n    return 1\n")
    worth = _embedded(_now(run, tmp_path))["worth"]
    listed = run("map")[1].split("Worth a look\n")[1].split("\nNext")[0]
    assert worth and [f"  - {item}" for item in worth] == listed.splitlines()


def test_the_script_is_valid_javascript():
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    subprocess.run([node, "--check", str(viewpage.ASSETS / "view.js")], check=True)


def test_an_app_without_a_group(run, todo_project, tmp_path):
    data = _embedded(_now(run, tmp_path))
    assert data["groups"] == [] and data["misfits"] == []
    assert [m["name"] for m in data["modules"] if m["name"] != "(root)"]


def test_an_app_with_a_group_and_a_member_past_its_rule(run, todo_project, tmp_path):
    root = todo_project.root
    write(root, "src/todo/models.py", '"""Models."""\n\n\nclass Task:\n    """A task."""\n')
    write(root, "src/todo/plugins/__init__.py", '"""The loader."""\n')
    write(
        root, "src/todo/plugins/mail.py", '"""Mail."""\nfrom todo.models import Task\n\nX = Task\n'
    )
    write(
        root,
        "src/todo/plugins/sms.py",
        '"""Texts."""\nfrom todo.store import add_task\n\nY = add_task\n',
    )
    with (root / ".seamful/bones.toml").open("a") as bones:
        bones.write('\n[parts.models]\npurpose = "What a task is"\n')
        bones.write('\n[parts.plugins]\npurpose = "Loads the plugins"\n')
        bones.write('each = { uses = ["models"], loaded_by = "plugins" }\n')
        bones.write('\n[[misfit]]\nkind = "import-not-allowed"\n')
        bones.write('about = "plugins/* -> store"\nwhy = "for now"\n')
    data = _embedded(_now(run, tmp_path))
    assert data["groups"] == [
        {
            "name": "plugins",
            "uses": ["models"],
            "loaded_by": "plugins",
            "members": ["plugins/mail", "plugins/sms"],
            "past": {"plugins/sms": 1},
        }
    ]
    assert [(m["kind"], m["about"], m["why"]) for m in data["misfits"]] == [
        ("import-not-allowed", "plugins/* -> store", "for now")
    ]
    assert [m["parts"] for m in data["misfits"]] == [["plugins/sms"]]
    assert data["misfits"][0]["by"] == {"plugins/sms": ["add_task"]}


def test_what_the_bones_held_at_each_agreed_change(run, todo_project, tmp_path):
    root = todo_project.root
    run("agree", "store")
    write(root, "src/todo/report.py", REPORT)
    with (root / ".seamful/bones.toml").open("a") as bones:
        bones.write('\n[parts.report]\npurpose = "Reports"\n')
    run("agree", "report")
    data = _embedded(_now(run, tmp_path))
    first, last = data["agreements"]
    assert "report" not in first["parts"] and last["parts"]["report"] is False
    assert last["misfits"] == []


def _now(run, tmp_path) -> str:
    out = tmp_path / "now.html"
    run("view", "--out", str(out), "--no-open")
    return out.read_text()


def test_a_tree_that_cannot_be_read_still_gives_a_page(run, todo_project, tmp_path):
    write(todo_project.root, "src/todo/store/__init__.py", "")
    out = tmp_path / "page.html"
    code, _, _ = run("view", "--out", str(out), "--no-open")
    assert code == 0
    data = _embedded(out.read_text())
    assert data["error"].startswith("two parts are named store")
    assert "Keeps the tasks" in unescape(out.read_text())


def test_leaves_the_project_untouched(run, todo_project, tmp_path):
    run("agree", "store")
    before = gitops.git(todo_project.root, "status", "--porcelain")
    first = gitops.git(todo_project.root, "rev-parse", "--short", "HEAD")
    run("view", "--no-open")
    run("view", "--at", first, "--out", str(tmp_path / "p.html"), "--no-open")
    assert gitops.git(todo_project.root, "status", "--porcelain") == before == ""


def test_at_a_commit_whose_bones_are_in_an_older_language(run, todo_project):
    root = todo_project.root
    bones = root / ".seamful/bones.toml"
    now = bones.read_text()
    bones.write_text('[modules.store]\npurpose = "Keeps the tasks"\n')
    gitops.git(root, "add", "-A")
    gitops.git(root, "commit", "-qm", "as it was")
    old = gitops.git(root, "rev-parse", "--short", "HEAD")
    bones.write_text(now)
    code, _, err = run("view", "--at", old, "--no-open")
    assert code == 1
    assert f"the bones at {old} are in an older language and cannot be shown" in err
