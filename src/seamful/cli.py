import argparse
import importlib
import json
import sys

from seamful import gitops
from seamful.errors import SeamfulError

# each subcommand, and what `seamful --help` says it does
COMMANDS = {
    "init": "make this folder a seamful project: git, AGENTS.md and a commented "
    ".seamful/bones.toml",
    "add": "add recipes, one commit each; with --adopt, record them for code that exists",
    "recipes": "list the recipes that can be added",
    "agree": "record the current shape as one `agree:` commit; --dry-run says what would change",
    "check": "compare the code with the agreed shape and run the recipes' lint, format and tests",
    "map": "show the parts, what is worth a look and the next step; or one part or use case",
    "view": "open one HTML page that shows the architecture",
}


def emit(args, data: dict, text: str) -> None:
    print(json.dumps(data) if args.json else text)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="seamful")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, does in COMMANDS.items():
        command = sub.add_parser(name, help=does)
        command.add_argument("--json", action="store_true", help="print one JSON object")
        module = importlib.import_module(f"seamful.commands.{name}")
        if hasattr(module, "configure"):
            module.configure(command, name)
        command.set_defaults(run=module.run)
    args = parser.parse_args(argv)
    try:
        with gitops.one_command():
            return args.run(args)
    except SeamfulError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
