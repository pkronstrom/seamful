"""The real python and cli recipes, scaffolded with uv. Needs the network."""

import os
import subprocess
import sys

import pytest


@pytest.mark.network
def test_python_cli_stack_scaffolds_and_passes_its_own_checks(tmp_path):
    root = tmp_path / "demo"
    root.mkdir()
    env = {k: v for k, v in os.environ.items() if k not in ("VIRTUAL_ENV", "SEAMFUL_RECIPES_PATH")}

    def run(*command: str) -> None:
        result = subprocess.run(
            command, cwd=root, env=env, capture_output=True, text=True, check=False
        )
        assert result.returncode == 0, result.stdout + result.stderr

    seamful = (sys.executable, "-m", "seamful.cli")
    run(*seamful, "init")
    run(*seamful, "add", "python", "cli", "--param", "package=demo")
    run("uv", "run", "pytest", "-q")
    run("uv", "run", "ruff", "check", ".")
    run("uv", "run", "demo", "--help")
    # nothing is agreed until the first agree: add records no shape
    assert not (root / ".seamful/shapes").exists()
    run(*seamful, "agree", "the scaffold")
    run(*seamful, "check")
    # a recipe added later, to a project that already has agreed shapes
    run(*seamful, "add", "sqlite", "--param", "module=store")
    assert (root / "src/demo/store.sql").is_file()
    assert not (root / ".seamful/shapes/schema.sql").exists()
    run(*seamful, "agree", "a schema")
    assert (root / ".seamful/shapes/schema.sql").is_file()
    run(*seamful, "check")
