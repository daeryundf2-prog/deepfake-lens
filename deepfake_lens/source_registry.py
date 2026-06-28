from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict


class AISourceProfileJson(TypedDict):
    key: str
    label: str
    family: str
    media: list[str]
    markers: list[str]
    weak_markers: list[str]
    response_guidance: list[str]
    provenance_checks: list[str]
    source_urls: list[str]


class AISourceAttributionMethodJson(TypedDict):
    key: str
    label: str
    media: list[str]
    evidence_type: str
    confidence_band: str
    required_inputs: list[str]
    implementation_steps: list[str]
    claim_boundary: str
    failure_modes: list[str]
    source_urls: list[str]


class AISourceRegistryFilters(TypedDict):
    query: str | None
    media: str | None


class AISourceProfilesReport(TypedDict):
    version: str
    count: int
    filters: AISourceRegistryFilters
    profiles: list[AISourceProfileJson]


class AISourceAttributionMethodsReport(TypedDict):
    version: str
    count: int
    filters: AISourceRegistryFilters
    methods: list[AISourceAttributionMethodJson]
    notes: list[str]


class AISourceProfileHit(TypedDict):
    field: str
    marker: str
    context: str
    score: float


class AISourceProfileMatch(TypedDict):
    key: str
    label: str
    family: str
    confidence: str
    reasons: list[str]
    response_guidance: list[str]
    provenance_checks: list[str]
    hits: list[AISourceProfileHit]


@dataclass(frozen=True)
class AISourceProfile:
    key: str
    label: str
    family: str
    media: tuple[str, ...]
    markers: tuple[str, ...]
    weak_markers: tuple[str, ...]
    response_guidance: tuple[str, ...]
    provenance_checks: tuple[str, ...]
    source_urls: tuple[str, ...] = ()

    def to_json(self) -> AISourceProfileJson:
        return {
            "key": self.key,
            "label": self.label,
            "family": self.family,
            "media": list(self.media),
            "markers": list(self.markers),
            "weak_markers": list(self.weak_markers),
            "response_guidance": list(self.response_guidance),
            "provenance_checks": list(self.provenance_checks),
            "source_urls": list(self.source_urls),
        }


@dataclass(frozen=True)
class AISourceAttributionMethod:
    key: str
    label: str
    media: tuple[str, ...]
    evidence_type: str
    confidence_band: str
    required_inputs: tuple[str, ...]
    implementation_steps: tuple[str, ...]
    claim_boundary: str
    failure_modes: tuple[str, ...]
    source_urls: tuple[str, ...] = ()

    def to_json(self) -> AISourceAttributionMethodJson:
        return {
            "key": self.key,
            "label": self.label,
            "media": list(self.media),
            "evidence_type": self.evidence_type,
            "confidence_band": self.confidence_band,
            "required_inputs": list(self.required_inputs),
            "implementation_steps": list(self.implementation_steps),
            "claim_boundary": self.claim_boundary,
            "failure_modes": list(self.failure_modes),
            "source_urls": list(self.source_urls),
        }


@dataclass(frozen=True)
class _AISourceProfileCandidate:
    profile: AISourceProfile
    score: float
    confidence: str
    hits: list[AISourceProfileHit]


