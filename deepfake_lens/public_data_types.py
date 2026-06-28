from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import NotRequired, TypeAlias, TypedDict


AIGC_DATASET = "TheKernel01/AIGC-Detection-Benchmark"
AIGC_DATASET_URL = f"https://huggingface.co/datasets/{AIGC_DATASET}"
DEFACTIFY_DATASET = "Rajarshi-Roy-research/Defactify_Image_Dataset"
DEFACTIFY_DATASET_URL = f"https://huggingface.co/datasets/{DEFACTIFY_DATASET}"
FORGESPECTRUM_DATASET = "hardiksharma6555/forgespectrum-114k"
FORGESPECTRUM_DATASET_URL = f"https://huggingface.co/datasets/{FORGESPECTRUM_DATASET}"
X_AIGD_DATASET = "Coxy7/X-AIGD"
X_AIGD_DATASET_URL = f"https://huggingface.co/datasets/{X_AIGD_DATASET}"
PROJECT1_DATASET = "legenduck/Project1-AI-Generated-Image-Detection-2026"
PROJECT1_DATASET_URL = f"https://huggingface.co/datasets/{PROJECT1_DATASET}"
PROJECT1_ZIP_URL = f"https://huggingface.co/datasets/{PROJECT1_DATASET}/resolve/main/processed.zip?download=true"
HF_ROWS_URL = "https://datasets-server.huggingface.co/rows"
HF_ROWS_BATCH_SIZE = 100
PUBLIC_AIGC_CSV_NAME = "aigc_rows.csv"
PUBLIC_AIGC_SOURCE_NAME = "AIGC-Detection-Benchmark"
PUBLIC_DEFACTIFY_CSV_NAME = "defactify_rows.csv"
PUBLIC_DEFACTIFY_SOURCE_NAME = "Defactify_Image_Dataset"
PUBLIC_FORGESPECTRUM_CSV_NAME = "forgespectrum_rows.csv"
PUBLIC_FORGESPECTRUM_SOURCE_NAME = "ForgeSpectrum-114K"
PUBLIC_X_AIGD_CSV_NAME = "x_aigd_rows.csv"
PUBLIC_X_AIGD_SOURCE_NAME = "X-AIGD"
PUBLIC_PROJECT1_CSV_NAME = "project1_rows.csv"
PUBLIC_PROJECT1_SOURCE_NAME = "Project1-AI-Generated-Image-Detection-2026"
AVGEN_DATASET = "microsoft/AVGen-Bench"
AVGEN_DATASET_URL = f"https://huggingface.co/datasets/{AVGEN_DATASET}"
HF_DATASET_API_URL = "https://huggingface.co/api/datasets"
PUBLIC_AVGEN_CSV_NAME = "avgen_video_rows.csv"
PUBLIC_AVGEN_SOURCE_NAME = "AVGen-Bench"
DEFAULT_AVGEN_MODELS = (
    "Kling_2.6",
    "LTX-2.3",
    "LTX-2",
    "MOVA_360p_Emu3.5",
    "MOVA_360p_NanoBanana_2",
    "Ovi_11",
    "Seedance_1.5_pro",
    "Seedance_2",
    "Sora_2",
    "Veo_3.1_fast",
    "Veo_3.1_quality",
    "Wan_2.2_HunyuanVideo-Foley",
    "Wan_2.6",
)
DEFAULT_AVGEN_CATEGORIES = ("animals", "cooking", "sports")
PUBLIC_FETCH_ALLOWED_SCHEMES = frozenset({"https"})
PUBLIC_FETCH_LOCAL_FIXTURE_SCHEMES = frozenset({"file"})
PUBLIC_FETCH_ALLOWED_HOSTS = frozenset({"huggingface.co", "datasets-server.huggingface.co"})
PUBLIC_FETCH_ALLOWED_HOST_SUFFIXES = (".huggingface.co", ".hf.co")

PublicDataJsonScalar: TypeAlias = str | int | float | bool | None
PublicDataJsonValue: TypeAlias = PublicDataJsonScalar | Sequence["PublicDataJsonValue"] | Mapping[str, "PublicDataJsonValue"]
PublicDataJsonObject: TypeAlias = dict[str, PublicDataJsonValue]
HfImageRowMapper: TypeAlias = Callable[[PublicDataJsonObject, PublicDataJsonValue], PublicDataJsonObject]


class PublicDataError(TypedDict):
    error: str
    stage: str
    row_idx: NotRequired[int]
    offset: NotRequired[int]
    rows: NotRequired[int]
    url: NotRequired[str]
    src: NotRequired[str]
    label: NotRequired[PublicDataJsonValue]
    member: NotRequired[str]
    model: NotRequired[str]
    category: NotRequired[str]
    path: NotRequired[str]


class PublicDataBaseSummary(TypedDict):
    version: str
    dataset: str
    dataset_url: str
    root: str
    csv: str
    source_note: str
    split: str
    downloaded: int
    errors: list[PublicDataError]
    commands: dict[str, str]


class HfImageRowsSummary(PublicDataBaseSummary):
    rows_url: str
    rows_urls: list[str]
    requested_rows: int
    offset: int
    labels: dict[str, int]
    generators: dict[str, int]
    extensions: dict[str, int]


class Project1Summary(PublicDataBaseSummary):
    zip_url: str
    requested_rows: int
    labels: dict[str, int]
    generators: dict[str, int]
    extensions: dict[str, int]


class AvgenVideoSummary(PublicDataBaseSummary):
    requested_models: list[str]
    requested_categories: list[str]
    per_model: int
    max_video_bytes: int
    bytes_downloaded: int
    models: dict[str, int]
    categories: dict[str, int]


PublicDataSummary: TypeAlias = HfImageRowsSummary | Project1Summary | AvgenVideoSummary
