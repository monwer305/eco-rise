"""Profile pictures (Phase 2, ADR 0009): checked, re-encoded, stored, deleted."""

from __future__ import annotations

import io
import re
import struct
import subprocess
import sys
import threading
import time
import uuid
import zlib
from pathlib import Path

import boto3
import httpx
import pytest
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from PIL import ExifTags, Image, JpegImagePlugin

from app.models import AccountDeletion, User
from app.services import account_deletion, avatar_storage, avatars

PASSWORD = "Passphrase!1"
BASE = "https://media.test/test-avatars"
SECRET = "avatar-test-secret"


def _user(client: TestClient, name: str = "Ana") -> tuple[str, dict]:
    email = f"av_{uuid.uuid4().hex}@example.com"
    created = client.post("/auth/register", json={"email": email, "password": PASSWORD, "display_name": name})
    assert created.status_code == 201, created.text
    token = client.post("/auth/login", json={"email": email, "password": PASSWORD}).json()["access_token"]
    return created.json()["id"], {"Authorization": f"Bearer {token}"}


def _image(fmt: str, size: tuple[int, int] = (800, 600), mode: str = "RGB", **save) -> bytes:
    color = (30, 160, 90, 128) if mode == "RGBA" else (30, 160, 90) if mode == "RGB" else 0
    out = io.BytesIO()
    Image.new(mode, size, color).save(out, format=fmt, **save)
    return out.getvalue()


def _jpeg_with_gps() -> bytes:
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "TestCam"
    exif[ExifTags.Base.Orientation] = 1
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    gps[ExifTags.GPS.GPSLatitudeRef] = "N"
    gps[ExifTags.GPS.GPSLatitude] = (52.0, 31.0, 12.0)
    gps[ExifTags.GPS.GPSLongitudeRef] = "E"
    gps[ExifTags.GPS.GPSLongitude] = (13.0, 24.0, 36.0)
    return _image("JPEG", exif=exif.tobytes())


def _put(client: TestClient, auth: dict, data: bytes, filename: str = "me.png", content_type: str = "image/png"):
    return client.put("/users/me/avatar", headers=auth, files={"file": (filename, data, content_type)})


def _stored(avatar_store, user_id: str) -> list[str]:
    return sorted(k for k in avatar_store.objects if k.startswith(f"avatars/{user_id}/"))


def _open(avatar_store, key: str) -> Image.Image:
    data, content_type = avatar_store.objects[key]
    assert content_type == "image/webp"
    image = Image.open(io.BytesIO(data))
    assert image.format == "WEBP" and image.size == (256, 256)
    return image


# --- upload ---


def test_upload_reencodes_to_a_256px_webp_without_metadata(client: TestClient, avatar_store, db_session):
    user_id, auth = _user(client)
    original = _jpeg_with_gps()
    assert Image.open(io.BytesIO(original)).getexif().get_ifd(ExifTags.IFD.GPSInfo)  # the input has GPS

    response = _put(client, auth, original, "holiday.jpg", "image/jpeg")
    assert response.status_code == 200, response.text
    body = response.json()
    [key] = _stored(avatar_store, user_id)
    assert re.fullmatch(rf"avatars/{user_id}/[0-9a-f-]{{36}}\.webp", key)
    assert body["avatar_url"] == f"{BASE}/{key}"
    assert body["settings"]["units"] == "metric"  # the full profile, as /users/me
    assert client.get("/users/me", headers=auth).json()["avatar_url"] == body["avatar_url"]
    assert db_session.get(User, uuid.UUID(user_id)).avatar_url == body["avatar_url"]

    image = _open(avatar_store, key)
    assert "exif" not in image.info and not image.getexif()
    assert "icc_profile" not in image.info
    stored_bytes = avatar_store.objects[key][0]
    assert b"TestCam" not in stored_bytes and b"Exif" not in stored_bytes


def test_png_with_alpha_keeps_its_transparency(client: TestClient, avatar_store):
    user_id, auth = _user(client)
    assert _put(client, auth, _image("PNG", (300, 500), "RGBA")).status_code == 200
    image = _open(avatar_store, _stored(avatar_store, user_id)[0])
    assert image.mode == "RGBA"
    assert image.getpixel((128, 128))[3] == 128


