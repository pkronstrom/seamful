"""`seamful check`: compare the code with the agreed shape."""

from seamful import check, misfits
from seamful.cli import emit
from seamful.project import find_project


def configure(parser, name) -> None:
    parser.add_argument(
        "--strict",
        action="store_true",
        help="unfilled stubs fail too, and so does a test that fails while one is unfilled",
    )


def run(args) -> int:
    project = find_project()
    checked = check.run_checks(project, strict=args.strict)
    failed = check.failed(checked.findings)
    text = check.report(checked.findings, checked.misfits, checked.described)
    emit(
        args,
        {
            "strict": args.strict,
            "findings": check.as_data(checked.findings),
            "misfits": misfits.as_data(checked.misfits),
            "ran": checked.ran,
        },
        # what it looked at: `Checked: structure, lint failed (58), tests passed (347).`
        f"{text}\nChecked: {', '.join(checked.ran)}.",
    )
    return 1 if failed else 0
