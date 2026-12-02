"""Turning an upload into a stored photograph, or refusing it.

The client's filename and declared content type are never trusted. The file is decoded
first, the format is read from the decoded image, and the stored name is generated. That
keeps an .svg or .html upload from being written into a directory that a browser can
reach, which is the whole reason this module exists separately from the router.
"""

import io
import uuid
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.config import settings

ALLOWED_FORMATS = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}

UNREADABLE = "The upload is not a readable JPEG, PNG or WEBP image."


class UploadRejected(Exception):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True)
class ValidatedImage:
    payload: bytes
    suffix: str
    media_type: str
    image: Image.Image


def validate_image(payload: bytes) -> ValidatedImage:
    """Decode the upload in memory. Nothing is written until the caller has passed the
    rate limit, so a rejected upload leaves no file behind."""
    if not payload:
        raise UploadRejected("No photograph was attached to the request.")

    if len(payload) > settings.MAX_UPLOAD_BYTES:
        raise UploadRejected(
            f"The photograph exceeds the maximum limit of {settings.MAX_UPLOAD_BYTES} bytes."
        )

    try:
        image = Image.open(io.BytesIO(payload))
        # verify() checks the stream but leaves the object unusable, so it is reopened.
        image.verify()
        image = Image.open(io.BytesIO(payload))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError):
        raise UploadRejected(UNREADABLE)

    image_format = (image.format or "").upper()
    if image_format not in ALLOWED_FORMATS:
        raise UploadRejected(UNREADABLE)

    suffix, media_type = ALLOWED_FORMATS[image_format]
    return ValidatedImage(payload=payload, suffix=suffix, media_type=media_type, image=image)


def persist(image: ValidatedImage, upload_dir: Path | None = None) -> str:
    """Write the photograph under a generated name and return that name."""
    directory = Path(upload_dir or settings.UPLOAD_DIR)
    directory.mkdir(parents=True, exist_ok=True)

    filename = f"{uuid.uuid4().hex}{image.suffix}"
    (directory / filename).write_bytes(image.payload)
    return filename


def media_type_for(filename: str) -> str:
    suffix = Path(filename).suffix.lower()
    for extension, media_type in ALLOWED_FORMATS.values():
        if suffix == extension:
            return media_type
    return "image/jpeg"