AI_SOURCE_PROFILES: tuple[AISourceProfile, ...] = (
    AISourceProfile(
        key="comfyui",
        label="ComfyUI 추정",
        family="local-diffusion-workflow",
        media=("image",),
        markers=("comfyui", "ksampler", "checkpointloadersimple", "loraloader", "widgets_values", "class_type"),
        weak_markers=("workflow", "nodes", "vae decode"),
        response_guidance=(
            "PNG workflow/prompt JSON을 보존하고 ComfyUI 그래프를 별도 파일로 추출하세요.",
            "checkpoint, LoRA, sampler, seed, denoise 값을 manifest의 generator/source 필드에 기록하세요.",
        ),
        provenance_checks=("png.workflow", "png.prompt", "ComfyUI graph JSON"),
        source_urls=("https://docs.comfy.org/",),
    ),
    AISourceProfile(
        key="stable-diffusion-a1111",
        label="Stable Diffusion / A1111 추정",
        family="local-diffusion",
        media=("image",),
        markers=("stable diffusion", "stable-diffusion", "sdxl", "automatic1111", "a1111", "sd-webui", "negative prompt", "cfg scale", "model hash"),
        weak_markers=("stable diffusion xl", "sd 1.5", "steps:", "sampler:", "seed:", "model:", "lora"),
        response_guidance=(
            "A1111 parameters 원문, checkpoint/model hash, seed, sampler, CFG 값을 보존하세요.",
            "동일 seed 재생성 가능성을 확인하고 모델 라이선스를 별도로 기록하세요.",
        ),
        provenance_checks=("png.parameters", "model hash", "generation parameters"),
        source_urls=("https://github.com/AUTOMATIC1111/stable-diffusion-webui",),
    ),
    AISourceProfile(
        key="flux-bfl",
        label="Flux / Black Forest Labs 추정",
        family="diffusion-image-editing",
        media=("image",),
        markers=("flux.1", "flux 1", "flux", "black forest labs", "bfl", "kontext"),
        weak_markers=("schnell", "dev", "pro"),
        response_guidance=(
            "FLUX/Black Forest Labs 모델명과 dev/pro/schnell/Kontext 계열 여부를 기록하세요.",
            "편집형 결과라면 원본 입력 이미지와 편집 프롬프트를 함께 보존하세요.",
        ),
        provenance_checks=("metadata model name", "sidecar source", "folder/source manifest"),
        source_urls=("https://bfl.ai/models/flux-kontext", "https://docs.bfl.ai/"),
    ),
    AISourceProfile(
        key="openai-gpt-image-dalle-sora",
        label="OpenAI GPT Image/DALL-E/Sora 추정",
        family="openai-image-video",
        media=("image", "video", "text"),
        markers=("gpt-image-1", "gpt image", "dall-e", "dalle", "sora", "chatgpt", "openai", "openai-api"),
        weak_markers=("c2pa", "synthid", "content credentials"),
        response_guidance=(
            "Content Credentials/C2PA와 SynthID/OpenAI provenance 단서를 우선 확인하세요.",
            "ChatGPT/API/Sora export 여부와 생성/편집 프롬프트 기록을 분리해 보존하세요.",
        ),
        provenance_checks=("C2PA manifest", "SynthID", "OpenAI export metadata", "visible Sora watermark"),
        source_urls=("https://help.openai.com/en/articles/8912793-c2pa-in-images", "https://platform.openai.com/docs/guides/images/image-generation"),
    ),
    AISourceProfile(
        key="google-imagen-gemini-veo",
        label="Google Imagen/Gemini/Veo 추정",
        family="google-image-video",
        media=("image", "video", "text"),
        markers=("imagen", "gemini", "veo", "google ai studio", "vertex ai", "nano banana"),
        weak_markers=("synthid", "flow", "whisk"),
        response_guidance=(
            "SynthID/Google provenance 단서와 Gemini/Imagen/Veo 모델명을 분리해 기록하세요.",
            "Vertex AI, Gemini 앱, Flow/Whisk 등 생성 경로를 manifest source 필드에 남기세요.",
        ),
        provenance_checks=("SynthID", "Google export metadata", "Vertex AI generation record"),
        source_urls=("https://cloud.google.com/vertex-ai/generative-ai/docs/image/overview",),
    ),
    AISourceProfile(
        key="midjourney-niji",
        label="Midjourney/Niji 추정",
        family="closed-image-generator",
        media=("image",),
        markers=("midjourney", "niji", "--ar", "--stylize", "--style raw", "--sref", "--cref"),
        weak_markers=("mj", "upscale", "variation"),
        response_guidance=(
            "Discord/web job id, prompt, version, style reference, character reference를 별도 기록하세요.",
            "이미지 자체 메타데이터가 제거되는 경우가 많으므로 계정 export/게시 맥락을 함께 확인하세요.",
        ),
        provenance_checks=("job id", "prompt export", "Discord/web generation context"),
        source_urls=("https://docs.midjourney.com/",),
    ),
    AISourceProfile(
        key="adobe-firefly",
        label="Adobe Firefly 추정",
        family="commercial-image-video",
        media=("image", "video"),
        markers=("adobe firefly", "firefly", "photoshop generative fill", "generative fill"),
        weak_markers=("content credentials", "adobe"),
        response_guidance=(
            "Adobe Content Credentials와 편집/생성 이력의 C2PA manifest를 확인하세요.",
            "Firefly 순수 생성인지 Photoshop/Express 편집인지 구분해 기록하세요.",
        ),
        provenance_checks=("Content Credentials", "Adobe C2PA manifest", "Photoshop history"),
        source_urls=("https://www.adobe.com/products/firefly.html",),
    ),
    AISourceProfile(
        key="ideogram",
        label="Ideogram 추정",
        family="closed-image-generator",
        media=("image",),
        markers=("ideogram", "ideogram.ai"),
        weak_markers=("magic prompt",),
        response_guidance=(
            "텍스트 렌더링 중심 이미지인지 확인하고 prompt/export 기록을 보존하세요.",
            "로고/문자 이미지라면 OCR 텍스트와 함께 검토하세요.",
        ),
        provenance_checks=("Ideogram export", "prompt record", "OCR text sidecar"),
        source_urls=("https://ideogram.ai/",),
    ),
    AISourceProfile(
        key="runway-gen",
        label="Runway Gen 계열 추정",
        family="image-video-generator",
        media=("image", "video"),
        markers=("runway", "gen-4", "gen 4", "gen-4.5", "gen 4.5", "runwayml"),
        weak_markers=("image to video", "text to video"),
        response_guidance=(
            "Runway 프로젝트 export, reference image, keyframe, prompt를 같이 보존하세요.",
            "영상은 frame scan과 temporal 명령으로 장면별 일관성을 추가 확인하세요.",
        ),
        provenance_checks=("Runway export metadata", "project id", "reference image/keyframe record"),
        source_urls=("https://help.runwayml.com/",),
    ),
    AISourceProfile(
        key="kling",
        label="Kling AI 추정",
        family="image-video-generator",
        media=("image", "video"),
        markers=("kling", "kling ai", "kuaishou", "kling 2", "kling 3"),
        weak_markers=("image 3.0", "video 3.0", "omni"),
        response_guidance=(
            "Kling 버전, image/video/omni 경로, reference asset을 manifest에 기록하세요.",
            "영상 결과는 오디오/입모양/장면 전환 단서를 temporal review에 포함하세요.",
        ),
        provenance_checks=("Kling export metadata", "project/source record", "visible watermark"),
        source_urls=("https://kling.ai/",),
    ),
    AISourceProfile(
        key="bytedance-seedance",
        label="ByteDance Seedance 추정",
        family="image-video-generator",
        media=("video",),
        markers=("seedance", "seedance 1.5", "seedance_1.5", "seedance 2", "seedance_2", "bytedance", "dreamina"),
        weak_markers=("text to video", "image to video"),
        response_guidance=(
            "Seedance 버전, 입력 이미지/프롬프트, 생성 플랫폼 기록을 sidecar나 manifest에 보존하세요.",
            "AVGen/FakeParts 같은 공개 벤치마크 샘플은 모델 폴더명과 원본 HF path를 함께 기록하세요.",
        ),
        provenance_checks=("platform export metadata", "dataset/source sidecar", "visible watermark"),
        source_urls=("https://huggingface.co/datasets/microsoft/AVGen-Bench",),
    ),
    AISourceProfile(
        key="alibaba-wan",
        label="Alibaba Wan 계열 추정",
        family="open-video-generator",
        media=("video",),
        markers=("wan", "wan 2", "wan_2", "wan2", "wan 2.1", "wan_21", "wan 2.2", "wan_2.2", "wan 2.6", "wan_2.6", "alibaba"),
        weak_markers=("hunyuanvideo-foley", "tongyi"),
        response_guidance=(
            "Wan 모델 버전과 text/image-to-video 입력 조건을 분리해 기록하세요.",
            "로컬 오픈 모델 산출물은 checkpoint, commit, seed, inference script까지 재현성 패키지에 포함하세요.",
        ),
        provenance_checks=("model folder/source sidecar", "inference config", "checkpoint/version record"),
        source_urls=("https://github.com/Wan-Video/Wan2.1", "https://huggingface.co/datasets/microsoft/AVGen-Bench"),
    ),
    AISourceProfile(
        key="ltx-video",
        label="LTX Video 추정",
        family="open-video-generator",
        media=("video",),
        markers=("ltx-video", "ltxvideo", "ltx video", "ltx-2", "ltx_2", "ltx-2.3", "ltx_2.3", "lightricks"),
        weak_markers=("image to video", "text to video"),
        response_guidance=(
            "LTX 계열 버전, inference 설정, reference image 여부를 기록하세요.",
            "공개 벤치마크 샘플은 모델 폴더명만으로 탐지 근거를 만들지 말고 검증 label/source_label로만 사용하세요.",
        ),
        provenance_checks=("model folder/source sidecar", "inference config", "project/source record"),
        source_urls=("https://huggingface.co/datasets/microsoft/AVGen-Bench",),
    ),
    AISourceProfile(
        key="tencent-hunyuan-video",
        label="Tencent HunyuanVideo 추정",
        family="open-video-generator",
        media=("video",),
        markers=("hunyuanvideo", "hunyuan video", "hunyuan-video", "tencent"),
        weak_markers=("foley", "text to video"),
        response_guidance=(
            "HunyuanVideo 버전, 오디오/Foley 결합 여부, inference 설정을 같이 기록하세요.",
            "영상은 프레임 점수와 temporal consistency를 별도 evidence로 보존하세요.",
        ),
        provenance_checks=("model folder/source sidecar", "inference config", "audio/video generation record"),
        source_urls=("https://github.com/Tencent-Hunyuan/HunyuanVideo", "https://huggingface.co/datasets/microsoft/AVGen-Bench"),
    ),
    AISourceProfile(
        key="mova-video",
        label="MOVA 계열 추정",
        family="image-video-generator",
        media=("video",),
        markers=("mova", "mova_360p", "emu3.5", "nanobanana", "nano banana"),
        weak_markers=("360p", "audio-video benchmark"),
        response_guidance=(
            "MOVA 세부 모델명과 benchmark prompt/category를 manifest에 남기세요.",
            "공개 벤치마크에서 온 파일은 탐지 성능 검증용으로만 사용하고 원본 경로/해시를 보존하세요.",
        ),
        provenance_checks=("dataset/source sidecar", "benchmark folder", "prompt/category record"),
        source_urls=("https://huggingface.co/datasets/microsoft/AVGen-Bench",),
    ),
    AISourceProfile(
        key="ovi-video",
        label="Ovi 영상 생성 모델 추정",
        family="image-video-generator",
        media=("video",),
        markers=("ovi", "ovi_11", "ovi 11"),
        weak_markers=("audio-video benchmark",),
        response_guidance=(
            "Ovi 모델명, prompt/category, 원본 dataset path를 sidecar에 기록하세요.",
            "영상 모델명은 folder/provenance 근거와 프레임 기반 탐지 근거를 분리해 보고하세요.",
        ),
        provenance_checks=("dataset/source sidecar", "benchmark folder", "prompt/category record"),
        source_urls=("https://huggingface.co/datasets/microsoft/AVGen-Bench",),
    ),
    AISourceProfile(
        key="luma-dream-machine-ray",
        label="Luma Dream Machine/Ray 추정",
        family="image-video-generator",
        media=("image", "video"),
        markers=("luma", "dream machine", "ray2", "ray 2"),
        weak_markers=("luma ai",),
        response_guidance=(
            "Luma/Ray 모델명, 입력 이미지, prompt, camera motion 설정을 보존하세요.",
            "영상은 frame scan과 temporal consistency 결과를 함께 보세요.",
        ),
        provenance_checks=("Luma export metadata", "project/source record"),
        source_urls=("https://lumalabs.ai/",),
    ),
    AISourceProfile(
        key="pika",
        label="Pika 추정",
        family="image-video-generator",
        media=("image", "video"),
        markers=("pika", "pika labs", "pika 2"),
        weak_markers=("pikaffect", "text to video"),
        response_guidance=(
            "Pika 버전, 입력 이미지/프롬프트, 효과 템플릿 여부를 기록하세요.",
            "워터마크나 플랫폼 export 흔적이 있으면 별도 캡처하세요.",
        ),
        provenance_checks=("Pika export metadata", "visible watermark", "project/source record"),
        source_urls=("https://pika.art/",),
    ),
    AISourceProfile(
        key="leonardo",
        label="Leonardo.ai 추정",
        family="closed-image-generator",
        media=("image",),
        markers=("leonardo.ai", "leonardo ai", "leonardo", "dream lab"),
        weak_markers=("alchemy", "photoreal"),
        response_guidance=(
            "Leonardo/Canva Dream Lab 생성 경로와 모델 preset을 구분해 기록하세요.",
            "상업 이용 가능성은 platform/license 기록으로 별도 확인하세요.",
        ),
        provenance_checks=("Leonardo export", "Canva Dream Lab record", "prompt/model preset"),
        source_urls=("https://leonardo.ai/",),
    ),
    AISourceProfile(
        key="canva-magic-media",
        label="Canva AI/Magic Media 추정",
        family="design-platform-generator",
        media=("image", "video"),
        markers=("canva ai", "magic media", "magic studio", "dream lab"),
        weak_markers=("canva",),
        response_guidance=(
            "Canva design export와 Magic Media/Dream Lab 사용 여부를 분리해 기록하세요.",
            "디자인 편집 산출물은 원본 asset과 생성 layer를 함께 확인하세요.",
        ),
        provenance_checks=("Canva export metadata", "design/project record", "layer/source history"),
        source_urls=("https://www.canva.com/ai-image-generator/",),
    ),
    AISourceProfile(
        key="recraft",
        label="Recraft 추정",
        family="design-image-generator",
        media=("image",),
        markers=("recraft", "recraft ai"),
        weak_markers=("vector", "brand style"),
        response_guidance=(
            "벡터/브랜드 스타일 생성인지 확인하고 SVG/PNG export 경로를 보존하세요.",
            "로고/아이콘 계열은 OCR보다 형태 반복과 provenance를 우선 확인하세요.",
        ),
        provenance_checks=("Recraft export", "project/source record"),
        source_urls=("https://www.recraft.ai/",),
    ),
    AISourceProfile(
        key="novelai",
        label="NovelAI 추정",
        family="anime-image-generator",
        media=("image", "text"),
        markers=("novelai", "novel ai", "nai diffusion"),
        weak_markers=("uc:", "undesired content", "nai"),
        response_guidance=(
            "NovelAI prompt/undesired content/model metadata를 보존하세요.",
            "애니메이션/일러스트 계열은 사진형 pixel 기준과 분리해 평가하세요.",
        ),
        provenance_checks=("NovelAI metadata", "prompt/UC fields"),
        source_urls=("https://novelai.net/",),
    ),
    AISourceProfile(
        key="grok-xai",
        label="Grok/xAI 추정",
        family="xai-image-text",
        media=("image", "text"),
        markers=("grok", "xai", "x.ai"),
        weak_markers=("grok imagine",),
        response_guidance=(
            "xAI/Grok 직접 언급이나 플랫폼 export 흔적을 확인하세요.",
            "텍스트 결과는 직접 언급 없이는 문체만으로 Grok이라고 단정하지 마세요.",
        ),
        provenance_checks=("xAI/Grok export", "platform context", "direct text mention"),
        source_urls=("https://x.ai/",),
    ),
    AISourceProfile(
        key="anthropic-claude",
        label="Claude/Anthropic 단서 있음",
        family="llm-text",
        media=("text",),
        markers=("claude", "anthropic"),
        weak_markers=("constitutional ai",),
        response_guidance=(
            "Claude/Anthropic 직접 언급이 있는지 확인하고 대화 export/작성 이력을 확보하세요.",
            "문체만으로 Claude라고 단정하지 말고 직접 단서 중심으로 기록하세요.",
        ),
        provenance_checks=("direct mention", "conversation/export history"),
        source_urls=("https://www.anthropic.com/claude",),
    ),
    AISourceProfile(
        key="deepseek",
        label="DeepSeek 단서 있음",
        family="llm-text",
        media=("text",),
        markers=("deepseek", "deep seek"),
        weak_markers=("deepseek-r1", "deepseek v3"),
        response_guidance=(
            "DeepSeek 직접 언급이나 모델명 표기를 기록하세요.",
            "텍스트 문체만으로 특정 LLM을 확정하지 마세요.",
        ),
        provenance_checks=("direct mention", "conversation/export history"),
        source_urls=("https://www.deepseek.com/",),
    ),
    AISourceProfile(
        key="qwen",
        label="Qwen 단서 있음",
        family="llm-text",
        media=("text",),
        markers=("qwen", "tongyi", "alibaba cloud"),
        weak_markers=("qwq",),
        response_guidance=(
            "Qwen/Tongyi 직접 언급과 모델 버전을 기록하세요.",
            "중국어/다국어 텍스트라도 직접 단서 없이 Qwen으로 단정하지 마세요.",
        ),
        provenance_checks=("direct mention", "conversation/export history"),
        source_urls=("https://qwenlm.github.io/",),
    ),
    AISourceProfile(
        key="microsoft-copilot",
        label="Microsoft Copilot 단서 있음",
        family="llm-text-image",
        media=("text", "image"),
        markers=("microsoft copilot", "copilot", "bing image creator", "designer image creator"),
        weak_markers=("bing ai", "designer"),
        response_guidance=(
            "Copilot/Designer/Bing 생성 경로와 OpenAI 모델 경유 여부를 구분해 기록하세요.",
            "Microsoft 계정 export나 앱 히스토리가 있으면 함께 확보하세요.",
        ),
        provenance_checks=("direct mention", "Copilot/Designer export", "platform context"),
        source_urls=("https://copilot.microsoft.com/",),
    ),
    AISourceProfile(
        key="perplexity",
        label="Perplexity 단서 있음",
        family="llm-text",
        media=("text",),
        markers=("perplexity", "perplexity ai"),
        weak_markers=("sources:", "citation"),
        response_guidance=(
            "Perplexity 직접 언급, citation/source list, export URL을 기록하세요.",
            "검색형 답변은 인용 링크와 원문 일치 여부를 별도 확인하세요.",
        ),
        provenance_checks=("direct mention", "citation/source list", "conversation/export history"),
        source_urls=("https://www.perplexity.ai/",),
    ),
    AISourceProfile(
        key="meta-ai-llama",
        label="Meta AI/Llama 단서 있음",
        family="llm-text-image",
        media=("text", "image"),
        markers=("meta ai", "llama", "imagine with meta"),
        weak_markers=("meta imagine",),
        response_guidance=(
            "Meta AI/Llama 직접 언급과 플랫폼 히스토리를 기록하세요.",
            "오픈웨이트 Llama 기반 결과는 파생 서비스명까지 별도 기록하세요.",
        ),
        provenance_checks=("direct mention", "platform/export history", "model name"),
        source_urls=("https://ai.meta.com/",),
    ),
    AISourceProfile(
        key="elevenlabs-voice",
        label="ElevenLabs 음성 생성/복제 추정",
        family="commercial-voice-cloning",
        media=("audio", "video"),
        markers=("elevenlabs", "eleven labs", "xi-api", "eleven_multilingual", "eleven_turbo", "eleven_flash"),
        weak_markers=("voice clone", "voice cloning", "tts", "synthetic voice"),
        response_guidance=(
            "ElevenLabs project/export 기록, voice id, model id, 원본 음성 동의/권한 기록을 확보하세요.",
            "재인코딩/스크린녹화본은 API export 원본과 해시가 달라질 수 있으므로 chain-of-custody를 분리하세요.",
        ),
        provenance_checks=("sidecar source", "platform export metadata", "project/job id", "voice id"),
        source_urls=("https://elevenlabs.io/docs",),
    ),
    AISourceProfile(
        key="openvoice-xtts-coqui",
        label="OpenVoice/XTTS/Coqui 계열 음성 합성 추정",
        family="open-voice-cloning",
        media=("audio", "video"),
        markers=("openvoice", "xtts", "coqui", "coqui-ai", "bark", "tortoise-tts", "styletts"),
        weak_markers=("tts", "voice conversion", "voice clone", "speaker embedding"),
        response_guidance=(
            "checkpoint, speaker embedding, reference audio, inference config, prompt text를 함께 보존하세요.",
            "오픈소스 음성 합성은 후처리/보코더/재녹음에 따라 fingerprint가 크게 흔들릴 수 있습니다.",
        ),
        provenance_checks=("inference config", "checkpoint path", "speaker/reference audio", "sidecar source"),
        source_urls=("https://github.com/myshell-ai/OpenVoice", "https://github.com/coqui-ai/TTS"),
    ),
    AISourceProfile(
        key="musicgen-suno-udio",
        label="Suno/Udio/MusicGen 계열 생성 오디오 추정",
        family="music-audio-generation",
        media=("audio", "video"),
        markers=("suno", "udio", "musicgen", "audiocraft", "stable audio", "musiclm"),
        weak_markers=("generated music", "ai song", "prompted music"),
        response_guidance=(
            "음성 대화형 deepfake와 음악/노래 생성물을 분리해 기록하세요.",
            "가사/보컬/배경음이 섞인 경우 speech deepfake 모델과 music detector 결과를 별도 evidence lane으로 두세요.",
        ),
        provenance_checks=("platform export", "visible/audio watermark if available", "prompt/job sidecar"),
        source_urls=("https://github.com/facebookresearch/audiocraft",),
    ),
)