def test_webp_and_extreme_shapes_are_cropped_from_the_centre(client: TestClient, avatar_store):
    user_id, auth = _user(client)
    assert _put(client, auth, _image("WEBP", (64, 64)), "a.webp", "image/webp").status_code == 200
    tall = _put(client, auth, _image("PNG", (1, 20000)))
    assert tall.status_code == 200, tall.text
    _open(avatar_store, _stored(avatar_store, user_id)[0])


def test_the_type_comes_from_the_bytes_not_the_name(client: TestClient, avatar_store):
    _, auth = _user(client)
    # A PNG called .txt and sent as text/plain is fine...
    assert _put(client, auth, _image("PNG", (40, 40)), "notes.txt", "text/plain").status_code == 200
    # ...while anything that isn't JPEG, PNG or WebP is 415, whatever it claims.
    for data in (b"<svg xmlns='http://www.w3.org/2000/svg'/>", _image("GIF", (10, 10), "P"), b"hello", b""):
        response = _put(client, auth, data, "me.png", "image/png")
        assert response.status_code == 415, data[:10]
        assert response.json()["error"]["code"] == "unsupported_media_type"


def test_undecodable_files_are_422(client: TestClient, avatar_store):
    _, auth = _user(client)
    truncated = _image("PNG", (200, 200))[:60]
    for data in (b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, truncated, b"\xff\xd8\xff" + b"garbage" * 20):
        response = _put(client, auth, data)
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_image"
    assert avatar_store.objects == {}


def test_a_decompression_bomb_is_refused_before_decoding(client: TestClient, avatar_store):
    _, auth = _user(client)
    bomb = _image("PNG", (10_000, 10_000), "1", optimize=True)  # 100 M pixels in a few KB
    assert len(bomb) < 2 * 1024 * 1024
    response = _put(client, auth, bomb)
    assert response.status_code == 422
    assert response.json()["error"] == {"code": "invalid_image", "message": "The image has too many pixels"}
    assert avatar_store.objects == {}


def test_too_large_uploads_are_413(client: TestClient, avatar_store, test_settings):
    _, auth = _user(client)
    big = b"\x89PNG\r\n\x1a\n" + b"\x00" * test_settings.AVATAR_MAX_BYTES
    response = _put(client, auth, big)
    assert response.status_code == 413
    assert response.json()["error"]["code"] == "payload_too_large"
    # Refused by the declared length alone, too.
    declared = client.put(
        "/users/me/avatar",
        headers={**auth, "content-type": "multipart/form-data; boundary=x", "content-length": str(50 * 1024 * 1024)},
        content=b"--x--",
    )
    assert declared.status_code == 413
    assert avatar_store.objects == {}


def test_the_body_must_be_multipart_with_a_file_field(client: TestClient):
    _, auth = _user(client)
    raw = client.put("/users/me/avatar", headers={**auth, "content-type": "image/png"}, content=_image("PNG", (10, 10)))
    assert raw.status_code == 415
    other_field = client.put("/users/me/avatar", headers=auth, files={"photo": ("a.png", _image("PNG", (10, 10)), "image/png")})
    assert other_field.status_code == 422
    assert client.put("/users/me/avatar", files={"file": ("a.png", b"x", "image/png")}).status_code in (401, 403)


def test_a_new_picture_replaces_the_old_one(client: TestClient, avatar_store):
    user_id, auth = _user(client)
    first = _put(client, auth, _image("PNG", (50, 50))).json()["avatar_url"]
    second = _put(client, auth, _image("JPEG", (50, 50)), "b.jpg", "image/jpeg").json()["avatar_url"]
    assert first != second
    assert [f"{BASE}/{k}" for k in _stored(avatar_store, user_id)] == [second]


def test_storage_down_is_503_and_changes_nothing(client: TestClient, avatar_store):
    user_id, auth = _user(client)
    url = _put(client, auth, _image("PNG", (50, 50))).json()["avatar_url"]
    avatar_store.fail = True
    response = _put(client, auth, _image("PNG", (60, 60)))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "avatars_unavailable"
    assert "media.test" not in response.text and "test-avatars" not in response.text
    assert client.get("/users/me", headers=auth).json()["avatar_url"] == url
    assert client.delete("/users/me/avatar", headers=auth).status_code == 503
    assert client.get("/users/me", headers=auth).json()["avatar_url"] == url
    assert len(_stored(avatar_store, user_id)) == 1


