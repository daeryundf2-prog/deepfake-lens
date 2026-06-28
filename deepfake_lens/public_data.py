from __future__ import annotations

from pathlib import Path

from . import public_data_fetching as _fetching
from .public_data_aigc import write_public_aigc_sample_summary
from .public_data_avgen import write_public_avgen_video_sample_summary
from .public_data_fetching import _download_bytes, _read_json_url, _read_url, _validate_public_fetch_url
from .public_data_hf_rows import (
    write_public_defactify_sample_summary,
    write_public_forgespectrum_sample_summary,
    write_public_x_aigd_sample_summary,
)
from .public_data_manifest import write_public_sample_summary
from .public_data_project1 import write_public_project1_sample_summary
from .public_data_types import (
    AIGC_DATASET,
    AIGC_DATASET_URL,
    AVGEN_DATASET,
    AVGEN_DATASET_URL,
    DEFAULT_AVGEN_CATEGORIES,
    DEFAULT_AVGEN_MODELS,
    DEFACTIFY_DATASET,
    DEFACTIFY_DATASET_URL,
    FORGESPECTRUM_DATASET,
    FORGESPECTRUM_DATASET_URL,
    HF_DATASET_API_URL,
    HF_ROWS_BATCH_SIZE,
    HF_ROWS_URL,
    HfImageRowMapper,
    HfImageRowsSummary,
    PROJECT1_DATASET,
    PROJECT1_DATASET_URL,
    PROJECT1_ZIP_URL,
    PUBLIC_AIGC_CSV_NAME,
    PUBLIC_AIGC_SOURCE_NAME,
    PUBLIC_AVGEN_CSV_NAME,
    PUBLIC_AVGEN_SOURCE_NAME,
    PUBLIC_DEFACTIFY_CSV_NAME,
    PUBLIC_DEFACTIFY_SOURCE_NAME,
    PUBLIC_FETCH_ALLOWED_HOST_SUFFIXES,
    PUBLIC_FETCH_ALLOWED_HOSTS,
    PUBLIC_FETCH_ALLOWED_SCHEMES,
    PUBLIC_FETCH_LOCAL_FIXTURE_SCHEMES,
    PUBLIC_FORGESPECTRUM_CSV_NAME,
    PUBLIC_FORGESPECTRUM_SOURCE_NAME,
    PUBLIC_PROJECT1_CSV_NAME,
    PUBLIC_PROJECT1_SOURCE_NAME,
    PUBLIC_X_AIGD_CSV_NAME,
    PUBLIC_X_AIGD_SOURCE_NAME,
    AvgenVideoSummary,
    Project1Summary,
    PublicDataBaseSummary,
    PublicDataError,
    PublicDataJsonObject,
    PublicDataJsonScalar,
    PublicDataJsonValue,
    PublicDataSummary,
    X_AIGD_DATASET,
    X_AIGD_DATASET_URL,
)
from .public_data_values import _safe_path_part

__all__ = [
    "AIGC_DATASET",
    "AIGC_DATASET_URL",
    "AVGEN_DATASET",
    "AVGEN_DATASET_URL",
    "DEFAULT_AVGEN_CATEGORIES",
    "DEFAULT_AVGEN_MODELS",
    "DEFACTIFY_DATASET",
    "DEFACTIFY_DATASET_URL",
    "FORGESPECTRUM_DATASET",
    "FORGESPECTRUM_DATASET_URL",
    "HF_DATASET_API_URL",
    "HF_ROWS_BATCH_SIZE",
    "HF_ROWS_URL",
    "HfImageRowMapper",
    "HfImageRowsSummary",
    "PROJECT1_DATASET",
    "PROJECT1_DATASET_URL",
    "PROJECT1_ZIP_URL",
    "PUBLIC_AIGC_CSV_NAME",
    "PUBLIC_AIGC_SOURCE_NAME",
    "PUBLIC_AVGEN_CSV_NAME",
    "PUBLIC_AVGEN_SOURCE_NAME",
    "PUBLIC_DEFACTIFY_CSV_NAME",
    "PUBLIC_DEFACTIFY_SOURCE_NAME",
    "PUBLIC_FETCH_ALLOWED_HOST_SUFFIXES",
    "PUBLIC_FETCH_ALLOWED_HOSTS",
    "PUBLIC_FETCH_ALLOWED_SCHEMES",
    "PUBLIC_FETCH_LOCAL_FIXTURE_SCHEMES",
    "PUBLIC_FORGESPECTRUM_CSV_NAME",
    "PUBLIC_FORGESPECTRUM_SOURCE_NAME",
    "PUBLIC_PROJECT1_CSV_NAME",
    "PUBLIC_PROJECT1_SOURCE_NAME",
    "PUBLIC_X_AIGD_CSV_NAME",
    "PUBLIC_X_AIGD_SOURCE_NAME",
    "AvgenVideoSummary",
    "Project1Summary",
    "PublicDataBaseSummary",
    "PublicDataError",
    "PublicDataJsonObject",
    "PublicDataJsonScalar",
    "PublicDataJsonValue",
    "PublicDataSummary",
    "X_AIGD_DATASET",
    "X_AIGD_DATASET_URL",
    "_download_bytes",
    "_read_json_url",
    "_read_url",
    "_safe_path_part",
    "_validate_public_fetch_url",
    "download_public_aigc_sample",
    "download_public_avgen_video_sample",
    "download_public_defactify_sample",
    "download_public_forgespectrum_sample",
    "download_public_project1_sample",
    "download_public_x_aigd_sample",
    "write_public_aigc_sample_summary",
    "write_public_avgen_video_sample_summary",
    "write_public_defactify_sample_summary",
    "write_public_forgespectrum_sample_summary",
    "write_public_project1_sample_summary",
    "write_public_sample_summary",
    "write_public_x_aigd_sample_summary",
]


