"""Thin wrappers over the git command. Every function takes the project root first, which
may be a folder inside a larger repository: paths are read and written from it, and a
commit holds only what is under it."""

import contextlib
import io
import subprocess
import tarfile
from pathlib import Path

from seamful.errors import SeamfulError

AGREE = "agree: "  # how the subject of a commit that agrees a shape starts


def run(root: Path, *args: str, text: bool = True) -> subprocess.CompletedProcess:
    """Run git and give what it did, whatever it returned; its output as bytes without
    `text`."""
    try:
        return subprocess.run(["git", *args], cwd=root, capture_output=True, text=text, check=False)
    except FileNotFoundError:
        raise SeamfulError("git is not installed") from None


def git(root: Path, *args: str) -> str:
    result = run(root, *args)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip()
        raise SeamfulError(f"git {' '.join(args)} failed: {detail}")
    return result.stdout.strip()


def is_repo(root: Path) -> bool:
    try:
        return git(root, "rev-parse", "--show-toplevel") != ""
    except SeamfulError:
        return False


def is_clean(root: Path) -> bool:
    return git(root, "status", "--porcelain", "--", ".") == ""


def commit(root: Path, paths: list[str], message: str) -> None:
    git(root, "add", "-A", "--", *paths)
    git(root, "commit", "-q", "-m", message, "--", *paths)


def show(root: Path, ref: str, path: str) -> str | None:
    """The file at `path` (posix, from the root) as committed at `ref`; None if it has none."""
    result = run(root, "cat-file", "blob", f"{ref}:./{path}", text=False)
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8")


# while one command runs: root -> its agreed commit. None outside a command
_agreed: dict[Path, str | None] | None = None


@contextlib.contextmanager
def one_command():
    """Inside it, the agreed commit of a tree is looked up once: a command reads one state
    of the repository, and the commit it makes itself forgets what was looked up. Outside
    it nothing is kept: whoever holds a `Project` across commits sees each new agree."""
    global _agreed
    _agreed = {}
    try:
        yield
    finally:
        _agreed = None


def agreed(root: Path) -> str | None:
    """The commit that holds the agreed shape: the most recent one reachable from HEAD whose
    subject starts with `agree: `. None when nothing is agreed yet."""
    if _agreed is None:
        return _look_up_agreed(root)
    if root not in _agreed:
        _agreed[root] = _look_up_agreed(root)
    return _agreed[root]


def _look_up_agreed(root: Path) -> str | None:
    result = run(root, "log", "--format=%H%x09%s", "--fixed-strings", f"--grep={AGREE}", "HEAD")
    if result.returncode != 0:
        return None  # no commits yet
    for line in result.stdout.splitlines():
        sha, _, subject = line.partition("\t")
        if subject.startswith(AGREE):
            return sha
    return None


def agreed_changes(root: Path, ref: str = "HEAD") -> list[tuple[str, str, list[str]]]:
    """Every `agree:` commit up to `ref`, oldest first: (its short sha, its label, the paths
    it changed), read in one call. Nothing when there are no commits yet."""
    form = ("--reverse", "--name-only", "--relative", "--format=%x00%h%x09%s", f"--grep=^{AGREE}")
    result = run(root, "-c", "core.quotePath=false", "log", *form, ref)
    found = []
    for commit in result.stdout.split("\0")[1:] if result.returncode == 0 else []:
        head, *paths = commit.splitlines()
        sha, _, subject = head.partition("\t")
        if subject.startswith(AGREE):
            found.append((sha, subject.removeprefix(AGREE), [path for path in paths if path]))
    return found


def show_agreed(root: Path, path: str) -> str | None:
    """The file at `path` as it was last agreed; None when nothing is agreed, or the agreed
    commit has no such file."""
    commit = agreed(root)
    return None if commit is None else show(root, commit, path)


def tracked(root: Path, ref: str | None = None) -> list[str]:
    """Every path git tracks (posix, from the root): in the index, or in the tree at `ref`."""
    if ref is None:
        out = git(root, "ls-files", "-z")
    else:
        out = git(root, "ls-tree", "-r", "-z", "--name-only", ref)
    return sorted(path for path in out.split("\0") if path)


def changed_since(root: Path, ref: str) -> list[str]:
    """Every path (posix, from the root) whose file in the working tree differs from the
    tree at `ref`, or is new and not ignored."""
    changed = git(root, "diff", "--relative", "--name-only", "-z", ref).split("\0")
    new = git(root, "ls-files", "--others", "--exclude-standard", "-z").split("\0")
    return sorted({path for path in changed + new if path})


def commit_all(root: Path, message: str) -> str:
    """Commit everything under the root, even when it holds no change; the short sha of the new
    commit."""
    git(root, "add", "-A", "--", ".")
    git(root, "commit", "-q", "--allow-empty", "-m", message, "--", ".")
    (_agreed or {}).pop(root, None)
    return git(root, "rev-parse", "--short", "HEAD")


def export(root: Path, ref: str, dest: Path) -> None:
    """Write the tree committed at `ref` into `dest`."""
    result = run(root, "archive", "--format=tar", ref, text=False)
    if result.returncode != 0:
        raise SeamfulError(f"git archive {ref} failed: {result.stderr.decode().strip()}")
    with tarfile.open(fileobj=io.BytesIO(result.stdout)) as tar:
        tar.extractall(dest, filter="data")