def test_old_picture_left_behind_by_a_failed_cleanup_is_swept_later(client: TestClient, avatar_store, monkeypatch):
    user_id, auth = _user(client)
    _put(client, auth, _image("PNG", (50, 50)))
    real_delete = avatar_store.delete_prefix

    def failing_delete(prefix, keep=()):
        raise avatar_storage.StorageUnavailable("down")

    monkeypatch.setattr(avatar_store, "delete_prefix", failing_delete)
    assert _put(client, auth, _image("PNG", (60, 60))).status_code == 200  # the upload itself worked
    assert len(_stored(avatar_store, user_id)) == 2
    monkeypatch.setattr(avatar_store, "delete_prefix", real_delete)
    assert client.delete("/users/me/avatar", headers=auth).status_code == 204
    assert _stored(avatar_store, user_id) == []


def test_avatars_off_is_503(client: TestClient, monkeypatch, test_settings):
    _, auth = _user(client)
    monkeypatch.setattr(avatar_storage, "_override", None)
    monkeypatch.setattr(test_settings, "AVATAR_BUCKET", None)
    response = _put(client, auth, _image("PNG", (10, 10)))
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "avatars_unavailable"


# --- removal ---


def test_removing_the_picture(client: TestClient, avatar_store):
    user_id, auth = _user(client)
    _put(client, auth, _image("PNG", (50, 50)))
    response = client.delete("/users/me/avatar", headers=auth)
    assert response.status_code == 204 and response.content == b""
    assert _stored(avatar_store, user_id) == []
    assert client.get("/users/me", headers=auth).json()["avatar_url"] is None
    assert client.delete("/users/me/avatar", headers=auth).status_code == 204  # again: fine
    assert client.delete("/users/me/avatar").status_code in (401, 403)


# --- who sees it ---


def test_others_see_the_picture_only_of_public_people(client: TestClient, test_settings, monkeypatch):
    monkeypatch.setattr(test_settings, "INTERNAL_SECRET", SECRET)
    public_id, public_auth = _user(client, "Pia")
    anon_id, anon_auth = _user(client, "Ann")
    public_url = _put(client, public_auth, _image("PNG", (50, 50))).json()["avatar_url"]
    _put(client, anon_auth, _image("PNG", (50, 50)))
    client.patch("/users/me", headers=public_auth, json={"visibility": "public"})

    items = client.get(
        "/internal/users/profiles", params=[("ids", public_id), ("ids", anon_id)], headers={"X-Internal-Secret": SECRET}
    ).json()["items"]
    assert items == [{"id": public_id, "display_name": "Pia", "avatar_url": public_url}]


def test_the_picture_is_in_the_export(client: TestClient):
    _, auth = _user(client)
    url = _put(client, auth, _image("PNG", (50, 50))).json()["avatar_url"]
    assert client.get("/users/me/export", headers=auth).json()["avatar_url"] == url


# --- account deletion ---


def _delete_account(client: TestClient, auth: dict):
    return client.request("DELETE", "/users/me", headers=auth, json={"password": PASSWORD})


def test_deleting_the_account_deletes_the_picture(client: TestClient, avatar_store, db_session, downstream_services):
    downstream_services.handler = lambda r: httpx.Response(204)
    user_id, auth = _user(client)
    _put(client, auth, _image("PNG", (50, 50)))
    assert _delete_account(client, auth).status_code == 202
    assert _stored(avatar_store, user_id) == []
    assert db_session.query(AccountDeletion).count() == 0


def test_storage_down_keeps_only_the_picture_step_waiting(client: TestClient, avatar_store, db_session, downstream_services):
    downstream_services.handler = lambda r: httpx.Response(204)
    user_id, auth = _user(client)
    _put(client, auth, _image("PNG", (50, 50)))
    avatar_store.fail = True
    assert _delete_account(client, auth).status_code == 202  # never blocked by storage

    deletion = db_session.get(AccountDeletion, uuid.UUID(user_id))
    assert deletion.activity_done_at is not None and deletion.leaderboard_done_at is not None
    assert deletion.avatar_done_at is None and deletion.attempts == 1
    assert deletion.last_error == "StorageUnavailable: avatar storage failed (test)"

    avatar_store.fail = False
    deletion.next_attempt_at = deletion.requested_at
    db_session.commit()
    downstream_services.requests.clear()
    with account_deletion._http_client() as http:
        assert account_deletion.process_due_deletions(db_session, http) == 1
    assert downstream_services.requests == []  # the services aren't asked again
    assert _stored(avatar_store, user_id) == []


