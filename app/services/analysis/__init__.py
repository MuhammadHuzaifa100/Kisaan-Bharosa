"""Entry point to the analysis engine.

The provider is cached because constructing a client per photograph is wasteful, and
invalidated by tests and by a key change. `invalidate_provider` exists so a deployment
that adds a key at runtime does not need a restart to start analysing.
"""

import io

from PIL import Image, UnidentifiedImageError

from app.config import settings
from app.services.analysis.errors import AnalysisBadOutput, AnalysisNotConfigured
from app.services.analysis.provider import AnalysisOutcome, GeminiProvider

_provider: GeminiProvider | None = None


def get_provider() -> GeminiProvider:
    global _provider
    if not settings.ai_configured:
        raise AnalysisNotConfigured(
            "No vision model is configured, so the photograph was stored for later analysis."
        )
    if _provider is None:
        _provider = GeminiProvider(
            api_key=settings.GEMINI_API_KEY,
            models=settings.gemini_models,
            timeout_seconds=settings.ANALYSIS_TIMEOUT_SECONDS,
        )
    return _provider


def invalidate_provider() -> None:
    global _provider
    _provider = None


def analyze_specimen_image(image_bytes: bytes, media_type: str) -> AnalysisOutcome:
    """Analyse stored image bytes, raising AnalysisError when no verdict can be trusted."""
    provider = get_provider()  # raises before decoding, so an absent key costs nothing

    try:
        image = Image.open(io.BytesIO(image_bytes))
        image.load()
    except (UnidentifiedImageError, OSError) as exc:
        raise AnalysisBadOutput("The stored photograph could not be decoded.") from exc

    return provider.analyze(image, media_type)


__all__ = [
    "AnalysisOutcome",
    "GeminiProvider",
    "analyze_specimen_image",
    "get_provider",
    "invalidate_provider",
]