def _sync_patchable_fetchers() -> None:
    _fetching._read_url = _read_url
    _fetching._read_json_url = _read_json_url
    _fetching._download_bytes = _download_bytes


def download_public_aigc_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    offset: int = 0,
    split: str = "test",
    config: str = "default",
    rows_url: str = HF_ROWS_URL,
    timeout_seconds: float = 60.0,
    allow_local_urls: bool = False,
) -> HfImageRowsSummary:
    from .public_data_aigc import download_public_aigc_sample as implementation

    _sync_patchable_fetchers()
    return implementation(output_root, rows=rows, offset=offset, split=split, config=config, rows_url=rows_url, timeout_seconds=timeout_seconds, allow_local_urls=allow_local_urls)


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
    from .public_data_hf_rows import download_public_defactify_sample as implementation

    _sync_patchable_fetchers()
    return implementation(output_root, rows=rows, offset=offset, split=split, config=config, rows_url=rows_url, timeout_seconds=timeout_seconds, allow_local_urls=allow_local_urls)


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
    from .public_data_hf_rows import download_public_forgespectrum_sample as implementation

    _sync_patchable_fetchers()
    return implementation(output_root, rows=rows, offset=offset, split=split, config=config, rows_url=rows_url, timeout_seconds=timeout_seconds, allow_local_urls=allow_local_urls)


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
    from .public_data_hf_rows import download_public_x_aigd_sample as implementation

    _sync_patchable_fetchers()
    return implementation(output_root, rows=rows, offset=offset, split=split, config=config, rows_url=rows_url, timeout_seconds=timeout_seconds, allow_local_urls=allow_local_urls)


def download_public_project1_sample(
    output_root: Path | str,
    *,
    rows: int = 100,
    split: str = "val",
    zip_url: str = PROJECT1_ZIP_URL,
    timeout_seconds: float = 120.0,
    allow_local_urls: bool = False,
) -> Project1Summary:
    from .public_data_project1 import download_public_project1_sample as implementation

    _sync_patchable_fetchers()
    return implementation(output_root, rows=rows, split=split, zip_url=zip_url, timeout_seconds=timeout_seconds, allow_local_urls=allow_local_urls)


def download_public_avgen_video_sample(
    output_root: Path | str,
    *,
    models: list[str] | tuple[str, ...] | None = None,
    categories: list[str] | tuple[str, ...] | None = None,
    per_model: int = 1,
    split: str = "test",
    api_url: str = HF_DATASET_API_URL,
    timeout_seconds: float = 120.0,
    max_video_bytes: int = 16 * 1024 * 1024,
    allow_local_urls: bool = False,
) -> AvgenVideoSummary:
    from .public_data_avgen import download_public_avgen_video_sample as implementation

    _sync_patchable_fetchers()
    return implementation(
        output_root,
        models=models,
        categories=categories,
        per_model=per_model,
        split=split,
        api_url=api_url,
        timeout_seconds=timeout_seconds,
        max_video_bytes=max_video_bytes,
        allow_local_urls=allow_local_urls,
    )