def test_without_storage_or_picture_there_is_no_picture_step(client: TestClient, db_session, monkeypatch, test_settings):
    monkeypatch.setattr(avatar_storage, "_override", None)
    monkeypatch.setattr(test_settings, "AVATAR_BUCKET", None)
    user_id, auth = _user(client)
    assert _delete_account(client, auth).status_code == 202
    assert db_session.get(AccountDeletion, uuid.UUID(user_id)).avatar_done_at is not None


# --- the S3 adapter ---


@pytest.fixture()
def s3():
    client = boto3.client(
        "s3", region_name="us-east-1", aws_access_key_id="test", aws_secret_access_key="test", endpoint_url="http://s3.test"
    )
    with Stubber(client) as stub:
        yield client, stub
        stub.assert_no_pending_responses()


def test_s3_put_and_prefix_delete(s3):
    client, stub = s3
    storage = avatar_storage.S3AvatarStorage(client, "bucket")
    stub.add_response(
        "put_object",
        {},
        {
            "Bucket": "bucket",
            "Key": "avatars/u/new.webp",
            "Body": b"img",
            "ContentType": "image/webp",
            "CacheControl": "public, max-age=31536000, immutable",
        },
    )
    storage.put("avatars/u/new.webp", b"img", "image/webp")

    stub.add_response(
        "list_objects_v2",
        {"Contents": [{"Key": "avatars/u/old.webp"}, {"Key": "avatars/u/new.webp"}], "IsTruncated": False},
        {"Bucket": "bucket", "Prefix": "avatars/u/"},
    )
    stub.add_response(
        "delete_objects",
        {},
        {"Bucket": "bucket", "Delete": {"Objects": [{"Key": "avatars/u/old.webp"}], "Quiet": True}},
    )
    assert storage.delete_prefix("avatars/u/", keep={"avatars/u/new.webp"}) == 1


def test_s3_errors_become_storage_unavailable_without_details(s3):
    client, stub = s3
    storage = avatar_storage.S3AvatarStorage(client, "bucket")
    stub.add_client_error("put_object", service_error_code="AccessDenied", http_status_code=403)
    with pytest.raises(avatar_storage.StorageUnavailable) as raised:
        storage.put("avatars/u/x.webp", b"img", "image/webp")
    assert str(raised.value) == "avatar storage failed (put)"


def test_sniffing():
    assert avatars.sniff_format(_image("PNG", (2, 2))) == "PNG"
    assert avatars.sniff_format(_image("JPEG", (2, 2))) == "JPEG"
    assert avatars.sniff_format(_image("WEBP", (2, 2))) == "WEBP"
    assert avatars.sniff_format(b"RIFF\x00\x00\x00\x00WAVE") is None


# --- memory, odd modes, orientation (review round 1) ---


