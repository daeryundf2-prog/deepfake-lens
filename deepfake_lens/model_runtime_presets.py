from __future__ import annotations

from .model_runtime_audio_presets import AUDIO_RUNTIME_PRESETS
from .model_runtime_image_core_presets import IMAGE_CORE_RUNTIME_PRESETS
from .model_runtime_image_research_presets import IMAGE_RESEARCH_RUNTIME_PRESETS

RUNTIME_PRESETS: dict[str, dict[str, object]] = {
    **AUDIO_RUNTIME_PRESETS,
    **IMAGE_CORE_RUNTIME_PRESETS,
    **IMAGE_RESEARCH_RUNTIME_PRESETS,
}
