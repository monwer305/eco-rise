"""Profile pictures (ADR 0009): check an upload, re-encode it, store it.

User-uploaded bytes are never stored or served as they came. An upload must be JPEG, PNG or
WebP by its bytes (never the filename or the declared content type), at most
``AVATAR_MAX_BYTES``, and at most ``AVATAR_MAX_PIXELS`` by its header (checked before anything is
decoded, so a decompression bomb is refused cheaply). It is then decoded and drawn again as a
new 256x256 WebP (centre cover crop): metadata (EXIF with GPS, comments, ICC profiles) is not
carried over, and whatever else was in the file is gone.
"""

from __future__ import annotations

import io
import uuid
import warnings

from PIL import Image, ImageOps

from app.config_utils import ConfigMapper
from app.services.avatar_storage import user_prefix

AVATAR_SIZE = 256
WEBP_QUALITY = 85
CONTENT_TYPE = "image/webp"

# Pillow's own guard, as a second line behind the explicit header check below.
Image.MAX_IMAGE_PIXELS = 50_000_000


class UnsupportedImage(Exception):
    """Not JPEG, PNG or WebP (by its bytes): 415."""


class InvalidImage(Exception):
    """Claims to be an image but can't be decoded, or is too large in pixels: 422."""


def sniff_format(data: bytes) -> str | None:
    """Pillow's format name from the file's magic bytes, or None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def reencode(data: bytes) -> bytes:
    """A clean 256x256 WebP made from ``data``; raises UnsupportedImage or InvalidImage."""
    fmt = sniff_format(data)
    if fmt is None:
        raise UnsupportedImage("Only JPEG, PNG and WebP images are accepted")
    max_pixels = ConfigMapper.get().AVATAR_MAX_PIXELS
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[fmt]) as image:
                width, height = image.size  # from the header; nothing decoded yet
                if width < 1 or height < 1 or width * height > max_pixels:
                    raise InvalidImage("The image has too many pixels")
                image.seek(0)  # animated WebP/PNG: the first frame
                image.load()
                image = ImageOps.exif_transpose(image) or image  # turn it upright, then forget EXIF
                has_alpha = image.mode in ("RGBA", "LA", "PA") or (
                    image.mode == "P" and "transparency" in image.info
                )
                mode = "RGBA" if has_alpha else "RGB"
                fitted = ImageOps.fit(
                    image.convert(mode),
                    (AVATAR_SIZE, AVATAR_SIZE),
                    method=Image.Resampling.LANCZOS,
                    centering=(0.5, 0.5),
                )
    except (UnsupportedImage, InvalidImage):
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InvalidImage("The image has too many pixels") from exc
    except Exception as exc:  # pylint: disable=broad-except
        # Truncated, corrupt or hostile files: Pillow raises many kinds (OSError, SyntaxError, ...).
        raise InvalidImage("The image could not be read") from exc

    # A brand-new image from the pixels alone: no info dict, no EXIF, no ICC profile, no text.
    clean = Image.frombytes(mode, fitted.size, fitted.tobytes())
    out = io.BytesIO()
    clean.save(out, format="WEBP", quality=WEBP_QUALITY, method=4, exif=b"", icc_profile=None)
    return out.getvalue()


def new_key(user_id: object) -> str:
    """``avatars/<user_id>/<random uuid>.webp``: a new, unguessable key per upload."""
    return f"{user_prefix(user_id)}{uuid.uuid4()}.webp"
