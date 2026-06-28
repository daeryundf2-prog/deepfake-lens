from __future__ import annotations

import hashlib
import json
import math
from collections.abc import Mapping, Sequence
from pathlib import Path


CALIBRATION_CONTRACT_VERSION = "calibration-contract-v1"
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXTENSIONS = {".mp4", ".mov", ".m4v", ".avi", ".mkv", ".webm"}
AUDIO_EXTENSIONS = {".wav", ".flac", ".mp3", ".m4a", ".aac", ".ogg", ".opus"}


def file_sha256(path: Path | str | None) -> str:
    if path is None:
        return ""
    try:
        return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    except OSError:
        return ""


def load_json_mapping(path: Path | str | None) -> dict[str, object]:
    if path is None:
        return {}
    try:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return _mapping(payload)


def split_filter_id(split_filter: Sequence[str]) -> str:
    canonical = _normalized_split_filter(split_filter)
    if not canonical:
        canonical = ["all"]
    return f"sha256:{_canonical_sha256(canonical)[:16]}"


def build_calibration_contract(
    *,
    root: Path | str,
    manifest_path: Path | None,
    split_filter: Sequence[str],
    pixel_mode: str,
    model_path: Path | None,
    target_false_positive_rate: float,
    threshold: int,
    metrics: Mapping[str, object],
    threshold_operating_points: Sequence[object],
) -> dict[str, object]:
    manifest_hash = file_sha256(manifest_path)
    model_hash = file_sha256(model_path)
    normalized_split = _normalized_split_filter(split_filter)
    profile_id = _profile_id(model_path=model_path, pixel_mode=pixel_mode)
    metric_table_hash = _canonical_sha256({"metrics": _mapping(metrics), "threshold_operating_points": list(threshold_operating_points)})
    identity = {
        "manifest_sha256": manifest_hash,
        "split_filter": normalized_split,
        "media": _media_scope(root=Path(root), manifest_path=manifest_path),
        "pixel_mode": pixel_mode,
        "model_sha256": model_hash,
        "profile_id": profile_id,
        "target_false_positive_rate": target_false_positive_rate,
        "threshold": threshold,
        "metric_table_sha256": metric_table_hash,
    }
    return {
        "version": CALIBRATION_CONTRACT_VERSION,
        "root": str(Path(root)),
        "manifest_path": str(manifest_path) if manifest_path else "",
        "manifest_sha256": manifest_hash,
        "split_filter": normalized_split,
        "split_id": split_filter_id(normalized_split),
        "media": identity["media"],
        "pixel_mode": pixel_mode,
        "model_path": str(model_path) if model_path else "",
        "model_sha256": model_hash,
        "profile_id": profile_id,
        "target_false_positive_rate": target_false_positive_rate,
        "threshold": int(threshold),
        "metric_target": {"false_positive_rate": target_false_positive_rate},
        "metric_table_sha256": metric_table_hash,
        "confidence_intervals": _confidence_intervals(metrics),
        "deterministic_key": _canonical_sha256(identity),
    }


def extract_calibration_contract(payload: Mapping[str, object]) -> dict[str, object]:
    direct = _mapping(payload.get("calibration_contract"))
    if direct:
        return direct
    for key in ("calibration", "recommended_calibration"):
        nested = _mapping(payload.get(key))
        contract = _mapping(nested.get("calibration_contract"))
        if contract:
            return contract
    return {}


def calibration_status(
    payload_or_contract: Mapping[str, object],
    *,
    expected_manifest_path: Path | str | None = None,
    expected_split_filter: Sequence[str] | None = None,
    expected_pixel_mode: str | None = None,
    expected_model_path: Path | str | None = None,
    expected_profile_id: str | None = None,
    expected_target_false_positive_rate: float | None = None,
) -> dict[str, object]:
    contract = extract_calibration_contract(payload_or_contract)
    if not contract:
        contract = _mapping(payload_or_contract)
    if str(contract.get("version", "")) != CALIBRATION_CONTRACT_VERSION:
        return {"status": "missing", "reasons": ["calibration_contract_missing"]}
    manifest_path = str(contract.get("manifest_path", ""))
    expected = str(contract.get("manifest_sha256", ""))
    reasons: list[str] = []
    if expected_manifest_path is not None:
        expected_manifest = str(expected_manifest_path)
        if manifest_path and not _same_path(manifest_path, expected_manifest):
            reasons.append("manifest_path_mismatch")
        expected_manifest_hash = file_sha256(expected_manifest_path)
        if expected_manifest_hash and expected and expected_manifest_hash != expected:
            reasons.append("manifest_sha256_mismatch")
    if expected_split_filter is not None and _normalized_split_filter(expected_split_filter) != _sequence_of_strings(contract.get("split_filter")):
        reasons.append("split_filter_mismatch")
    if expected_pixel_mode is not None and str(contract.get("pixel_mode", "")) != expected_pixel_mode:
        reasons.append("pixel_mode_mismatch")
    if expected_model_path is not None:
        expected_model_hash = file_sha256(expected_model_path)
        if str(contract.get("model_sha256", "")) != expected_model_hash:
            reasons.append("model_sha256_mismatch")
    if expected_profile_id is not None and str(contract.get("profile_id", "")) != expected_profile_id:
        reasons.append("profile_id_mismatch")
    if expected_target_false_positive_rate is not None and _optional_float(contract.get("target_false_positive_rate")) != expected_target_false_positive_rate:
        reasons.append("target_false_positive_rate_mismatch")
    if not manifest_path:
        return {"status": "unverifiable", "reasons": ["manifest_path_missing"], "contract": contract}
    actual = file_sha256(manifest_path)
    if not actual:
        return {"status": "stale", "reasons": ["calibration_manifest_unreadable"], "expected_manifest_sha256": expected, "actual_manifest_sha256": "", "contract": contract}
    if expected and expected != actual:
        reasons.append("manifest_sha256_mismatch")
    if reasons:
        return {"status": "stale", "reasons": sorted(set(reasons)), "expected_manifest_sha256": expected, "actual_manifest_sha256": actual, "contract": contract}
    return {"status": "current", "reasons": [], "expected_manifest_sha256": expected, "actual_manifest_sha256": actual, "contract": contract}


