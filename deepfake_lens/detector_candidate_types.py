from __future__ import annotations

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class DetectorCandidate:
    key: str
    name: str
    task: str
    adapter_target: str
    status: str
    priority: str
    source_url: str
    notes: list[str]
    media: tuple[str, ...] = ("image",)

    def to_json(self) -> dict[str, object]:
        from .detector_candidate_policy import (
            _candidate_profile_availability,
            _commercial_use_status_for_candidate,
            _dependency_status_for_candidate,
            _license_status_for_candidate,
        )
        from .image_detector_candidates import w3_candidate_metadata

        payload = asdict(self)
        status, reason, claim_ceiling = _candidate_profile_availability(self)
        license_status = _license_status_for_candidate(self)
        payload["profile_availability_status"] = status
        payload["profile_availability_reason"] = reason
        payload["license_status"] = license_status
        payload["commercial_use_status"] = _commercial_use_status_for_candidate(self)
        payload["dependency_status"] = _dependency_status_for_candidate(self)
        payload["claim_ceiling"] = claim_ceiling
        w3_metadata = w3_candidate_metadata(self.key)
        payload.update(w3_metadata)
        if w3_metadata and "claim_ceiling" not in " ".join(self.notes):
            payload["notes"] = [
                *[str(item) for item in payload["notes"]],
                f"claim_ceiling={payload['claim_ceiling']}; L3/L4 blocked until held-out gates pass.",
            ]
        return payload
