"""Profile pictures (Phase 2, ADR 0009): checked, re-encoded, stored, deleted."""

from __future__ import annotations

import io
import re
import uuid

import boto3
import httpx
import pytest
from botocore.stub import Stubber
from fastapi.testclient import TestClient
from PIL import ExifTags, Image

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

    def failing_delete(prefix, keep=None):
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
    assert storage.delete_prefix("avatars/u/", keep="avatars/u/new.webp") == 1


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
