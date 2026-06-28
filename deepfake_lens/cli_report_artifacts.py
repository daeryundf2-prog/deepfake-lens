from __future__ import annotations

from .cli_shared import *

def _write_claim_artifact_bundle(output_dir: Path, artifacts: dict[str, Path | None]) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, object]] = []
    manifest: dict[str, object] = {
        "version": "deepfake-lens-claim-artifact-bundle-v1",
        "artifacts": rows,
    }
    for name, source in artifacts.items():
        if source is None:
            continue
        source_path = Path(source)
        if not source_path.exists() or not source_path.is_file():
            continue
        target = output_dir / name
        if source_path.resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source_path, target)
        rows.append(
            {
                "name": name,
                "path": str(target),
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "size_bytes": target.stat().st_size,
            }
        )
    (output_dir / "sha256-manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _scan_json_evidence_report(
    scan_json: Path,
    evidence_dir: Path | None,
    *,
    source_target: Path | None,
    include_original_media: bool,
    redact_paths: bool,
    strict_redaction: bool,
) -> dict[str, object]:
    raw_scan = scan_json.read_bytes()
    scan_payload = json.loads(raw_scan.decode("utf-8"))
    if not isinstance(scan_payload, dict):
        raise ValueError("scan JSON must contain an object")
    summary = scan_payload.get("summary", {}) if isinstance(scan_payload.get("summary"), dict) else {}
    package_root = evidence_dir or scan_json.parent
    scan_hash = hashlib.sha256(raw_scan).hexdigest()
    source_media_policy = _scan_json_source_media_policy(
        source_target,
        package_root,
        include_original_media=include_original_media,
    )
    payload: dict[str, object] = {
        "version": "deepfake-lens-scan-evidence-report-v1",
        "case_id": f"dfl-scan-{scan_hash[:12]}",
        "redact_paths": redact_paths,
        "strict_redaction": strict_redaction,
        "redaction_policy": _redaction_policy(redact_paths=redact_paths, strict_redaction=strict_redaction),
        "scan_json": {
            "path": str(scan_json),
            "sha256": scan_hash,
            "size_bytes": len(raw_scan),
        },
        "summary": summary,
        "scan": scan_payload,
        "source_media_policy": source_media_policy,
    }
    payload["claim_consistency"] = build_support_claim_consistency(payload)
    return payload


def _redaction_policy(*, redact_paths: bool, strict_redaction: bool) -> str:
    if strict_redaction:
        return "strict_path_and_basename"
    if redact_paths:
        return "path_only"
    return "none"


def _scan_json_source_media_policy(source_target: Path | None, package_root: Path, *, include_original_media: bool) -> dict[str, object]:
    media_root = package_root / "original-media"
    if not include_original_media:
        return {
            "include_original_media": False,
            "mode": "hashes_only",
            "original_media_root": str(media_root),
            "copied_originals": [],
            "notes": [
                "Default shareable packages record hashes and derived artifacts without copying original media.",
                "Original files are copied only when --include-original-media is explicitly passed.",
            ],
        }
    if source_target is None:
        raise ValueError("--include-original-media requires a source target")
    copied_originals = _copy_cli_original_media(source_target, media_root)
    return {
        "include_original_media": True,
        "mode": "copied_to_evidence_package",
        "original_media_root": str(media_root),
        "copied_originals": copied_originals,
        "notes": ["Original files were copied because --include-original-media was explicitly passed."],
    }


def _write_scan_evidence_package(evidence_dir: Path, scan_json: Path, report_json: Path, payload: dict[str, object]) -> None:
    evidence_dir.mkdir(parents=True, exist_ok=True)
    artifacts = {
        "scan.json": scan_json,
        "case-report.json": report_json,
    }
    rows: list[dict[str, object]] = []
    for name, source in artifacts.items():
        target = evidence_dir / name
        if source.resolve() != target.resolve():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
        rows.append(
            {
                "name": name,
                "path": str(target),
                "sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
                "size_bytes": target.stat().st_size,
            }
        )
    manifest = {
        "version": "deepfake-lens-evidence-package-v1",
        "case_id": payload.get("case_id", ""),
        "source_media_policy": payload.get("source_media_policy", {}),
        "artifacts": rows,
    }
    manifest_path = evidence_dir / "evidence-package-manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _copy_cli_original_media(source_target: Path, media_root: Path) -> list[dict[str, object]]:
    media_root.mkdir(parents=True, exist_ok=True)
    files = [source_target] if source_target.is_file() else [path for path in sorted(source_target.rglob("*")) if path.is_file()]
    records: list[dict[str, object]] = []
    for source in files:
        relative = source.name if source_target.is_file() else source.relative_to(source_target).as_posix()
        destination = media_root / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
        records.append(
            {
                "relative_path": relative,
                "path": str(destination),
                "sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                "size_bytes": source.stat().st_size,
            }
        )
    return records