def _png_16bit(path: Path, width: int, height: int, color_type: int, pixel: bytes) -> None:
    """A 16-bit PNG written row by row (Pillow can't save 16-bit RGBA itself)."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    packer = zlib.compressobj(9)
    row = b"\x00" + pixel * width
    idat = b"".join(packer.compress(row) for _ in range(height)) + packer.flush()
    header = struct.pack(">IIBBBBB", width, height, 16, color_type, 0, 0, 0)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", idat) + chunk(b"IEND", b""))


def test_16_bit_images_are_handled(client: TestClient, avatar_store, tmp_path):
    user_id, auth = _user(client)
    grey = tmp_path / "grey16.png"
    _png_16bit(grey, 600, 600, 0, struct.pack(">H", 0x8000))  # mid grey
    assert _put(client, auth, grey.read_bytes()).status_code == 200
    image = _open(avatar_store, _stored(avatar_store, user_id)[0])
    r, g, b = image.convert("RGB").getpixel((128, 128))
    assert 120 <= r <= 136 and r == g == b  # scaled to 8 bits, not clipped to white

    rgba = tmp_path / "rgba16.png"
    _png_16bit(rgba, 1200, 900, 6, struct.pack(">HHHH", 0x1000, 0x9000, 0x4000, 0x8000))
    assert _put(client, auth, rgba.read_bytes()).status_code == 200
    image = _open(avatar_store, _stored(avatar_store, user_id)[0])
    assert image.mode == "RGBA"


def test_jpeg_is_decoded_scaled_down(client: TestClient, avatar_store, monkeypatch):
    _, auth = _user(client)
    drafts: list[tuple] = []
    real_draft = JpegImagePlugin.JpegImageFile.draft

    def spy(self, mode, size):
        result = real_draft(self, mode, size)
        drafts.append((size, result, self.size))
        return result

    monkeypatch.setattr(JpegImagePlugin.JpegImageFile, "draft", spy)
    assert _put(client, auth, _image("JPEG", (4000, 3000)), "big.jpg", "image/jpeg").status_code == 200
    [(requested, applied, decoded_size)] = drafts
    assert requested == (512, 512) and applied is not None
    assert decoded_size == (1000, 750)  # 1/4 scale: never the full 12 MP in memory


def test_orientation_survives_the_early_shrink(client: TestClient, avatar_store):
    """EXIF orientation 6 (rotate 90 degrees clockwise): left half red becomes the top half."""
    user_id, auth = _user(client)
    image = Image.new("RGB", (2000, 1000), (0, 0, 255))
    image.paste((255, 0, 0), (0, 0, 1000, 1000))
    exif = Image.Exif()
    exif[ExifTags.Base.Orientation] = 6
    out = io.BytesIO()
    image.save(out, format="JPEG", exif=exif.tobytes())
    assert _put(client, auth, out.getvalue(), "r.jpg", "image/jpeg").status_code == 200
    result = _open(avatar_store, _stored(avatar_store, user_id)[0]).convert("RGB")
    top, bottom = result.getpixel((128, 30)), result.getpixel((128, 226))
    assert top[0] > 200 and top[2] < 60  # red on top
    assert bottom[2] > 200 and bottom[0] < 60  # blue below


_MEASURE = """
import sys, types
sys.path.insert(0, {root!r})
from app.config_utils import ConfigMapper
settings = types.SimpleNamespace(AVATAR_MAX_PIXELS={max_pixels}, AVATAR_MAX_PIXELS_FULL_DECODE={max_full},
                                 AVATAR_MAX_CONCURRENT=2, AVATAR_BUSY_TIMEOUT_SECONDS=5)
ConfigMapper.get = classmethod(lambda cls: settings)
from app.services import avatars

def kib(field):
    for line in open("/proc/self/status"):
        if line.startswith(field + ":"):
            return int(line.split()[1])

data = open({path!r}, "rb").read()
avatars.process_avatar(open({warmup!r}, "rb").read())  # load the codecs first
with open("/proc/self/clear_refs", "w") as refs:
    refs.write("5")  # reset the high-water mark (VmHWM) to the current RSS
