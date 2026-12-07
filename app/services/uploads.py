"""Turning an upload into a stored photograph, or refusing it.

The client's filename and declared content type are never trusted. The file is decoded
first, the format is read from the decoded image, and the stored name is generated. That
keeps an .svg or .html upload from being written into a directory that a browser can
reach, which is the whole reason this module exists separately from the router.

Two ceilings keep an upload from deciding how much memory the process is allowed to use:
a pixel count above which the file is simply refused, and a dimension above which the
decoded image is downscaled. Pillow allocates about four bytes per pixel, so an image of
169 megapixels costs roughly 650 MB before the first check would otherwise run.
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

# Above any current phone camera's output, and far below what a decompression bomb asks
# for. A file larger than this is refused before its pixels are allocated.
MAX_DECODE_PIXELS = 24_000_000
# The longest side the decoded image is allowed to keep. The vision model gains nothing
# from a larger photo, and this is the size that is actually held in memory.
MAX_STORED_DIMENSION = 2048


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
        # verify() checks the stream but leaves the object unusable, so it is reopened.
        probe = Image.open(io.BytesIO(payload))
        probe.verify()
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise UploadRejected(UNREADABLE) from None

    try:
        image = Image.open(io.BytesIO(payload))
        width, height = image.size
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError):
        raise UploadRejected(UNREADABLE) from None

    image_format = (image.format or "").upper()
    if image_format not in ALLOWED_FORMATS or width <= 0 or height <= 0:
        raise UploadRejected(UNREADABLE)

    # Checked from the header alone: no pixels have been allocated yet.
    if width * height > MAX_DECODE_PIXELS:
        raise UploadRejected(
            f"The photograph is {width}x{height} pixels, above the "
            f"{MAX_DECODE_PIXELS // 1_000_000} megapixel limit. Please upload a smaller "
            "photograph."
        )

    try:
        _decode_within_ceiling(image)
    except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise UploadRejected(UNREADABLE) from None

    suffix, media_type = ALLOWED_FORMATS[image_format]
    return ValidatedImage(payload=payload, suffix=suffix, media_type=media_type, image=image)


def _decode_within_ceiling(image: Image.Image) -> None:
    """Decode the pixels and leave the image no larger than the stored ceiling.

    A JPEG can be decoded at a reduced scale by libjpeg through ``draft``, which skips
    most of the pixels instead of allocating all of them and shrinking afterwards. Other
    formats have no such shortcut, which is why the pixel ceiling above is checked first.
    """
    width, height = image.size
    longest = max(width, height)

    if longest > MAX_STORED_DIMENSION and image.format == "JPEG":
        scale = MAX_STORED_DIMENSION / longest
        image.draft(
            "RGB",
            (max(1, round(width * scale)), max(1, round(height * scale))),
        )

    image.load()

    width, height = image.size
    longest = max(width, height)
    if longest > MAX_STORED_DIMENSION:
        scale = MAX_STORED_DIMENSION / longest
        image.thumbnail(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )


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