AI_SOURCE_ATTRIBUTION_METHODS: tuple[AISourceAttributionMethod, ...] = (
    AISourceAttributionMethod(
        key="verified-c2pa-content-credentials",
        label="검증된 C2PA/Content Credentials provenance",
        media=("image", "video"),
        evidence_type="cryptographic-provenance",
        confidence_band="high when a trusted manifest names the signer/tool/model",
        required_inputs=(
            "원본 파일 또는 공식 verifier JSON sidecar",
            "c2patool trust / Content Credentials Verify / Adobe Inspect 같은 검증 산출물",
        ),
        implementation_steps=(
            "공식 verifier 결과를 .c2pa.json sidecar로 보존한다.",
            "signer, claim_generator, softwareAgent, actions, AI assertion, ingredient chain을 파싱한다.",
            "서명/신뢰 체인이 확인될 때만 verified_provenance로 승격하고, 단순 문자열은 present_unverified로 둔다.",
        ),
        claim_boundary=(
            "신뢰된 manifest가 말하는 생성/편집 도구는 강한 단서지만, 내용의 사실성이나 누락된 ingredient 전체를 증명하지는 않는다."
        ),
        failure_modes=(
            "C2PA manifest가 export나 플랫폼 업로드 과정에서 제거될 수 있다.",
            "remote manifest, 미지원 버전, 신뢰되지 않은 signer는 로컬에서 확정 claim으로 쓰면 안 된다.",
            "스크린샷이나 재인코딩은 자세한 provenance를 잃을 수 있다.",
        ),
        source_urls=(
            "https://c2pa.org/faqs/",
            "https://opensource.contentauthenticity.org/docs/c2patool/docs/usage/",
            "https://helpx.adobe.com/creative-cloud/apps/adobe-content-authenticity/content-credentials/view-content-credentials.html",
        ),
    ),
    AISourceAttributionMethod(
        key="provider-watermark-synthid",
        label="공급자 워터마크/SynthID 검증",
        media=("image", "video"),
        evidence_type="provider-watermark",
        confidence_band="high for the provider family when an official verifier detects a supported watermark",
        required_inputs=(
            "공식 공급자 verifier 결과",
            "워터마크가 남아 있을 가능성이 높은 원본 또는 저손상 파일",
        ),
        implementation_steps=(
            "OpenAI Verify, Gemini/SynthID Verification, Vertex AI watermark verification 같은 공식 결과를 별도 evidence로 수집한다.",
            "검출 공급자와 모델 계열을 content_provenance와 source_guess에 분리해 기록한다.",
            "공식 verifier가 없으면 Deepfake Lens 내부 문자열 탐지는 워터마크 검증 완료로 표시하지 않는다.",
        ),
        claim_boundary=(
            "워터마크 검출은 해당 공급자 계열의 강한 단서다. 미검출은 다른 AI 또는 손상된 워터마크 가능성을 배제하지 않는다."
        ),
        failure_modes=(
            "작은 편집, 과한 압축, 재촬영, 장면 합성은 워터마크 검출률을 낮출 수 있다.",
            "대부분의 공급자 워터마크 decoder는 공개 로컬 모델이 아니므로 자체 구현으로 확정하지 않는다.",
            "공급자별 워터마크는 타사 생성기를 찾지 못한다.",
        ),
        source_urls=(
            "https://help.openai.com/en/articles/8912793-c2pa-in-dall-e-3",
            "https://openai.com/index/advancing-content-provenance/",
            "https://support.google.com/gemini/answer/16722517",
            "https://cloud.google.com/vertex-ai/generative-ai/docs/image/verify-watermark",
        ),
    ),
    AISourceAttributionMethod(
        key="embedded-workflow-metadata",
        label="내장 workflow/prompt/generation metadata 파싱",
        media=("image",),
        evidence_type="file-metadata",
        confidence_band="high for original local-generator exports, medium when metadata is unsigned",
        required_inputs=(
            "원본 PNG/JPEG/WebP 파일",
            "PNG tEXt/zTXt/iTXt, EXIF/XMP, sidecar prompt/workflow JSON",
        ),
        implementation_steps=(
            "ComfyUI workflow graph, A1111 parameters, NovelAI fields, checkpoint/model hash, seed, sampler, CFG, LoRA를 파싱한다.",
            "tool/provider/model/version/prompt_id를 canonical source_label 후보로 정규화한다.",
            "서명되지 않은 metadata는 spoofable로 표시하고 pixel/model evidence와 분리한다.",
        ),
        claim_boundary="원본 export metadata는 생성기 식별에 유용하지만 암호학적 provenance가 아니면 조작 가능성을 함께 보고해야 한다.",
        failure_modes=(
            "SNS/메신저/편집 앱이 metadata를 제거할 수 있다.",
            "사용자가 문자열을 임의 삽입할 수 있다.",
            "로컬 파이프라인은 여러 checkpoint/LoRA를 섞어 단일 상용 모델명으로 떨어지지 않을 수 있다.",
        ),
        source_urls=(
            "https://docs.comfy.org/development/core-concepts/workflow",
            "https://github.com/AUTOMATIC1111/stable-diffusion-webui",
        ),
    ),
    AISourceAttributionMethod(
        key="platform-export-context",
        label="플랫폼 project/job export 및 chain-of-custody",
        media=("image", "video"),
        evidence_type="platform-context",
        confidence_band="medium to high when project export, account context, and file hash line up",
        required_inputs=(
            "플랫폼 export 기록, job id, project id, prompt, 입력 reference asset",
            "다운로드 파일 해시와 생성/수정 시각",
        ),
        implementation_steps=(
            ".source.json sidecar에 provider, model, project_id, job_url, prompt_id, source_hash를 기록한다.",
            "파일 SHA-256, 생성 시각, platform job id가 서로 맞는지 case report에 남긴다.",
            "Midjourney/Runway/Kling/Luma/Pika처럼 파일 자체 metadata가 약한 서비스는 이 경로를 우선한다.",
        ),
        claim_boundary="계정/프로젝트 export가 파일 해시와 연결될 때 실무상 강한 단서가 되지만, 독립 서명 없이는 provenance_verified로 승격하지 않는다.",
        failure_modes=(
            "재다운로드/스크린샷/편집본은 job 원본과 해시가 달라질 수 있다.",
            "게시글 설명이나 파일명만 있는 경우는 낮은 신뢰도로 제한한다.",
            "공유 계정이나 재업로드 경로는 chain-of-custody를 약하게 만든다.",
        ),
        source_urls=(
            "https://docs.midjourney.com/",
            "https://help.runwayml.com/",
            "https://kling.ai/",
            "https://lumalabs.ai/",
            "https://pika.art/",
        ),
    ),
    AISourceAttributionMethod(
        key="closed-set-pixel-source-model",
        label="닫힌집합 pixel source-attribution 모델",
        media=("image", "video"),
        evidence_type="statistical-source-attribution",
        confidence_band="medium when held-out source-eval, open-set rejection, and robustness checks pass",
        required_inputs=(
            "real-camera와 둘 이상의 AI source_label이 있는 검토 manifest",
            "source-train 모델, source-eval holdout 결과, source-robustness 결과",
        ),
        implementation_steps=(
            "source-train으로 low-bit/residual/channel/block feature centroid 모델을 만든다.",
            "source-eval을 train과 분리된 split 또는 holdout manifest에 적용한다.",
            "top similarity와 runner-up margin이 낮으면 known generator로 강제하지 않고 unknown으로 거부한다.",
            "영상은 frame source score를 집계하고 temporal consistency를 별도 증거로 둔다.",
        ),
        claim_boundary="학습 manifest에 있던 닫힌 label 안에서만 source hint를 낼 수 있다. 임의 파일의 정확한 생성기 proof가 아니다.",
        failure_modes=(
            "새 생성기, 후처리, screenshot, resize, recompression은 known class로 오분류될 수 있다.",
            "동일 데이터 재평가는 smoke일 뿐 claimable source accuracy가 아니다.",
            "콘텐츠 주제 편향이 generator fingerprint처럼 보일 수 있다.",
        ),
        source_urls=(
            "https://arxiv.org/abs/2603.10583",
        ),
    ),
    AISourceAttributionMethod(
        key="retrieval-fingerprint-gallery",
        label="저비트/잔차 fingerprint retrieval gallery",
        media=("image",),
        evidence_type="retrieval-source-attribution",
        confidence_band="medium to high for a registered gallery with unknown rejection",
        required_inputs=(
            "생성기별 reference gallery",
            "저비트/잔차 fingerprint encoder 또는 외부 LIDA/FSD 계열 adapter",
            "gallery checksum과 holdout validation 결과",
        ),
        implementation_steps=(
            "generator family별 reference gallery를 만들고 checksum/provenance를 고정한다.",
            "입력 이미지의 low-bit/residual fingerprint를 top-k retrieval로 비교한다.",
            "nearest-neighbor 거리와 margin이 약하면 unknown으로 거부하고 source_hint 이상으로 승격하지 않는다.",
        ),
        claim_boundary="등록된 gallery와 유사한 fingerprint를 찾는 방식이다. gallery 밖 생성기나 강한 후처리는 unknown으로 남겨야 한다.",
        failure_modes=(
            "gallery가 작거나 prompt/content가 편향되면 모델 fingerprint보다 콘텐츠 유사도를 배울 수 있다.",
            "스크린샷, 리사이즈, JPEG 재압축은 fingerprint 거리를 바꾼다.",
            "동일 checkpoint라도 sampler/vae/LoRA가 다르면 세부 attribution이 흔들릴 수 있다.",
        ),
        source_urls=(
            "https://arxiv.org/abs/2603.10583",
            "https://github.com/hongsong-wang/LIDA",
        ),
    ),
    AISourceAttributionMethod(
        key="video-temporal-and-frame-fusion",
        label="영상 frame sampling + temporal/source fusion",
        media=("video",),
        evidence_type="video-forensic-fusion",
        confidence_band="medium for AI/manipulation triage, low to medium for exact generator without provenance",
        required_inputs=(
            "ffmpeg로 추출한 frame manifest",
            "frame-level scan/eval 결과",
            "temporal consistency, audio/lip-sync, visible watermark/context evidence",
        ),
        implementation_steps=(
            "샘플링된 frame을 이미지 detector/source 모델에 통과시킨다.",
            "frame score의 시간 분포, 연속성, scene-level source hints를 집계한다.",
            "오디오/입모양/장면 전환 단서는 조작 여부 보강 증거로 두고, 모델명은 provenance나 source 모델이 있을 때만 낸다.",
        ),
        claim_boundary="영상 조작/AI 후보를 찾는 데 유용하지만, provenance 없이 정확한 영상 생성기명을 단정하지 않는다.",
        failure_modes=(
            "낮은 bitrate, motion blur, 자막/워터마크 overlay가 frame evidence를 왜곡할 수 있다.",
            "긴 영상의 일부만 AI일 수 있어 샘플링 간격에 따라 놓칠 수 있다.",
            "영상 생성기와 편집/압축 encoder 흔적이 섞인다.",
        ),
        source_urls=(
            "https://facebookresearch.github.io/meta-seal/",
        ),
    ),
    AISourceAttributionMethod(
        key="audio-ssl-antispoofing-ensemble",
        label="음성 SSL/AASIST anti-spoofing 앙상블",
        media=("audio", "video"),
        evidence_type="audio-model-inference",
        confidence_band="medium only after ASVspoof/MLAAD/WaveFake held-out calibration and replay robustness checks",
        required_inputs=(
            "16 kHz mono audio or extracted video audio track",
            "WavLM/wav2vec2/HuBERT/AASIST model profile",
            "threshold calibration and segment-level scores",
        ),
        implementation_steps=(
            "오디오를 4-6초 구간으로 나누고 각 구간을 모델에 통과시킨다.",
            "파일 점수는 max와 top-k mean을 함께 기록해 부분 조작을 놓치지 않는다.",
            "ASVspoof 5, ASVspoof 2021, MLAAD, WaveFake에서 generator/language/codec별 실패를 보고한다.",
            "replay/re-recording, 전화대역, mp3/aac/opus 재압축 robustness를 별도 게이트로 둔다.",
        ),
        claim_boundary="합성 음성 가능성을 뒷받침하지만, 특정 생성기 이름은 provenance/sidecar/source 모델 없이 확정하지 않는다.",
        failure_modes=(
            "재녹음, 통화 코덱, 소음, 짧은 클립은 false negative/false positive를 크게 늘릴 수 있다.",
            "HF 공개 모델은 training data가 불명확한 경우가 많아 모델카드만으로 신뢰하면 안 된다.",
            "음악/노래 생성물은 speech deepfake 모델과 다른 detector가 필요할 수 있다.",
        ),
        source_urls=(
            "https://www.asvspoof.org/",
            "https://github.com/clovaai/aasist",
            "https://arxiv.org/abs/2408.07414",
        ),
    ),
    AISourceAttributionMethod(
        key="opt-in-origin-tracing",
        label="명시적 허가 기반 online origin/reverse-search tracing",
        media=("image", "video", "audio"),
        evidence_type="external-origin-context",
        confidence_band="low to high depending on whether original platform post/export is recovered",
        required_inputs=(
            "사용자 명시 허가",
            "업로드 가능한 사본 또는 privacy-preserving thumbnail/hash workflow",
            "검색 결과 URL, 게시 시각, platform metadata",
        ),
        implementation_steps=(
            "기본 로컬 모드에서는 외부 업로드를 하지 않는다.",
            "허가된 경우 reverse image search, 원본 게시글, 생성 서비스 gallery, 워터마크/로고 검색을 별도 artifact로 기록한다.",
            "찾은 URL은 파일 해시/시각/visual match와 연결해 case report의 external_context에 넣는다.",
        ),
        claim_boundary="원본 게시글을 찾으면 생성 경로를 좁힐 수 있지만, 재업로드/설명 오류 가능성 때문에 독립 증거와 함께 써야 한다.",
        failure_modes=(
            "외부 검색은 privacy와 증거 보존 리스크가 있어 기본값으로 실행하면 안 된다.",
            "검색 엔진 결과는 시간이 지나며 바뀐다.",
            "게시자가 모델명을 잘못 적었을 수 있다.",
        ),
        source_urls=(
            "https://support.google.com/gemini/answer/16722517",
        ),
    ),
    AISourceAttributionMethod(
        key="claim-policy-evidence-fusion",
        label="증거 융합과 claim-policy 승격/차단",
        media=("image", "video", "text", "audio"),
        evidence_type="decision-policy",
        confidence_band="depends on strongest independent evidence and validation quality",
        required_inputs=(
            "scan/report/content-provenance/source-eval/model-card/benchmark artifact",
            "해시, threshold source, calibration, held-out metric",
        ),
        implementation_steps=(
            "provenance, watermark, metadata, pixel/model inference, external context를 서로 다른 evidence lane으로 유지한다.",
            "claim-policy로 exact source claim을 자동 차단하거나 provenance_verified/source_attribution/source_hint 단계로 제한한다.",
            "보고서에는 왜 조작/AI로 판단했는지와 왜 특정 생성기를 확정하지 못하는지를 함께 쓴다.",
        ),
        claim_boundary="증거가 모이면 claim level을 올리지만, 가장 약한 단서를 가장 강한 결론으로 부풀리지 않는다.",
        failure_modes=(
            "서로 독립적이지 않은 evidence를 중복 가중하면 과신할 수 있다.",
            "검증되지 않은 source 모델 metric은 source claim을 과대평가한다.",
            "metadata spoofing과 sidecar poisoning은 red-team suite로 계속 검사해야 한다.",
        ),
        source_urls=(
            "https://c2pa.org/faqs/",
            "https://help.openai.com/en/articles/8912793-c2pa-in-dall-e-3",
        ),
    ),
)