before = kib("VmRSS")
avatars.process_avatar(data)
print((kib("VmHWM") - before) / 1024)
"""


@pytest.mark.skipif(not Path("/proc/self/clear_refs").exists(), reason="needs Linux /proc (VmHWM)")
@pytest.mark.parametrize(
    ("kind", "budget_mib"),
    [
        # PNG at its cap (3072x3072): decoded RGBA is 36 MiB; strips and the result add little.
        ("png_rgba", 48),
        ("png_rgba16", 48),  # 16-bit PNGs decode to 8 bits per channel: the same 36 MiB
        # JPEG at AVATAR_MAX_PIXELS (4096x4096) decodes at 1/8 scale (512x512): a few MiB.
        ("jpeg", 16),
    ],
)
def test_the_largest_allowed_image_stays_within_a_memory_budget(tmp_path, test_settings, kind, budget_mib):
    """Peak extra memory for one picture at its format's pixel cap, in a fresh interpreter: the
    process's resident high-water mark (VmHWM, reset just before), so Pillow's own buffers count
    too (tracemalloc only sees Python's allocations, not Pillow's)."""
    cap = test_settings.AVATAR_MAX_PIXELS if kind == "jpeg" else test_settings.AVATAR_MAX_PIXELS_FULL_DECODE
    side = int(cap**0.5)
    path = tmp_path / f"{kind}.img"
    if kind == "png_rgba":
        Image.new("RGBA", (side, side), (30, 160, 90, 200)).save(path, format="PNG")
    elif kind == "png_rgba16":
        _png_16bit(path, side, side, 6, struct.pack(">HHHH", 0x1000, 0x9000, 0x4000, 0x8000))
    else:
        Image.new("RGB", (side, side), (30, 160, 90)).save(path, format="JPEG", quality=80)
    assert path.stat().st_size <= test_settings.AVATAR_MAX_BYTES
    warmup = tmp_path / "warmup.png"
    Image.new("RGB", (8, 8)).save(warmup, format="PNG")
    root = str(Path(__file__).resolve().parents[1])
    script = _MEASURE.format(root=root, max_pixels=test_settings.AVATAR_MAX_PIXELS,
        max_full=test_settings.AVATAR_MAX_PIXELS_FULL_DECODE,
        path=str(path), warmup=str(warmup))
    result = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=120, cwd=root)
    assert result.returncode == 0, result.stderr[-2000:]
    peak_mib = float(result.stdout.strip().splitlines()[-1])
    print(f"{kind}: +{peak_mib:.1f} MiB")
    assert peak_mib < budget_mib


def test_at_most_n_pictures_are_decoded_at_once(client: TestClient, avatar_store, monkeypatch, test_settings):
    _, auth = _user(client)
    monkeypatch.setattr(test_settings, "AVATAR_BUSY_TIMEOUT_SECONDS", 0.1)
    avatars.shutdown_executor()
    monkeypatch.setattr(test_settings, "AVATAR_MAX_CONCURRENT", 1)
    _, slots = avatars._pool()  # pylint: disable=protected-access
    slots.acquire()  # someone else is decoding
    try:
        busy = _put(client, auth, _image("PNG", (50, 50)))
    finally:
        slots.release()
    assert busy.status_code == 503
    assert busy.json()["error"]["code"] == "avatars_busy"
    assert busy.headers["Retry-After"] == "5"
    assert avatar_store.objects == {}
    assert _put(client, auth, _image("PNG", (50, 50))).status_code == 200  # free again
    avatars.shutdown_executor()  # back to the configured size for later tests


def test_uploads_are_rate_limited_per_person(client: TestClient, monkeypatch, test_settings):
    calls: list[tuple] = []

    def limiter(bucket, identifier, limit, window_seconds):
        calls.append((bucket, identifier, limit, window_seconds))
        return 1800 if len(calls) > 1 else None

    monkeypatch.setattr("app.users.routes.check_rate_limit", limiter)
    user_id, auth = _user(client)
    assert _put(client, auth, _image("PNG", (10, 10))).status_code == 200
    refused = _put(client, auth, _image("PNG", (10, 10)))
    assert refused.status_code == 429 and refused.headers["Retry-After"] == "1800"
    assert refused.json()["error"]["code"] == "rate_limited"
    assert calls[0] == ("avatar_upload", user_id, 10, 3600)


def test_a_malformed_multipart_body_is_422(client: TestClient):
    _, auth = _user(client)
    for content_type, body in (
        ("multipart/form-data; boundary=zzz", b"garbage"),
        ("multipart/form-data", b"--x\r\nno boundary given"),
        ("multipart/form-data; boundary=zzz", b"--zzz\r\nContent-Disposition: form-data; name=\"file\"\r\n\r\nunterminated"),
    ):
        response = client.put("/users/me/avatar", headers={**auth, "content-type": content_type}, content=body)
        assert response.status_code == 422, (content_type, body, response.text)


# --- races (review round 1) ---


class _SlowStore:
    """Wraps the fake store: put stores, then waits (a slow storage answer), so concurrent uploads
    overlap with each other's objects already stored."""

    def __init__(self, inner, delay: float) -> None:
        self.inner, self.delay = inner, delay

    def put(self, key, data, content_type):
        self.inner.put(key, data, content_type)
        time.sleep(self.delay)

    def delete_prefix(self, prefix, keep=()):
        return self.inner.delete_prefix(prefix, keep)


