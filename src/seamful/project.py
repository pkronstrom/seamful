from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from seamful.errors import SeamfulError

# Where seamful keeps its files, relative to the project root (posix).
SEAMFUL = ".seamful/"
BONES = ".seamful/bones.toml"
SHAPES = ".seamful/shapes"


@dataclass(frozen=True)
class Project:
    root: Path

    @property
    def seamful_dir(self) -> Path:
        return self.root / ".seamful"

    @property
    def manifest_path(self) -> Path:
        return self.seamful_dir / "manifest.toml"

    @property
    def bones_path(self) -> Path:
        return self.root / BONES

    @property
    def snapshots_dir(self) -> Path:
        return self.seamful_dir / "recipes" / "snapshots"

    @property
    def local_recipes_dir(self) -> Path:
        return self.seamful_dir / "recipes" / "local"


def under(path: str, folder: str) -> bool:
    """Whether `path` is the file or folder at `folder`, or inside it (both posix); every
    path is inside `.`, the project root."""
    folder = folder.rstrip("/")
    if folder in ("", "."):
        return True
    return path == folder or path.startswith(folder + "/")


def part_path_problem(path: str, module_root: str | None) -> str | None:
    """Why a part's `path` cannot be where its code lives; None when it can. The path is
    relative to the project root and apart from the package folder at `module_root`."""
    parts = PurePosixPath(path).parts
    if not parts or PurePosixPath(path).is_absolute() or ".." in parts:
        return f"path {path} is not a path inside the project"
    if module_root:
        package = PurePosixPath(module_root).parts
        if parts[: len(package)] == package:
            return f"path {path} is inside the package folder {module_root}"
        if package[: len(parts)] == parts:
            return f"path {path} holds the package folder {module_root}"
    return None


def find_project(start: Path | None = None) -> Project:
    here = (start or Path.cwd()).resolve()
    for candidate in (here, *here.parents):
        if (candidate / ".seamful" / "manifest.toml").is_file():
            return Project(candidate)
    raise SeamfulError(
        "not a seamful project (no .seamful/manifest.toml here or above); run `seamful init`"
    )