def list_ai_source_profiles(*, query: str | None = None, media: str | None = None) -> AISourceProfilesReport:
    profiles = _filtered_profiles(query=query, media=media)
    return {
        "version": "deepfake-lens-ai-source-profiles-v1",
        "count": len(profiles),
        "filters": {"query": query, "media": media},
        "profiles": [profile.to_json() for profile in profiles],
    }


def write_ai_source_profiles_json(path: Path | str, *, query: str | None = None, media: str | None = None) -> AISourceProfilesReport:
    payload = list_ai_source_profiles(query=query, media=media)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def list_ai_source_attribution_methods(*, query: str | None = None, media: str | None = None) -> AISourceAttributionMethodsReport:
    methods = _filtered_methods(query=query, media=media)
    return {
        "version": "deepfake-lens-source-attribution-methods-v1",
        "count": len(methods),
        "filters": {"query": query, "media": media},
        "methods": [method.to_json() for method in methods],
        "notes": [
            "Exact generator claims require provenance or held-out validated source-attribution evidence.",
            "Pixel-only and visual-only signals should remain source hints unless source-eval and robustness artifacts support the claim.",
            "Absence of C2PA, Content Credentials, or watermark signals is not evidence that a file is human-made.",
        ],
    }


def write_ai_source_attribution_methods_json(
    path: Path | str,
    *,
    query: str | None = None,
    media: str | None = None,
) -> AISourceAttributionMethodsReport:
    payload = list_ai_source_attribution_methods(query=query, media=media)
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def write_ai_source_attribution_methods_markdown(
    path: Path | str,
    *,
    query: str | None = None,
    media: str | None = None,
) -> AISourceAttributionMethodsReport:
    payload = list_ai_source_attribution_methods(query=query, media=media)
    lines = [
        "# Deepfake Lens Source Attribution Methods",
        "",
        "These methods describe how Deepfake Lens can narrow a generated file to a provider, model family, or local source label.",
        "They are claim boundaries, not proof shortcuts.",
        "",
        "| Key | Label | Media | Evidence | Confidence | Claim boundary |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for row in payload["methods"]:
        media_values = ", ".join(row["media"])
        lines.append(
            f"| `{row['key']}` | {row['label']} | {media_values} | {row['evidence_type']} | "
            f"{row['confidence_band']} | {row['claim_boundary']} |"
        )
    lines.extend(
        [
            "",
            "## Implementation Checklist",
            "",
            "1. Preserve hashes and original files before any external verification.",
            "2. Run official verifier paths first when available.",
            "3. Keep metadata, watermark, pixel/model, video temporal, and external context evidence separate.",
            "4. Use held-out source-eval and source-robustness before exact source-attribution language.",
            "5. Reject unknown sources instead of forcing every file into a known generator.",
        ]
    )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def write_ai_source_profiles_markdown(
    path: Path | str,
    *,
    query: str | None = None,
    media: str | None = None,
) -> AISourceProfilesReport:
    payload = list_ai_source_profiles(query=query, media=media)
    lines = [
        "# Deepfake Lens AI Source Profiles",
        "",
        "These profiles describe source-attribution clues and response checks. They are not proof by themselves.",
        "",
        "| Key | Label | Media | Family | First checks |",
        "| --- | --- | --- | --- | --- |",
    ]
    for row in payload["profiles"]:
        checks = "; ".join(row["provenance_checks"][:2])
        lines.append(
            f"| `{row['key']}` | {row['label']} | "
            f"{', '.join(row['media'])} | {row['family']} | {checks} |"
        )
    output = Path(path)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return payload


def get_ai_source_profile(key: str) -> AISourceProfile | None:
    for profile in AI_SOURCE_PROFILES:
        if profile.key == key:
            return profile
    return None


def match_ai_source_profile(evidence: dict[str, str], *, media: str | None = None) -> AISourceProfileMatch | None:
    matches = []
    for profile in _filtered_profiles(media=media):
        hit_rows = _profile_hits(profile, evidence)
        if not hit_rows:
            continue
        score = sum(float(row["score"]) for row in hit_rows)
        contexts = {str(row["context"]) for row in hit_rows}
        confidence = _confidence_from_score(score, contexts)
        matches.append(_AISourceProfileCandidate(profile=profile, score=score, confidence=confidence, hits=hit_rows))
    if not matches:
        return None
    best = sorted(matches, key=lambda row: (-row.score, _profile_rank(row.profile)))[0]
    profile = best.profile
    return {
        "key": profile.key,
        "label": profile.label,
        "family": profile.family,
        "confidence": best.confidence,
        "reasons": _reasons(profile, best.hits),
        "response_guidance": list(profile.response_guidance),
        "provenance_checks": list(profile.provenance_checks),
        "hits": best.hits,
    }


def _filtered_profiles(*, query: str | None = None, media: str | None = None) -> list[AISourceProfile]:
    profiles = list(AI_SOURCE_PROFILES)
    if media:
        wanted = media.lower()
        profiles = [profile for profile in profiles if wanted in profile.media]
    if query:
        needle = query.lower()
        profiles = [
            profile
            for profile in profiles
            if needle in profile.key.lower()
            or needle in profile.label.lower()
            or needle in profile.family.lower()
            or any(needle in marker.lower() for marker in (*profile.markers, *profile.weak_markers))
        ]
    return profiles


def _filtered_methods(*, query: str | None = None, media: str | None = None) -> list[AISourceAttributionMethod]:
    methods = list(AI_SOURCE_ATTRIBUTION_METHODS)
    if media:
        wanted = media.lower()
        methods = [method for method in methods if wanted in method.media]
    if query:
        needle = query.lower()
        methods = [
            method
            for method in methods
            if needle in method.key.lower()
            or needle in method.label.lower()
            or needle in method.evidence_type.lower()
            or needle in method.confidence_band.lower()
            or any(needle in value.lower() for value in (*method.required_inputs, *method.implementation_steps, *method.failure_modes))
        ]
    return methods


def _profile_hits(profile: AISourceProfile, evidence: dict[str, str]) -> list[AISourceProfileHit]:
    hits = []
    for field, raw_value in evidence.items():
        value = str(raw_value).lower()
        context = _field_context(field)
        for marker in profile.markers:
            if _contains_marker(value, marker):
                hits.append({"field": field, "marker": marker, "context": context, "score": _context_weight(context, strong=True)})
        for marker in profile.weak_markers:
            if _contains_marker(value, marker):
                hits.append({"field": field, "marker": marker, "context": context, "score": _context_weight(context, strong=False)})
    return hits


def _contains_marker(value: str, marker: str) -> bool:
    lowered = marker.lower()
    if not lowered.strip():
        return False
    if re.search(r"[^\w\s]", lowered):
        return lowered in value
    return re.search(rf"(?<![a-z0-9]){re.escape(lowered)}(?![a-z0-9])", value) is not None


def _field_context(field: str) -> str:
    if field.startswith("file."):
        return "path"
    if field.startswith("sidecar."):
        return "sidecar"
    if field.startswith("text."):
        return "text"
    return "metadata"


def _context_weight(context: str, *, strong: bool) -> float:
    if context == "path":
        return 0.5 if strong else 0.25
    if context == "text":
        return 1.0 if strong else 0.5
    return 2.0 if strong else 1.0


def _confidence_from_score(score: float, contexts: set[str]) -> str:
    if score >= 2.0 and contexts - {"path", "text"}:
        return "high"
    if score >= 1.0:
        return "medium"
    return "low"


def _profile_rank(profile: AISourceProfile) -> int:
    try:
        return AI_SOURCE_PROFILES.index(profile)
    except ValueError:
        return len(AI_SOURCE_PROFILES)


def _reasons(profile: AISourceProfile, hits: list[AISourceProfileHit]) -> list[str]:
    primary = hits[:3]
    details = ", ".join(f"{row['marker']}@{row['field']}" for row in primary)
    return [f"{profile.label} 단서가 발견되었습니다: {details}"]