def test_concurrent_uploads_never_leave_a_missing_picture(avatar_store, monkeypatch, test_settings):
    from app.main import app

    monkeypatch.setattr(avatar_storage, "_override", _SlowStore(avatar_store, 0.3))
    # Without `with`: a TestClient context runs the lifespan, whose shutdown disposes the pools.
    user_id, auth = _user(TestClient(app))
    results: list[int] = []

    def upload(size: int) -> None:
        results.append(_put(TestClient(app), auth, _image("PNG", (size, size))).status_code)

    threads = [threading.Thread(target=upload, args=(40 + i,)) for i in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert results == [200] * 4

    url = TestClient(app).get("/users/me", headers=auth).json()["avatar_url"]
    # The current picture exists, and it's the only one left.
    assert [f"{BASE}/{k}" for k in _stored(avatar_store, user_id)] == [url]


def test_an_upload_racing_the_account_deletion_stores_nothing(client: TestClient, avatar_store, db_session, monkeypatch):
    """The account is deleted while the picture is being decoded: the upload finds the row gone
    under its lock and stores nothing (else it would be a public orphan after the sweep)."""
    user_id, auth = _user(client)
    real = avatars.process_avatar

    def decode_then_account_deleted(data):
        result = real(data)
        db_session.query(User).filter(User.id == uuid.UUID(user_id)).delete()
        db_session.commit()
        return result

    monkeypatch.setattr(avatars, "process_avatar", decode_then_account_deleted)
    response = _put(client, auth, _image("PNG", (50, 50)))
    assert response.status_code == 401
    assert response.json()["error"]["code"] == "unauthorized"
    assert avatar_store.objects == {}


def test_pictures_are_decoded_only_on_the_dedicated_pool(monkeypatch, test_settings):
    """The memory fix (ADR 0009): image buffers are allocated only by AVATAR_MAX_CONCURRENT
    dedicated threads (so at most that many malloc arenas hold them), never by the request's
    thread, and malloc is trimmed after each picture. cgroup numbers can't be asserted here."""
    avatars.shutdown_executor()
    monkeypatch.setattr(test_settings, "AVATAR_MAX_CONCURRENT", 3)
    seen: list[str] = []
    trims: list[int] = []
    real = avatars._reencode  # pylint: disable=protected-access

    def spy(data, fmt):
        seen.append(threading.current_thread().name)
        return real(data, fmt)

    monkeypatch.setattr(avatars, "_reencode", spy)
    monkeypatch.setattr(avatars, "_malloc_trim", lambda pad: trims.append(pad) or 1)
    try:
        callers = [threading.Thread(target=avatars.process_avatar, args=(_image("PNG", (300, 300)),)) for _ in range(8)]
        for caller in callers:
            caller.start()
        for caller in callers:
            caller.join(30)
        executor, slots = avatars._pool()  # pylint: disable=protected-access
        assert executor._max_workers == 3  # pylint: disable=protected-access
        assert len(seen) == 8 and len(trims) == 8
        assert all(name.startswith(avatars.EXECUTOR_THREAD_PREFIX) for name in seen)
        assert len(set(seen)) <= 3
        assert slots._value == 3  # every slot given back  # pylint: disable=protected-access
    finally:
        avatars.shutdown_executor()
    assert avatars._executor is None  # pylint: disable=protected-access


def test_malloc_trim_is_found_on_glibc():
    if sys.platform == "linux" and Path("/lib/x86_64-linux-gnu/libc.so.6").exists():
        assert avatars._malloc_trim is not None  # pylint: disable=protected-access


def test_png_and_webp_have_a_lower_pixel_cap_than_jpeg(client: TestClient, avatar_store):
    """PNG/WebP are decoded at full size, so they stop at AVATAR_MAX_PIXELS_FULL_DECODE (3072x3072);
    a JPEG of the same size is decoded at 1/8 scale and is fine up to AVATAR_MAX_PIXELS."""
    _, auth = _user(client)
    big = (3200, 3200)  # over 3072x3072, under 4096x4096
    for fmt in ("PNG", "WEBP"):
        response = _put(client, auth, _image(fmt, big), f"big.{fmt.lower()}", f"image/{fmt.lower()}")
        assert response.status_code == 422, fmt
        assert response.json()["error"]["code"] == "invalid_image"
    assert _put(client, auth, _image("PNG", (3072, 3072))).status_code == 200
    assert _put(client, auth, _image("JPEG", big), "big.jpg", "image/jpeg").status_code == 200
