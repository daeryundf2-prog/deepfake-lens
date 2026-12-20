import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.util import find_spec
from pathlib import Path

from deepfake_lens.datasets import discover_dataset, write_robustness_plan


@unittest.skipUnless(find_spec("numpy") and find_spec("PIL"), "requires numpy and Pillow")
class RobustnessVariantsTest(unittest.TestCase):
    def test_preserves_splits_labels_and_same_stem_files(self) -> None:
        from PIL import Image
        from scripts.build_robustness_variants import main

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "dataset"
            samples = [
                "train/ai/studio/sample.png",
                "train/ai/studio/sample.jpg",
                "test/ai/studio/sample.png",
                "val/real/studio/sample.png",
            ]
            for index, name in enumerate(samples):
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                Image.new("RGB", (8, 8), (index * 50, 0, 0)).save(path)
            plan = Path(tmp) / "plan.json"
            write_robustness_plan(root, plan)

            for option, source in (("--root", root), ("--plan", plan)):
                with self.subTest(option=option):
                    out = Path(tmp) / option
                    with redirect_stdout(io.StringIO()) as stdout:
                        status = main([option, str(source), "--out", str(out), "--transforms", "resize_50,jpeg_q75"])
                    self.assertEqual(status, 0)
                    summary, records = discover_dataset(out)
                    self.assertEqual(summary.total, json.loads(stdout.getvalue())["written"])
                    self.assertEqual(summary.splits, {"train": 4, "test": 2, "val": 2})
                    self.assertEqual((summary.positive, summary.negative), (6, 2))
                    self.assertEqual(
                        {Path(record.path).relative_to(out) for record in records},
                        {Path(transform) / (name + suffix)
                         for transform, suffix in (("resize_50", ".png"), ("jpeg_q75", ".jpg"))
                         for name in samples},
                    )
