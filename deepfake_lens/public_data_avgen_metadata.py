from __future__ import annotations

import urllib.parse

from .public_data_types import AVGEN_DATASET, PublicDataJsonObject, PublicDataJsonValue
from .public_data_values import _optional_int, _safe_path_part


def _avgen_tree_request_url(api_url: str, *, model: str, category: str) -> str:
    parsed = urllib.parse.urlparse(api_url)
    if parsed.scheme in {"file", "data"}:
        return api_url
    base = api_url.rstrip("/")
    dataset = urllib.parse.quote(AVGEN_DATASET, safe="/")
    path = urllib.parse.quote(f"{model}/{category}", safe="/")
    return f"{base}/{dataset}/tree/main/{path}?recursive=true"


def _hf_dataset_resolve_url(dataset: str, path: str) -> str:
    dataset_part = urllib.parse.quote(dataset, safe="/")
    path_part = urllib.parse.quote(path, safe="/")
    return f"https://huggingface.co/datasets/{dataset_part}/resolve/main/{path_part}?download=true"


def _avgen_video_candidates(tree: PublicDataJsonValue, *, model: str, category: str, max_video_bytes: int) -> list[PublicDataJsonObject]:
    if not isinstance(tree, list):
        return []
    prefix = f"{model}/{category}/"
    rows: list[PublicDataJsonObject] = []
    for row in tree:
        if not isinstance(row, dict):
            continue
        path = str(row.get("path") or "")
        size = _optional_int(row.get("size"))
        if row.get("type") != "file" or not path.lower().endswith(".mp4"):
            continue
        if not path.startswith(prefix):
            continue
        if size is not None and size > max_video_bytes:
            continue
        rows.append(
            {
                "path": path,
                "size": size,
                "download_url": str(row.get("download_url") or ""),
            }
        )
    return sorted(rows, key=lambda item: (_optional_int(item.get("size")) or 0, str(item.get("path") or "")))


def _clean_selector(value: str) -> str:
    return str(value).strip().strip("/")


def _avgen_provider(model: str) -> str:
    lowered = model.lower()
    if "sora" in lowered:
        return "OpenAI"
    if "veo" in lowered:
        return "Google"
    if "kling" in lowered:
        return "Kling AI"
    if "seedance" in lowered:
        return "ByteDance"
    if "wan" in lowered:
        return "Alibaba"
    if "ltx" in lowered:
        return "Lightricks/LTX"
    if "hunyuan" in lowered:
        return "Tencent"
    if "mova" in lowered:
        return "MOVA"
    if "ovi" in lowered:
        return "Ovi"
    return "unknown"


def _avgen_source_label(model: str) -> str:
    lowered = model.lower()
    if "sora" in lowered:
        return "openai-gpt-image-dalle-sora"
    if "veo" in lowered:
        return "google-imagen-gemini-veo"
    if "kling" in lowered:
        return "kling"
    if "seedance" in lowered:
        return "bytedance-seedance"
    if "wan" in lowered:
        return "alibaba-wan"
    if "ltx" in lowered:
        return "ltx-video"
    if "hunyuan" in lowered:
        return "tencent-hunyuan-video"
    if "mova" in lowered:
        return "mova-video"
    if "ovi" in lowered:
        return "ovi-video"
    return _safe_path_part(model).lower()


def _avgen_source_family(model: str) -> str:
    lowered = model.lower()
    if "sora" in lowered:
        return "openai-image-video"
    if "veo" in lowered:
        return "google-image-video"
    if "kling" in lowered or "seedance" in lowered or "wan" in lowered or "ltx" in lowered or "hunyuan" in lowered or "mova" in lowered or "ovi" in lowered:
        return "image-video-generator"
    return "video-generator"
