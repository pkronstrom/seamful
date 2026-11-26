import json

from conftest import BONES, invoke

from seamful import bones, gitops


def test_init_creates_baseline_and_commits(run, repo):
    code, out, _ = run("init", "--json")
    assert code == 0
    assert sorted(json.loads(out)["created"]) == [
        ".seamful/bones.toml",
        ".seamful/manifest.toml",
        "AGENTS.md",
    ]
    assert (repo / BONES).read_text() == bones.HEADER
    agents = (repo / "AGENTS.md").read_text()
    assert agents.startswith(f"# {repo.name}\n\nThis is a seamful project.")
    for pointer in ("PRODUCT.md", ".seamful/bones.toml", ".seamful/shapes/", "`seamful agree`"):
        assert pointer in agents
    assert "Run `seamful map` for the overview and the next step." in agents
    assert sorted(p.name for p in repo.iterdir()) == [".git", ".seamful", "AGENTS.md"]
    assert gitops.is_clean(repo)
    assert gitops.git(repo, "log", "-1", "--format=%s") == "chore: seamful init"


def test_init_twice_fails(run):
    run("init")
    code, _, err = run("init")
    assert code == 1 and "already a seamful project" in err


def test_init_keeps_existing_agents_md(run, repo):
    (repo / "AGENTS.md").write_text("mine")
    run("init")
    assert (repo / "AGENTS.md").read_text() == "mine"


def test_init_outside_git_creates_repo(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    assert invoke(plain, "init")[0] == 0
    assert (plain / ".git").exists()


def test_command_outside_project_is_one_line_error(run):
    code, _, err = run("map")
    assert code == 1 and err.startswith("error: ") and "Traceback" not in err
