"""`seamful view`: one HTML page of the architecture, written outside the project and opened."""

import tempfile
import webbrowser
from pathlib import Path

from seamful import overview, viewpage
from seamful.cli import emit
from seamful.commands import map as map_command
from seamful.project import find_project


def configure(parser, name) -> None:
    parser.add_argument("--at", metavar="REF", help="show the architecture at an earlier commit")
    parser.add_argument("--out", metavar="PATH", help="where to write the page")
    parser.add_argument("--no-open", action="store_true", help="write the page, do not open it")


def run(args) -> int:
    project = find_project()
    data = overview.build(project, at=args.at)
    data["worth"] = map_command.worth_a_look(data)  # what `seamful map` lists as worth a look
    out = Path(tempfile.gettempdir()) / "seamful-view" / f"{data['project']}.html"
    path = Path(args.out).resolve() if args.out else out
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(viewpage.render(data).encode("utf-8"))
    if not (args.no_open or args.json):
        webbrowser.open(path.as_uri())
    emit(args, {"path": str(path), "ref": args.at}, str(path))
    return 0
