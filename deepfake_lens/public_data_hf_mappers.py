from __future__ import annotations

import urllib.parse

from .public_data_types import PublicDataJsonObject, PublicDataJsonValue
from .public_data_values import _optional_int, _safe_path_part


def _map_defactify_row(row: PublicDataJsonObject, features: PublicDataJsonValue) -> PublicDataJsonObject:
    del features
    image = row.get("Image", {})
    label_a = _optional_int(row.get("Label_A"))
    label_b = _optional_int(row.get("Label_B"))
    label = "real" if label_a == 0 else "ai" if label_a == 1 else "unknown"
    generator_map = {
        0: "Real",
        1: "SD21",
        2: "SDXL",
        3: "SD3",
        4: "DALLE3",
        5: "Midjourney6",
    }
    generator = generator_map.get(label_b if label_b is not None else -1, "unknown-generator")
    return {
        "image": image,
        "label": label,
        "generator": generator if label == "ai" else "Real",
        "source_label": "real-camera" if label == "real" else _safe_path_part(generator).lower(),
        "source_family": "real" if label == "real" else "image-generator",
    }


def _map_forgespectrum_row(row: PublicDataJsonObject, features: PublicDataJsonValue) -> PublicDataJsonObject:
    del features
    image = row.get("image", {})
    src = str(image.get("src", "")) if isinstance(image, dict) else ""
    lowered = src.lower()
    if "/real/" in lowered or "/wildforge/real/" in lowered:
        label = "real"
    elif "/fake/" in lowered or "/wildforge/fake/" in lowered:
        label = "ai"
    else:
        return {"error": "could not infer real/fake label from ForgeSpectrum image path"}
    path_parts = [urllib.parse.unquote(part) for part in urllib.parse.urlparse(src).path.split("/") if part]
    generator = "Real"
    if label == "ai":
        lowered_parts = [part.lower() for part in path_parts]
        for marker in ("fake",):
            if marker in lowered_parts:
                marker_index = lowered_parts.index(marker)
                if marker_index + 2 < len(path_parts):
                    generator = path_parts[marker_index + 2]
                elif marker_index + 1 < len(path_parts):
                    generator = path_parts[marker_index + 1]
                break
    return {
        "image": image,
        "label": label,
        "generator": generator,
        "source_label": "real-camera" if label == "real" else _safe_path_part(generator).lower(),
        "source_family": "real" if label == "real" else "image-generator",
    }


def _map_x_aigd_row(row: PublicDataJsonObject, features: PublicDataJsonValue) -> PublicDataJsonObject:
    del features
    image = row.get("image", {})
    generator = str(row.get("generator") or "unknown-generator")
    uid = str(row.get("uid") or "")
    labels = row.get("labels", [])
    artifact_labels: list[str] = []
    if isinstance(labels, list):
        for item in labels:
            if isinstance(item, dict) and item.get("label"):
                artifact_labels.append(str(item["label"]))
    return {
        "image": image,
        "label": "ai",
        "generator": generator,
        "source_label": _safe_path_part(generator).lower(),
        "source_family": "image-generator",
        "uid": uid,
        "artifact_labels": ";".join(sorted(set(artifact_labels))),
    }
