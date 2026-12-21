"""Reading bash: the scripts, what they source, run, offer, reach and write, what starts the
tool, and the commands on top of it, on a small tool under fixtures/bashapp."""

import shutil
import subprocess
from pathlib import Path

import pytest
from conftest import BONES, append, write

from seamful.extract import LANGUAGES, bash, language_named
from seamful.extract.contract import Tree

APP = Path(__file__).parent / "fixtures" / "bashapp"
LAYOUT = {"language": "bash", "module_root": ".", "tests": "tests", "use_tests": "tests/uses"}
MEMBERS = ("plugins/echo", "plugins/upper")
RULED = """
[parts.tool]
purpose = "Sends a note through a plugin"
uses = ["lib"]
keeps = { log = "the log in the home folder" }

[parts.lib]
purpose = "Text helpers"

[parts.plugins]
purpose = "One script per way to send"
each = { uses = ["lib"], loaded_by = "tool" }
"""


@pytest.fixture
def app(tmp_path) -> Path:
    root = tmp_path / "app"
    shutil.copytree(APP, root)
    return root


@pytest.fixture
def mapped(app):
    return bash.extract(Tree(app, LAYOUT))


def _ruled(app: Path) -> Tree:
    return Tree(app, LAYOUT, MEMBERS, {}, lambda name: "tool" if name == "plugins" else "")


def _commit(root: Path) -> None:
    subprocess.run(["git", "add", "-A"], cwd=root, check=True)
    subprocess.run(["git", "commit", "-qm", "the tool"], cwd=root, check=True)


@pytest.fixture
def agreed(repo, run):
    shutil.copytree(APP, repo, dirs_exist_ok=True)
    _commit(repo)
    assert run("init")[0] == 0
    code, out, err = run("add", "bash")
    assert code == 0, err
    (repo / BONES).write_text(RULED)
    code, out, err = run("agree", "first shape")
    assert code == 0, out + err
    return repo


def test_a_part_is_a_script_or_a_folder_of_them(mapped):
    # a file with no suffix and no `#!` line, and the tests folder, are no part; there is no
    # entry point: every program is a part of its own
    assert [m.name for m in mapped.modules] == ["lib", "plugins", "tool"]
    assert mapped.unreadable == ()
    assert mapped.module("plugins").path == "plugins"
    assert mapped.part_of("plugins/echo") == "plugins"
    assert mapped.module("tool").doc == "tool -- sends a note through a plugin."
    assert mapped.module("lib").doc == "Text helpers the tool and its plugins share."


def test_a_script_is_found_by_its_suffix_or_its_first_line(app):
    found = {p.relative_to(app).as_posix() for p in bash.source_files(app)}
    assert found == {"tool", "lib/text.sh", "plugins/echo", "plugins/upper.sh"}
    assert bash.LANGUAGE.is_source("lib/text.sh") and not bash.LANGUAGE.is_source("tool.py")
    assert LANGUAGES["bash"] == "seamful.extract.bash"
    assert language_named("bash").title == "Bash"


def test_sourcing_takes_the_functions_the_file_calls(mapped):
    sites = {(s.target, s.line, s.names, s.named) for s in mapped.module("tool").sites}
    assert ("lib", 11, ("_trim", "shout"), False) in {
        (t, ln, tuple(sorted(n)), named) for t, ln, n, named in sites
    }
    upper = {(s.target, s.names) for s in mapped.module("plugins").sites}
    assert upper == {("lib", ("shout",))}


def test_running_a_built_path_is_a_load_by_name(mapped, app):
    loads = [s for s in mapped.module("tool").sites if s.named]
    # `plugins="$here/plugins"` names the folder, and `"$plugins/$2"` runs one in it
    assert {(s.target, s.names) for s in loads} == {("plugins", ("plugins",))}
    # the load its rule allows is no use; the members are parts of their own
    ruled = bash.extract(_ruled(app))
    assert [m.name for m in ruled.modules] == ["lib", "plugins", *MEMBERS, "tool"]
    assert {s.target for s in ruled.module("tool").sites} == {"lib"}
    assert {s.target for s in ruled.module("plugins/upper").sites} == {"lib"}


