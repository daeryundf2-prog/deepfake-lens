from __future__ import annotations

from .dataset_types import BLOCKED_SPLIT_ROLE_USES, REQUIRED_DISJOINT_SPLITS

def _split_role_permissions(split: str) -> dict[str, bool]:
    blocked = BLOCKED_SPLIT_ROLE_USES.get(split, set())
    return {
        "may_feed_training": "training" not in blocked and split == "train",
        "may_feed_threshold_tuning": "threshold_tuning" not in blocked and split == "calibration",
        "may_feed_model_selection": "model_selection" not in blocked and split == "test",
        "may_feed_hard_example_mining": "hard_example_mining" not in blocked and split == "hard-regression",
    }


def _split_role_policy() -> dict[str, object]:
    return {
        "required_disjoint_splits": REQUIRED_DISJOINT_SPLITS,
        "roles": ["train", "calibration", "test", "hidden-final"],
        "disjoint_key": "fingerprint",
        "path_label_source_allowed": False,
        "unlabeled_data_allowed": False,
        "required_fields": ["path", "media_type", "label", "split", "sha256", "source_dataset", "license", "citation_url"],
        "positive_required_fields": ["source_label"],
        "blocked_training_roles": {
            "training": ["evaluation-only", "hidden-final"],
            "threshold_tuning": ["evaluation-only", "hidden-final"],
            "model_selection": ["evaluation-only", "hidden-final"],
            "hard_example_mining": ["evaluation-only", "hidden-final"],
        },
        "claim_threshold_policy": "L3 requires >=100 positive and >=100 negative held-out samples per modality; L4 requires >=500 each plus independent review.",
    }
