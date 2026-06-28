from __future__ import annotations

import argparse
from dataclasses import dataclass

from .cli_parser_data import add_data_parsers
from .cli_parser_eval import add_eval_parsers
from .cli_parser_model import add_model_parsers
from .cli_parser_release import add_release_parsers
from .cli_parser_scan import add_scan_parsers


@dataclass(frozen=True, slots=True)
class CliParserBundle:
    parser: argparse.ArgumentParser
    command_parsers: dict[str, argparse.ArgumentParser]


def build_parser() -> CliParserBundle:
    parser = argparse.ArgumentParser(
        prog="deepfake-lens",
        description=(
            "Local-first media evidence review for deepfake candidate signals; "
            "analysis output requires expert review."
        ),
    )
    subparsers = parser.add_subparsers(dest="command")
    command_parsers: dict[str, argparse.ArgumentParser] = {}
    command_parsers.update(add_scan_parsers(subparsers))
    command_parsers.update(add_data_parsers(subparsers))
    command_parsers.update(add_eval_parsers(subparsers))
    command_parsers.update(add_model_parsers(subparsers))
    command_parsers.update(add_release_parsers(subparsers))
    return CliParserBundle(parser=parser, command_parsers=command_parsers)
