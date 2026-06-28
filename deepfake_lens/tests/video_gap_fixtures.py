from __future__ import annotations

from pathlib import Path


def video_plan_and_eval(
    root: Path,
    labels: list[tuple[str, str]],
    *,
    frames_per_video: int = 3,
) -> tuple[dict[str, object], dict[str, object]]:
    items: list[dict[str, object]] = []
    rows: list[dict[str, object]] = []
    for name, label in labels:
        frame_dir = root / "frames" / name
        items.append(
            {
                "path": str(root / "videos" / f"{name}.mp4"),
                "label": label,
                "split": "held-out",
                "source": "fixture-video",
                "generator": "fixture-generator" if label == "ai" else "camera",
                "source_label": "fixture-generator" if label == "ai" else "real-camera",
                "frame_dir": str(frame_dir),
                "sampling_policy": {
                    "strategy": "bounded_fixture_frames",
                    "max_frames_per_video": frames_per_video,
                    "bounded": True,
                },
                "limitations": [],
            }
        )
        score = 90 if label == "ai" else 10
        predicted = "ai" if label == "ai" else "real"
        for frame_index in range(1, frames_per_video + 1):
            rows.append(
                {
                    "path": str(frame_dir / f"frame-{frame_index:06d}.png"),
                    "label": label,
                    "split": "held-out",
                    "score": score,
                    "predicted": predicted,
                    "correct": True,
                    "video_frame_index": frame_index,
                }
            )
    return (
        {
            "version": "video-frame-plan-v1",
            "root": str(root),
            "output_root": str(root / "frames"),
            "sample_every_seconds": 1.0,
            "max_frames_per_video": frames_per_video,
            "input_mode": "video_file",
            "claim_ceiling": "L3",
            "items": items,
        },
        {
            "threshold": 67,
            "threshold_source": "fixture_heldout_video",
            "items": rows,
        },
    )
