import pytest

from seamful import gitops
from seamful.errors import SeamfulError


def test_is_clean_and_commit(repo):
    (repo / "a.txt").write_text("a")
    assert not gitops.is_clean(repo)
    gitops.commit(repo, ["a.txt"], "chore: a")
    assert gitops.is_clean(repo)


def test_commit_names_only_given_paths(repo):
    (repo / "a.txt").write_text("a")
    (repo / "b.txt").write_text("b")
    gitops.commit(repo, ["a.txt"], "chore: a")
    assert "b.txt" in gitops.git(repo, "status", "--porcelain")


def test_git_failure_is_seamful_error(repo):
    with pytest.raises(SeamfulError):
        gitops.git(repo, "rev-parse", "nope")


def test_show_returns_the_committed_text_exactly(repo):
    assert gitops.show(repo, "HEAD", "a.txt") is None
    (repo / "a.txt").write_text("one\n\n")
    gitops.commit(repo, ["a.txt"], "chore: a")
    (repo / "a.txt").write_text("two\n")
    assert gitops.show(repo, "HEAD", "a.txt") == "one\n\n"
    assert gitops.show(repo, "HEAD", "nope.txt") is None


def test_the_agreed_commit_is_the_last_one_whose_subject_starts_with_agree(repo):
    assert gitops.agreed(repo) is None  # no commits at all
    (repo / "a.txt").write_text("one\n")
    gitops.commit(repo, ["a.txt"], "chore: a")
    assert gitops.agreed(repo) is None and gitops.show_agreed(repo, "a.txt") is None
    (repo / "a.txt").write_text("two\n")
    gitops.commit(repo, ["a.txt"], "agree: first")
    first = gitops.git(repo, "rev-parse", "HEAD")
    (repo / "a.txt").write_text("three\n")
    # `agree: ` in the body, or later in the subject, agrees nothing
    gitops.commit(repo, ["a.txt"], "fix: undo\n\nagree: not this")
    (repo / "b.txt").write_text("b\n")
    gitops.commit(repo, ["b.txt"], "docs: we agree: no")
    assert gitops.agreed(repo) == first
    assert gitops.show_agreed(repo, "a.txt") == "two\n"
    assert gitops.show_agreed(repo, "b.txt") is None


def test_a_project_in_a_subfolder_sees_its_own_paths_and_commits_only_itself(repo):
    sub = repo / "app"
    sub.mkdir()
    (sub / "a.txt").write_text("one\n")
    (repo / "other.txt").write_text("theirs\n")
    gitops.commit(repo, ["other.txt"], "chore: other")
    gitops.commit_all(sub, "agree: first")
    assert gitops.show_agreed(sub, "a.txt") == "one\n"
    assert gitops.agreed_changes(sub)[0][2] == ["a.txt"]
    (sub / "a.txt").write_text("two\n")
    (repo / "other.txt").write_text("still theirs\n")
    assert gitops.changed_since(sub, "HEAD") == ["a.txt"]
    assert not gitops.is_clean(sub)
    gitops.commit_all(sub, "agree: second")
    assert "other.txt" in gitops.git(repo, "status", "--porcelain")
    assert gitops.is_clean(sub)  # someone else's change beside it is not ours
