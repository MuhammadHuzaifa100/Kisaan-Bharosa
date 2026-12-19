"""Turning an upload into a stored photograph, or refusing it.

The client's filename and declared content type are never trusted. The file is decoded
first, the format is read from the decoded image, and the stored name is generated. That
keeps an .svg or .html upload from being written into a directory that a browser can
reach, which is the whole reason this module exists separately from the router.

Three ceilings keep an upload from deciding how much memory the process is allowed to
use: a byte cap applied while the body is still being read, a pixel count above which the
file is refused before its pixels are allocated, and a dimension above which the decoded
image is downscaled. Pillow allocates about four bytes per pixel, so an image of 169
megapixels costs roughly 650 MB before anything else would notice.

What is stored is not the uploaded file. The decoded pixels are re-encoded, which drops
the EXIF block and any embedded GPS position that a grower's phone wrote into the photo,
and orients the image the way it was displayed. The photograph is personal data; the
location in it is not needed to inspect a seed bag.
"""

import io
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

from PIL import Image, ImageOps, UnidentifiedImageError

from app.config import settings

ALLOWED_FORMATS = {
    "JPEG": (".jpg", "image/jpeg"),
    "PNG": (".png", "image/png"),
    "WEBP": (".webp", "image/webp"),
}

UNREADABLE = "The upload is not a readable JPEG, PNG or WEBP image."
TOO_LARGE = "The photograph exceeds the maximum limit of {limit} bytes."

# Above any current phone camera's output, and far below what a decompression bomb asks
# for. A file larger than this is refused before its pixels are allocated.
MAX_DECODE_PIXELS = 24_000_000
# The longest side the decoded image is allowed to keep. The vision model gains nothing
# from a larger photo, and this is the size that is actually held in memory.
MAX_STORED_DIMENSION = 2048
STORED_QUALITY = 90
READ_CHUNK_BYTES = 64 * 1024

# The decode ceiling is enforced by Pillow as well, so a format that reports a small size
# and then decodes a large one is still refused.
Image.MAX_IMAGE_PIXELS = MAX_DECODE_PIXELS


class UploadRejected(Exception):
    def __init__(self, detail: str, status_code: int = 400) -> None:
        super().__init__(detail)
        self.detail = detail
        self.status_code = status_code


@dataclass(frozen=True)
class ValidatedImage:
    """The bytes that will be stored and analysed, already sanitised."""

    payload: bytes
    suffix: str
    media_type: str
    width: int
    height: int


def read_limited(stream: BinaryIO, limit: int | None = None) -> bytes:
    """Read the upload in chunks and stop at the cap.

    ``UploadFile.file.read()`` without a size reads the whole body first and only then
    lets a caller notice it is too big, so a 2 GB upload is 2 GB of process memory. This
    reads one chunk at a time and refuses as soon as the cap is crossed.
    """
    ceiling = settings.MAX_UPLOAD_BYTES if limit is None else limit
    buffer = bytearray()
    while True:
        chunk = stream.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        buffer.extend(chunk)
        if len(buffer) > ceiling:
            raise UploadRejected(TOO_LARGE.format(limit=ceiling), status_code=413)
    return bytes(buffer)


def validate_image(payload: bytes) -> ValidatedImage:
    """Decode the upload in memory and return sanitised bytes.

    Nothing is written until the caller has passed the rate limit, so a rejected upload
    leaves no file behind.
    """
    if not payload:
        raise UploadRejected("No photograph was attached to the request.")

    if len(payload) > settings.MAX_UPLOAD_BYTES:
        raise UploadRejected(TOO_LARGE.format(limit=settings.MAX_UPLOAD_BYTES), status_code=413)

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
        decoded = _decode_within_ceiling(image)
        stored = _encode_stripped(decoded, image_format)
    except (OSError, ValueError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise UploadRejected(UNREADABLE) from None

    suffix, media_type = ALLOWED_FORMATS[image_format]
    return ValidatedImage(
        payload=stored,
        suffix=suffix,
        media_type=media_type,
        width=decoded.width,
        height=decoded.height,
    )


def _decode_within_ceiling(image: Image.Image) -> Image.Image:
    """Decode the pixels, orient them, and leave the image no larger than the ceiling.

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

    # Applies the orientation tag, then the tag has no further meaning because the stored
    # copy is re-encoded without metadata.
    oriented = ImageOps.exif_transpose(image)

    width, height = oriented.size
    longest = max(width, height)
    if longest > MAX_STORED_DIMENSION:
        scale = MAX_STORED_DIMENSION / longest
        oriented.thumbnail(
            (max(1, round(width * scale)), max(1, round(height * scale))),
            Image.Resampling.LANCZOS,
        )
    return oriented


def _encode_stripped(image: Image.Image, image_format: str) -> bytes:
    """Re-encode the pixels only. No EXIF, no ICC profile, no trailing metadata."""
    buffer = io.BytesIO()
    if image_format == "JPEG":
        image.convert("RGB").save(buffer, format="JPEG", quality=STORED_QUALITY, optimize=True)
    elif image_format == "PNG":
        if image.mode not in ("RGB", "RGBA", "L", "LA", "P"):
            image = image.convert("RGB")
        image.save(buffer, format="PNG", optimize=True)
    else:
        image.convert("RGB").save(buffer, format="WEBP", quality=STORED_QUALITY)
    return buffer.getvalue()


def persist(image: ValidatedImage, upload_dir: Path | None = None) -> str:
    """Write the sanitised photograph under a generated name and return that name."""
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
