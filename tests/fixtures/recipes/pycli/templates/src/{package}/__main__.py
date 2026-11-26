import argparse
import sys


def main(argv: list[str] | None = None) -> int:
    """Run the command line."""
    parser = argparse.ArgumentParser(prog="{package}")
    commands = parser.add_subparsers(dest="command")
    commands.add_parser("version", help="print the version")
    args = parser.parse_args(argv)
    if args.command == "version":
        print("0.1.0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
