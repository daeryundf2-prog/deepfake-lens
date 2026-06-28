from __future__ import annotations

from pathlib import Path

from .public_data_hf_mappers import _map_defactify_row, _map_forgespectrum_row, _map_x_aigd_row
from .public_data_hf_rows_importer import _download_hf_image_rows_sample
from .public_data_manifest import write_public_sample_summary
from .public_data_types import (
    DEFACTIFY_DATASET,
    DEFACTIFY_DATASET_URL,
    FORGESPECTRUM_DATASET,
    FORGESPECTRUM_DATASET_URL,
    HF_ROWS_URL,
    HfImageRowsSummary,
    PUBLIC_DEFACTIFY_CSV_NAME,
    PUBLIC_DEFACTIFY_SOURCE_NAME,
    PUBLIC_FORGESPECTRUM_CSV_NAME,
    PUBLIC_FORGESPECTRUM_SOURCE_NAME,
    PUBLIC_X_AIGD_CSV_NAME,
    PUBLIC_X_AIGD_SOURCE_NAME,
    PublicDataSummary,
    X_AIGD_DATASET,
    X_AIGD_DATASET_URL,
)


def download_public_defactify_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    offset: int = 0,
    split: str = "validation",
    config: str = "default",
    rows_url: str = HF_ROWS_URL,
    timeout_seconds: float = 60.0,
    allow_local_urls: bool = False,
) -> HfImageRowsSummary:
    return _download_hf_image_rows_sample(
        output_root,
        dataset=DEFACTIFY_DATASET,
        dataset_url=DEFACTIFY_DATASET_URL,
        source_name=PUBLIC_DEFACTIFY_SOURCE_NAME,
        csv_name=PUBLIC_DEFACTIFY_CSV_NAME,
        rows=rows,
        offset=offset,
        split=split,
        config=config,
        rows_url=rows_url,
        timeout_seconds=timeout_seconds,
        allow_local_urls=allow_local_urls,
        mapper=_map_defactify_row,
    )


def write_public_defactify_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    write_public_sample_summary(path, payload)


def download_public_forgespectrum_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    offset: int = 0,
    split: str = "validation",
    config: str = "default",
    rows_url: str = HF_ROWS_URL,
    timeout_seconds: float = 60.0,
    allow_local_urls: bool = False,
) -> HfImageRowsSummary:
    return _download_hf_image_rows_sample(
        output_root,
        dataset=FORGESPECTRUM_DATASET,
        dataset_url=FORGESPECTRUM_DATASET_URL,
        source_name=PUBLIC_FORGESPECTRUM_SOURCE_NAME,
        csv_name=PUBLIC_FORGESPECTRUM_CSV_NAME,
        rows=rows,
        offset=offset,
        split=split,
        config=config,
        rows_url=rows_url,
        timeout_seconds=timeout_seconds,
        allow_local_urls=allow_local_urls,
        mapper=_map_forgespectrum_row,
    )


def write_public_forgespectrum_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    write_public_sample_summary(path, payload)


def download_public_x_aigd_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    offset: int = 0,
    split: str = "labeled_test",
    config: str = "default",
    rows_url: str = HF_ROWS_URL,
    timeout_seconds: float = 60.0,
    allow_local_urls: bool = False,
) -> HfImageRowsSummary:
    return _download_hf_image_rows_sample(
        output_root,
        dataset=X_AIGD_DATASET,
        dataset_url=X_AIGD_DATASET_URL,
        source_name=PUBLIC_X_AIGD_SOURCE_NAME,
        csv_name=PUBLIC_X_AIGD_CSV_NAME,
        rows=rows,
        offset=offset,
        split=split,
        config=config,
        rows_url=rows_url,
        timeout_seconds=timeout_seconds,
        allow_local_urls=allow_local_urls,
        mapper=_map_x_aigd_row,
    )


def write_public_x_aigd_sample_summary(path: Path | str, payload: PublicDataSummary) -> None:
    write_public_sample_summary(path, payload)
