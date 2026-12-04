from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlencode

from deepfake_lens.reporting.web_payloads import _merge_payload


class ReportingWebPayloadMergeResourceTests(unittest.TestCase):
    def test_merge_rejects_more_than_32_reports_before_merge_reader(self) -> None:
        report_paths = [Path(f"report-{index}.json") for index in range(33)]
        query = urlencode({"report": [str(path) for path in report_paths]}, doseq=True)

        with patch(
            "deepfake_lens.reporting.web_payloads.merge_scan_reports",
            return_value={"merge": "called"},
        ) as merge_reader:
            payload = _merge_payload(query)

        self.assertEqual(payload.get("error"), "report_merge_limit_exceeded")
        merge_reader.assert_not_called()

    def test_merge_rejects_one_report_over_50_mib_before_merge_reader(self) -> None:
        with TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "oversized.json"
            with report_path.open("wb") as report_file:
                report_file.truncate(50 * 1024 * 1024 + 1)
            query = urlencode({"report": str(report_path)})

            with patch(
                "deepfake_lens.reporting.web_payloads.merge_scan_reports",
                return_value={"merge": "called"},
            ) as merge_reader:
                payload = _merge_payload(query)

        self.assertEqual(payload.get("error"), "report_merge_report_too_large")
        merge_reader.assert_not_called()

    def test_merge_rejects_reports_over_200_mib_aggregate_before_merge_reader(self) -> None:
        with TemporaryDirectory() as tmp:
            report_paths = [Path(tmp) / f"report-{index}.json" for index in range(5)]
            for report_path in report_paths:
                with report_path.open("wb") as report_file:
                    report_file.truncate(50 * 1024 * 1024)
            query = urlencode({"report": [str(path) for path in report_paths]}, doseq=True)

            with patch(
                "deepfake_lens.reporting.web_payloads.merge_scan_reports",
                return_value={"merge": "called"},
            ) as merge_reader:
                payload = _merge_payload(query)

        self.assertEqual(payload.get("error"), "report_merge_aggregate_too_large")
        merge_reader.assert_not_called()

    def test_merge_allows_bounded_reports_to_reach_merge_reader_once(self) -> None:
        with TemporaryDirectory() as tmp:
            report_path = Path(tmp) / "bounded.json"
            report_path.write_text("{}", encoding="utf-8")
            query = urlencode({"report": str(report_path)})
            expected = {"merge": {"source_report_count": 1}}

            with patch(
                "deepfake_lens.reporting.web_payloads.merge_scan_reports",
                return_value=expected,
            ) as merge_reader:
                payload = _merge_payload(query)

        self.assertEqual(payload, expected)
        merge_reader.assert_called_once_with([report_path])


if __name__ == "__main__":
    unittest.main()
