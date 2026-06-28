from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping

from .cli_benchmark_commands import dispatch_benchmark_commands
from .cli_data_catalog_commands import dispatch_data_catalog_commands
from .cli_data_quality_commands import dispatch_data_quality_commands
from .cli_dataset_manifest_commands import dispatch_dataset_manifest_commands
from .cli_eval_public_commands import dispatch_eval_public_commands
from .cli_media_commands import dispatch_media_commands
from .cli_model_commands import dispatch_model_commands
from .cli_release_commands import dispatch_release_commands
from .cli_scan_command import run_scan_command
from .cli_scan_report_commands import dispatch_scan_report_commands
from .cli_training_commands import dispatch_training_commands

CommandDispatcher = Callable[[argparse.Namespace, Mapping[str, argparse.ArgumentParser]], int | None]

_DISPATCHERS: tuple[CommandDispatcher, ...] = (
    dispatch_scan_report_commands,
    dispatch_data_catalog_commands,
    dispatch_data_quality_commands,
    dispatch_dataset_manifest_commands,
    dispatch_eval_public_commands,
    dispatch_benchmark_commands,
    dispatch_training_commands,
    dispatch_model_commands,
    dispatch_media_commands,
    dispatch_release_commands,
)


def dispatch_command(args: argparse.Namespace, parsers: Mapping[str, argparse.ArgumentParser]) -> int:
    for dispatcher in _DISPATCHERS:
        result = dispatcher(args, parsers)
        if result is not None:
            return result
    return run_scan_command(args, parsers)
