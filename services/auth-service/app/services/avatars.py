"""Profile pictures (ADR 0009): check an upload, re-encode it, store it.

User-uploaded bytes are never stored or served as they came. An upload must be JPEG, PNG or
WebP by its bytes (never the filename or the declared content type), at most
``AVATAR_MAX_BYTES``, and at most ``AVATAR_MAX_PIXELS`` by its header (checked before anything is
decoded, so a decompression bomb is refused cheaply). It is then decoded and drawn again as a
new 256x256 WebP (centre cover crop): metadata (EXIF with GPS, comments, ICC profiles) is not
carried over, and whatever else was in the file is gone.

Memory: a decoded image costs width x height x bytes per pixel (4 for RGBA), so the pixel cap
is what bounds it. JPEGs are decoded already scaled down (``draft``); every other image is
cropped, converted and shrunk strip by strip right after decoding (never a second full-size
copy), and the original is released at once. Pictures are decoded only on a dedicated pool of
``AVATAR_MAX_CONCURRENT`` threads (malloc arenas, below); a request that can't get one within
``AVATAR_BUSY_TIMEOUT_SECONDS`` is refused (``AvatarsBusy``, 503).
"""

from __future__ import annotations

import ctypes
import ctypes.util
import io
import threading
import uuid
import warnings
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor

from PIL import ExifTags, Image

from app.config_utils import ConfigMapper
from app.services.avatar_storage import user_prefix

AVATAR_SIZE = 256
# Shrink to at least this on the short side before cropping (enough for a sharp 256 px result).
WORKING_SIZE = 2 * AVATAR_SIZE
WEBP_QUALITY = 85
CONTENT_TYPE = "image/webp"

# Pillow's own guard, as a second line behind the explicit header check below.
Image.MAX_IMAGE_PIXELS = 50_000_000

_SIXTEEN_BIT_GREY = {"I;16", "I;16L", "I;16B", "I;16N"}


class UnsupportedImage(Exception):
    """Not JPEG, PNG or WebP (by its bytes): 415."""


class InvalidImage(Exception):
    """Claims to be an image but can't be decoded, or is too large in pixels: 422."""


class AvatarsBusy(Exception):
    """Every processing slot stayed taken for AVATAR_BUSY_TIMEOUT_SECONDS: 503, try again."""


# Decoding runs on its own small pool, never on the request's thread. glibc gives every thread
# that allocates its own malloc arena and keeps freed memory there: with anyio's 40 worker
# threads each decoding now and then, auth-service grew to ~2.4 GiB and stayed there (measured;
# ADR 0009). With AVATAR_MAX_CONCURRENT threads only, at most that many arenas ever hold image
# buffers, and they are trimmed after each picture.
_executor: ThreadPoolExecutor | None = None
_slots: threading.BoundedSemaphore | None = None
_lock = threading.Lock()
EXECUTOR_THREAD_PREFIX = "avatar-decode"


def _pool() -> tuple[ThreadPoolExecutor, threading.BoundedSemaphore]:
    global _executor, _slots
    with _lock:
        if _executor is None or _slots is None:
            size = max(1, ConfigMapper.get().AVATAR_MAX_CONCURRENT)
            _executor = ThreadPoolExecutor(max_workers=size, thread_name_prefix=EXECUTOR_THREAD_PREFIX)
            _slots = threading.BoundedSemaphore(size)
        return _executor, _slots


def shutdown_executor() -> None:
    """Stop the decoding threads (lifespan shutdown); a later picture starts a new pool."""
    global _executor, _slots
    with _lock:
        executor, _executor, _slots = _executor, None, None
    if executor is not None:
        executor.shutdown(wait=True, cancel_futures=True)


def _load_malloc_trim() -> Callable[[int], int] | None:
    """glibc's malloc_trim, or None (musl, macOS, Windows)."""
    try:
        libc = ctypes.CDLL(ctypes.util.find_library("c") or "libc.so.6")
        trim = libc.malloc_trim
    except (OSError, AttributeError):
        return None
    trim.argtypes = [ctypes.c_size_t]
    trim.restype = ctypes.c_int
    return trim


_malloc_trim = _load_malloc_trim()


def _decode_job(data: bytes, fmt: str) -> bytes:
    try:
        return _reencode(data, fmt)
    finally:
        if _malloc_trim is not None:
            # Hand the freed image buffers back to the OS now, not whenever glibc decides to.
            _malloc_trim(0)