def test_a_path_from_the_working_folder_is_not_followed(app):
    append(app, "tool", 'source lib/text.sh\n./plugins/echo hi\n"$PWD/plugins/echo" hi\n')
    sites = bash.extract(Tree(app, LAYOUT)).module("tool").sites
    assert {s.line for s in sites} == {11, 19, 21}


def test_a_program_offers_its_commands_and_a_library_its_functions(mapped):
    tool = {(s.kind, s.name, s.doc) for s in mapped.module("tool").symbols}
    assert tool == {
        ("command", "send", "Sends a note through the plugin named."),
        ("command", "list", ""),
        ("command", "ls", ""),
    }
    lib = {(s.kind, s.name, s.signature, s.doc) for s in mapped.module("lib").symbols}
    assert lib == {
        ("function", "shout", "()", "Upper-cases what it is given."),
        ("function", "whisper", "()", "Not called by anything."),
    }
    assert mapped.module("plugins").symbols == ()


def test_calling_a_private_function_of_another_part_is_a_reach(app):
    found = [(r.source, r.target, r.name, r.file) for r in bash.private_reaches(Tree(app, LAYOUT))]
    assert found == [("tool", "lib", "_trim", "tool")]


def test_plain_writes(mapped):
    # not the temporary file, not /dev/null, not `2>&1`
    assert mapped.module("tool").writes == (("tool", 13, ""),)
    assert mapped.module("lib").writes == ()


def test_tee_to_a_file_is_a_write(app):
    append(app, "lib/text.sh", 'note() { echo "$1" | tee -a notes.txt; }\n')
    assert bash.extract(Tree(app, LAYOUT)).module("lib").writes == (("lib/text.sh", 10, ""),)


def test_what_starts_the_tool_is_each_program_no_part_runs(app, mapped):
    assert bash.started(app, LAYOUT, mapped) == {"tool": ["the tool command"]}


def test_who_calls_what_a_library_offers(app, mapped):
    uses = bash.export_uses(Tree(app, LAYOUT), mapped)
    assert uses[("lib", "shout")].parts and not uses[("lib", "shout")].tests
    assert not uses[("lib", "whisper")].parts and not uses[("lib", "whisper")].own


def test_a_bats_test_runs_a_part(app):
    assert bash.tests_importing(Tree(app, LAYOUT)) == {"tool": ["tests/tool.bats"]}
    language = bash.LANGUAGE
    assert language.use_test("tests/uses", "send-note") == "tests/uses/send-note.bats"
    assert language.holds_test((app / "tests/tool.bats").read_text())
    assert not language.holds_test("# @test is not here\n")


def test_a_file_that_is_not_bash_is_unreadable(app):
    write(app, "broken.sh", "if then fi (\n")
    assert [u.file for u in bash.extract(Tree(app, LAYOUT)).unreadable] == ["broken.sh"]


def test_map_and_the_interfaces(agreed, run):
    code, out, err = run("map")
    assert code == 0, err
    assert "plugins/*" in out and "loaded by: tool" in out
    interfaces = (agreed / ".seamful/shapes/interfaces.txt").read_text()
    assert "[tool]\ncommand list\ncommand ls\ncommand send\n" in interfaces
    assert "[lib]\nshout()\nwhisper()\n" in interfaces


def test_a_plugin_that_runs_another_needs_the_yes(agreed, run):
    append(agreed, "plugins/echo", '"$(dirname "$0")/upper.sh" "$1"\n')
    code, out, _ = run("check")
    assert code != 0
    assert "plugins/echo imports plugins/upper" in out


def test_a_new_command_is_agreed_without_a_stop(agreed, run):
    text = (agreed / "tool").read_text().replace("list|ls)", "list|ls|show)")
    (agreed / "tool").write_text(text)
    code, out, _ = run("agree", "--dry-run")
    assert "+ command show" in out
    assert "Needs the person's yes" not in out
