"""Google Gemini vision provider.

The SDK is imported inside the methods rather than at module scope. The engine is
optional by design: a clone with no key must still start, serve the portal and accept
photographs, so nothing may fail at import time because google-genai is absent.
"""

import io
import json
import time
from dataclasses import dataclass

from PIL import Image, ImageOps
from pydantic import ValidationError

from app.schemas.scan import DiagnosticReport
from app.services.analysis.errors import (
    AnalysisBadOutput,
    AnalysisError,
    AnalysisRateLimited,
    AnalysisTimeout,
    InvalidCredentials,
    ModelUnavailable,
)
from app.services.analysis.prompt import REPORT_INSTRUCTION, SYSTEM_INSTRUCTION

_SAVE_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


@dataclass(frozen=True)
class AnalysisOutcome:
    report: DiagnosticReport
    model_used: str
    grounding_used: bool
    latency_ms: int


class GeminiProvider:
    def __init__(self, api_key: str, models: list[str], timeout_seconds: int) -> None:
        self._api_key = api_key
        self._models = models
        self._timeout_seconds = timeout_seconds

    def analyze(self, image: Image.Image, media_type: str) -> AnalysisOutcome:
        data = self._encode(image, media_type)
        failure: AnalysisError | None = None

        for model in self._models:
            started = time.perf_counter()
            try:
                response = self._call(model, data, media_type)
            except AnalysisError as exc:
                # A missing model or an exhausted quota is worth trying the next name.
                # Bad credentials and timeouts are not.
                if isinstance(exc, (ModelUnavailable, AnalysisRateLimited)):
                    failure = exc
                    continue
                raise

            latency_ms = int((time.perf_counter() - started) * 1000)
            return AnalysisOutcome(
                report=self._parse(response),
                model_used=model,
                grounding_used=self._used_grounding(response),
                latency_ms=latency_ms,
            )

        raise failure or ModelUnavailable("No configured model accepted the request.")

    def _call(self, model: str, data: bytes, media_type: str):
        from google import genai
        from google.genai import types

        client = genai.Client(
            api_key=self._api_key,
            http_options=types.HttpOptions(timeout=self._timeout_seconds * 1000),
        )
        try:
            return client.models.generate_content(
                model=model,
                contents=[
                    types.Part.from_bytes(data=data, mime_type=media_type),
                    REPORT_INSTRUCTION,
                ],
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_INSTRUCTION,
                    response_mime_type="application/json",
                    temperature=0.1,
                ),
            )
        except Exception as exc:  # the SDK raises a wide range of transport errors
            raise _map_failure(exc, model, self._timeout_seconds) from exc

    @staticmethod
    def _encode(image: Image.Image, media_type: str) -> bytes:
        # Phone photographs carry an EXIF orientation that viewers apply but the model
        # does not, so a sideways bag would otherwise be read sideways.
        buffer = io.BytesIO()
        ImageOps.exif_transpose(image).save(buffer, format=_SAVE_FORMATS.get(media_type, "JPEG"))
        return buffer.getvalue()

    @staticmethod
    def _parse(response) -> DiagnosticReport:
        text = (getattr(response, "text", "") or "").strip()
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise AnalysisBadOutput("The model did not return a JSON report.")
        try:
            payload = json.loads(text[start : end + 1])
        except json.JSONDecodeError as exc:
            raise AnalysisBadOutput("The model returned malformed JSON.") from exc
        try:
            return DiagnosticReport.model_validate(payload)
        except ValidationError as exc:
            raise AnalysisBadOutput(
                "The model returned a report that does not match the audit schema."
            ) from exc

    @staticmethod
    def _used_grounding(response) -> bool:
        candidates = getattr(response, "candidates", None) or []
        return any(getattr(candidate, "grounding_metadata", None) for candidate in candidates)


def _map_failure(exc: Exception, model: str, timeout_seconds: int) -> AnalysisError:
    """Translate an SDK exception into the error the API knows how to report."""
    text = str(exc).lower()
    status = getattr(exc, "code", None) or getattr(exc, "status_code", None)

    if (
        status in (401, 403)
        or "api key" in text
        or "unauthenticated" in text
        or "permission" in text
    ):
        return InvalidCredentials(f"The configured Gemini key was rejected for {model}.")
    if status == 429 or "quota" in text or "rate limit" in text:
        return AnalysisRateLimited(f"Gemini refused {model}: quota or rate limit reached.")
    if status == 404 or "not found" in text or "not supported" in text:
        return ModelUnavailable(f"{model} is not available to this key.")
    if "timeout" in text or "deadline" in text or "timed out" in text:
        return AnalysisTimeout(f"{model} did not answer within {timeout_seconds} seconds.")
    return ModelUnavailable(f"{model} could not complete the analysis: {exc}")
