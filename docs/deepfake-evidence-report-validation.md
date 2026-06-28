# Deepfake Evidence Report Validation

Date: 2026-05-27

This note records the public-sample validation for the `deepfake_lens report` workflow. Downloaded media was kept under `/tmp/deepfake-lens-case-public-20260527` and is not committed. The latest rerun artifacts are under `/tmp/deepfake-lens-case-public-20260527/artifacts-current`.

## Public Sources

- Wikimedia Commons DALL-E 3 example image: https://commons.wikimedia.org/wiki/File:DALL-E_3_example_AI_generated_image.png
- Wikimedia Commons Boston Common photograph: https://commons.wikimedia.org/wiki/File:Boston_Common.jpg
- FaceForensics++ public sample GIF: https://github.com/ondyari/FaceForensics/blob/master/images/deepfakes.gif
- AIGC Detection Benchmark sample rows via `python -m deepfake_lens dataset-fetch --source aigc --rows 8`

## Results

| Sample | Local artifact | Verdict | Evidence summary | Hash prefix |
| --- | --- | --- | --- | --- |
| DALL-E 3 Wikimedia image | `/tmp/deepfake-lens-case-public-20260527/artifacts-current/dalle3/case.json` | `inconclusive`, score 25 | Weak square-resolution signal only; no embedded DALL-E provenance survived in the downloaded PNG. | `ea28b24027ef46af` |
| Boston Common real photo | `/tmp/deepfake-lens-case-public-20260527/artifacts-current/boston/case.json` | `inconclusive`, score 0 | No AI/manipulation evidence found. | `182b7c4f115bdaca` |
| FaceForensics++ sample GIF converted to mp4 | `/tmp/deepfake-lens-case-public-20260527/artifacts-current/deepfakes-video/case.json` | `inconclusive`, score 0 | Video pipeline succeeded with 33 extracted frames, but the current local pixel baseline did not detect the manipulation. | `b3c648c7f5dd2292` |
| AIGC fetched folder, 8 rows | `/tmp/deepfake-lens-case-public-20260527/artifacts-current/aigc-folder/case.json` | `inconclusive`, score 25 | Several weak pixel cards appeared, below threshold. | `492c00838e5db0a3` |

## Interpretation

The evidence-report layer works end to end for image, folder, and video targets: JSON, Markdown, HTML, input hashes, artifact paths, claim policy, frame extraction, and reproducibility metadata were produced.

The detector evidence remains conservative. Public known-AI or known-deepfake samples without preserved provenance or a stronger checkpoint can still report `inconclusive`. This is intentional for report language: weak local signals should not be inflated into a manipulation claim. Improving detection quality now requires a validated local checkpoint or video model plus held-out calibration.
