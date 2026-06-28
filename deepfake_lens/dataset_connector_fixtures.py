from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def build_dataset_connector_smoke_fixtures() -> dict[str, object]:
    return {
        "version": "deepfake-lens-dataset-connector-smoke-fixtures-v1",
        "generated_at": _utc_now(),
        "fixture_policy": {
            "redistributes_restricted_media": False,
            "records_are_placeholders": True,
            "purpose": "Validate manifest shape and policy gates without shipping dataset media.",
        },
        "fixtures": [
            _fixture("image", "genimage", "ai", "held-out", "png"),
            _fixture("video", "dfdc", "ai", "held-out", "mp4"),
            _fixture("audio", "asvspoof-2021-df", "ai", "held-out", "wav"),
            _fixture("c2pa", "c2pa-public-test-files", "provenance", "held-out", "jpg"),
            _fixture("evaluation-only", "mnw-witness", "ai", "hidden-final", "bin"),
        ],
    }


def write_dataset_connector_smoke_fixtures(path: Path | str) -> dict[str, object]:
    payload = build_dataset_connector_smoke_fixtures()
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _fixture(shape: str, source_key: str, label: str, split: str, suffix: str) -> dict[str, object]:
    return {
        "shape": shape,
        "source_key": source_key,
        "records": [
            {
                "path": f"smoke/{source_key}/{shape}-{label}.{suffix}.placeholder",
                "label": label,
                "split": split,
                "source": source_key,
                "source_label": source_key,
                "fingerprint": "0" * 64,
                "label_source": "connector-smoke-fixture",
                "license": "placeholder-no-media",
            }
        ],
    }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")