def calibration_file_metadata(
    path: Path | str | None,
    *,
    expected_manifest_path: Path | str | None = None,
    expected_split_filter: Sequence[str] | None = None,
    expected_pixel_mode: str | None = None,
    expected_model_path: Path | str | None = None,
    expected_profile_id: str | None = None,
    expected_target_false_positive_rate: float | None = None,
) -> dict[str, object]:
    payload = load_json_mapping(path)
    threshold = _optional_int(payload.get("threshold"))
    contract = extract_calibration_contract(payload)
    status = (
        calibration_status(
            contract,
            expected_manifest_path=expected_manifest_path,
            expected_split_filter=expected_split_filter,
            expected_pixel_mode=expected_pixel_mode,
            expected_model_path=expected_model_path,
            expected_profile_id=expected_profile_id,
            expected_target_false_positive_rate=expected_target_false_positive_rate,
        )
        if contract
        else {"status": "missing", "reasons": ["calibration_contract_missing"]}
    )
    return {
        "loaded": bool(payload and threshold is not None),
        "path": str(path) if path else "",
        "threshold": threshold,
        "threshold_source": "calibration" if threshold is not None else "",
        "calibration_contract": contract,
        "calibration_status": status,
    }


def _media_scope(*, root: Path, manifest_path: Path | None) -> str:
    suffixes = _manifest_suffixes(manifest_path) if manifest_path else set()
    if not suffixes and root.exists():
        suffixes = {path.suffix.lower() for path in root.rglob("*") if path.is_file()}
    media = set()
    if suffixes & IMAGE_EXTENSIONS:
        media.add("image")
    if suffixes & VIDEO_EXTENSIONS:
        media.add("video")
    if suffixes & AUDIO_EXTENSIONS:
        media.add("audio")
    if len(media) == 1:
        return next(iter(media))
    if media:
        return "mixed"
    return "unknown"


def _manifest_suffixes(manifest_path: Path | None) -> set[str]:
    payload = load_json_mapping(manifest_path)
    records = _sequence(payload.get("records"))
    suffixes = set()
    for row in records:
        record = _mapping(row)
        suffix = Path(str(record.get("path", ""))).suffix.lower()
        if suffix:
            suffixes.add(suffix)
    return suffixes


def _profile_id(*, model_path: Path | None, pixel_mode: str) -> str:
    if model_path is None:
        return f"local-pixel:{pixel_mode}"
    payload = load_json_mapping(model_path)
    for key in ("profile_id", "candidate_key", "name", "model"):
        value = str(payload.get(key, "")).strip()
        if value:
            return value
    return model_path.stem


def _normalized_split_filter(split_filter: Sequence[str]) -> list[str]:
    return sorted({str(item).strip().lower() for item in split_filter if str(item).strip()})


def _same_path(left: str, right: str) -> bool:
    if left == right:
        return True
    try:
        return Path(left).expanduser().resolve(strict=False) == Path(right).expanduser().resolve(strict=False)
    except OSError:
        return False


def _confidence_intervals(metrics: Mapping[str, object]) -> dict[str, object]:
    false_positive = _optional_int(metrics.get("false_positive"))
    true_negative = _optional_int(metrics.get("true_negative"))
    if false_positive is None or true_negative is None:
        return {}
    denominator = false_positive + true_negative
    if denominator <= 0:
        return {}
    low, high = _wilson_interval(false_positive, denominator)
    return {"false_positive_rate_95ci": [low, high], "negative_samples": denominator}


def _wilson_interval(successes: int, total: int) -> tuple[float, float]:
    z = 1.959963984540054
    p = successes / total
    denom = 1.0 + z * z / total
    center = (p + z * z / (2.0 * total)) / denom
    margin = z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * total)) / total) / denom
    return max(0.0, center - margin), min(1.0, center + margin)


def _canonical_sha256(payload: object) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def _mapping(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        return {}
    return {str(key): item for key, item in value.items()}


def _sequence(value: object) -> list[object]:
    if not isinstance(value, Sequence) or isinstance(value, str):
        return []
    return list(value)


def _sequence_of_strings(value: object) -> list[str]:
    return _normalized_split_filter([str(item) for item in _sequence(value)])


def _optional_int(value: object) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return int(round(float(value)))
    except ValueError:
        return None


def _optional_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None