def sniff_format(data: bytes) -> str | None:
    """Pillow's format name from the file's magic bytes, or None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "JPEG"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "PNG"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _has_alpha(image: Image.Image) -> bool:
    return image.mode in ("RGBA", "LA", "La", "PA", "RGBa") or (image.mode == "P" and "transparency" in image.info)


def _to_output_mode(image: Image.Image) -> Image.Image:
    """RGB or RGBA (keeping transparency); converts only when the mode differs."""
    if image.mode in _SIXTEEN_BIT_GREY or image.mode == "I":
        # 16-bit grey (0-65535) to 8-bit; convert("L") would clip almost everything to white.
        image = image.convert("I").point(lambda value: value * (1 / 256)).convert("L")
    elif image.mode == "F":
        image = image.convert("L")
    mode = "RGBA" if _has_alpha(image) else "RGB"
    return image if image.mode == mode else image.convert(mode)


# Source rows handled at once per reduction step: a strip is a few MiB however large the image.
STRIP_OUTPUT_ROWS = 16

_ORIENTATION = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}


def _square_working_copy(image: Image.Image) -> Image.Image:
    """The centred square of ``image`` (the cover crop), shrunk by an integer factor to about
    WORKING_SIZE, in RGB or RGBA, built strip by strip.

    Never a full-size copy: converting or reducing a whole RGBA image makes a premultiplied copy
    as large as the decoded one (measured: 64 MiB -> 128 MiB peak at the pixel cap). Strips of
    STRIP_OUTPUT_ROWS output rows are cropped, converted and reduced one at a time instead.
    """
    width, height = image.size
    side = min(width, height)
    left, top = (width - side) // 2, (height - side) // 2
    factor = max(1, side // WORKING_SIZE)
    out_side = side // factor
    used = out_side * factor
    out = Image.new("RGBA" if _has_alpha(image) else "RGB", (out_side, out_side))
    rows = STRIP_OUTPUT_ROWS * factor
    for y in range(0, used, rows):
        part = image.crop((left, top + y, left + used, top + min(y + rows, used)))
        part = _to_output_mode(part)
        if factor > 1:
            part = part.reduce(factor)
        out.paste(part, (0, y // factor))
        del part
    return out


def process_avatar(data: bytes) -> bytes:
    """A clean 256x256 WebP made from ``data``.

    Raises UnsupportedImage (415), InvalidImage (422) or AvatarsBusy (503).
    """
    fmt = sniff_format(data)
    if fmt is None:
        raise UnsupportedImage("Only JPEG, PNG and WebP images are accepted")
    settings = ConfigMapper.get()
    executor, slots = _pool()
    # A slot per decoding thread: nothing queues behind a busy pool for longer than the timeout.
    if not slots.acquire(timeout=settings.AVATAR_BUSY_TIMEOUT_SECONDS):
        raise AvatarsBusy("Too many pictures are being processed right now")
    try:
        return executor.submit(_decode_job, data, fmt).result()
    finally:
        slots.release()


def _reencode(data: bytes, fmt: str) -> bytes:
    settings = ConfigMapper.get()
    max_pixels = settings.AVATAR_MAX_PIXELS
    if fmt != "JPEG":  # decoded at full size: width x height x 4 bytes
        max_pixels = min(max_pixels, settings.AVATAR_MAX_PIXELS_FULL_DECODE)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data), formats=[fmt]) as opened:
                width, height = opened.size  # from the header; nothing decoded yet
                if width < 1 or height < 1 or width * height > max_pixels:
                    raise InvalidImage("The image has too many pixels")
                opened.seek(0)  # animated WebP/PNG: the first frame
                if fmt == "JPEG":
                    # Decode at 1/2, 1/4 or 1/8 scale straight away: a fraction of the memory.
                    opened.draft(opened.mode if opened.mode in ("L", "RGB") else None, (WORKING_SIZE, WORKING_SIZE))
                opened.load()
                orientation = opened.getexif().get(ExifTags.Base.Orientation)
                square = _square_working_copy(opened)
            # The decoded original is closed here; only the small square remains.
            if orientation in _ORIENTATION:
                # Upright (the camera's EXIF orientation); the EXIF itself is dropped below.
                square = square.transpose(_ORIENTATION[orientation])
            fitted = square.resize((AVATAR_SIZE, AVATAR_SIZE), Image.Resampling.LANCZOS)
            del square
    except (UnsupportedImage, InvalidImage):
        raise
    except (Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        raise InvalidImage("The image has too many pixels") from exc
    except Exception as exc:  # pylint: disable=broad-except
        # Truncated, corrupt or hostile files: Pillow raises many kinds (OSError, SyntaxError, ...).
        raise InvalidImage("The image could not be read") from exc

    # A brand-new image from the pixels alone: no info dict, no EXIF, no ICC profile, no text.
    clean = Image.frombytes(fitted.mode, fitted.size, fitted.tobytes())
    out = io.BytesIO()
    clean.save(out, format="WEBP", quality=WEBP_QUALITY, method=4, exif=b"", icc_profile=None)
    return out.getvalue()


def new_key(user_id: object) -> str:
    """``avatars/<user_id>/<random uuid>.webp``: a new, unguessable key per upload."""
    return f"{user_prefix(user_id)}{uuid.uuid4()}.webp"
