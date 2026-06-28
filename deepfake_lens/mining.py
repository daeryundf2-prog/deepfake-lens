from __future__ import annotations

from pathlib import Path

from .hard_examples import build_hard_example_payload, write_hard_example_markdown_payload, write_hard_example_payload


def build_hard_example_report(
    *,
    eval_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    current_eval_path: Path | str | None = None,
    current_source_eval_path: Path | str | None = None,
    train_manifest_path: Path | str | None = None,
    calibration_manifest_path: Path | str | None = None,
    heldout_manifest_path: Path | str | None = None,
    max_cases: int = 100,
    public_pack: bool = False,
    label_source: str = "",
    license_name: str = "",
    source_permission: str = "",
    media_type: str = "",
    detector_profile: str = "",
) -> dict[str, object]:
    return build_hard_example_payload(
        eval_path=eval_path,
        source_eval_path=source_eval_path,
        current_eval_path=current_eval_path,
        current_source_eval_path=current_source_eval_path,
        train_manifest_path=train_manifest_path,
        calibration_manifest_path=calibration_manifest_path,
        heldout_manifest_path=heldout_manifest_path,
        max_cases=max_cases,
        public_pack=public_pack,
        label_source=label_source,
        license_name=license_name,
        source_permission=source_permission,
        media_type=media_type,
        detector_profile=detector_profile,
    )


def write_hard_example_report(
    path: Path | str,
    *,
    eval_path: Path | str | None = None,
    source_eval_path: Path | str | None = None,
    current_eval_path: Path | str | None = None,
    current_source_eval_path: Path | str | None = None,
    train_manifest_path: Path | str | None = None,
    calibration_manifest_path: Path | str | None = None,
    heldout_manifest_path: Path | str | None = None,
    max_cases: int = 100,
    public_pack: bool = False,
    label_source: str = "",
    license_name: str = "",
    source_permission: str = "",
    media_type: str = "",
    detector_profile: str = "",
) -> dict[str, object]:
    return write_hard_example_payload(
        path,
        eval_path=eval_path,
        source_eval_path=source_eval_path,
        current_eval_path=current_eval_path,
        current_source_eval_path=current_source_eval_path,
        train_manifest_path=train_manifest_path,
        calibration_manifest_path=calibration_manifest_path,
        heldout_manifest_path=heldout_manifest_path,
        max_cases=max_cases,
        public_pack=public_pack,
        label_source=label_source,
        license_name=license_name,
        source_permission=source_permission,
        media_type=media_type,
        detector_profile=detector_profile,
    )


def write_hard_example_markdown(path: Path | str, payload: dict[str, object]) -> None:
    write_hard_example_markdown_payload(path, payload)
