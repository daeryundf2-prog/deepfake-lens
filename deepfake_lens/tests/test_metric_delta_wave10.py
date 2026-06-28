from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from deepfake_lens.json_types import string_list
from scripts.deepfake_metric_delta import build_metric_delta_report


class MetricDeltaWave10Test(unittest.TestCase):
    def test_metric_delta_compares_legacy_image_rows_without_modality(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            baseline = root / "baseline.json"
            current = root / "current.json"
            _ = baseline.write_text(
                json.dumps(
                    {
                        "sample_counts": {"by_media_type": {"image": {"total": 4}}},
                        "rows": [
                            {
                                "name": "off+local",
                                "pixel_mode": "off",
                                "samples": 4,
                                "recall": 0.0,
                                "false_negative_rate": 1.0,
                                "equal_error_rate": 1.0,
                                "source_datasets": {"fixture-image": 4},
                                "audio_summary": {"samples": 0},
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            _ = current.write_text(
                json.dumps(
                    {
                        "rows": [
                            {
                                "modality": "image",
                                "samples": 24,
                                "recall": 1.0,
                                "false_negative_rate": 0.0,
                                "equal_error_rate": 0.0,
                            }
                        ]
                    }
                ),
                encoding="utf-8",
            )

            report = build_metric_delta_report(baseline, [current])

        self.assertEqual(report["baseline_sample_counts"], {"audio": 0.0, "image": 4.0, "video": 0.0})
        self.assertEqual(report["status"], "pass")
        improvement_kinds = string_list(report["improvement_kinds"])
        self.assertIn("recall", improvement_kinds)
        self.assertIn("false_negative_rate", improvement_kinds)
        self.assertIn("equal_error_rate", improvement_kinds)
