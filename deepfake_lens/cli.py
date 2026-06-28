from __future__ import annotations

import sys

from .cli_dispatch import dispatch_command
from .cli_parser import build_parser
from .cli_shared import COMMANDS


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] not in COMMANDS:
        argv.insert(0, "scan")

    parser_bundle = build_parser()
    args = parser_bundle.parser.parse_args(argv)
    if args.command is None:
        parser_bundle.parser.print_help()
        return 0
    return dispatch_command(args, parser_bundle.command_parsers)


__all__ = ["main"]


if __name__ == "__main__":
    raise SystemExit(main())
