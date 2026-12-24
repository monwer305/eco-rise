"""No raw email address in auth-service logs (known issue #14)."""

from __future__ import annotations

import logging
import smtplib
import uuid

import pytest
from fastapi.testclient import TestClient

from app.utils.security import email_log_ref

PASSWORD = "Passphrase!1"


def _all_log_text(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(f"{r.getMessage()} {r.__dict__}" for r in caplog.records)


def test_login_register_and_reset_flows_log_no_email(client: TestClient, caplog, sent_emails):
    email = f"zqprivate{uuid.uuid4().hex}@example.com"
    unknown = f"zqghost{uuid.uuid4().hex}@example.com"
    caplog.set_level(logging.DEBUG)

    user_id = client.post("/auth/register", json={"email": email, "password": PASSWORD}).json()["id"]
    assert client.post("/auth/login", json={"email": email, "password": PASSWORD}).status_code == 200
    assert client.post("/auth/login", json={"email": email, "password": "Wrong!pass1"}).status_code == 401
    assert client.post("/auth/login", json={"email": unknown, "password": PASSWORD}).status_code == 401
    client.post("/auth/forgot-password", json={"email": email})
    client.post("/auth/forgot-password", json={"email": unknown})

    text = _all_log_text(caplog)
    assert email not in text and unknown not in text
    assert "zqprivate" not in text and "zqghost" not in text
    failures = [r for r in caplog.records if r.getMessage() == "Login failed"]
    assert [getattr(r, "user_id", None) for r in failures] == [user_id, None]
    assert [getattr(r, "email_ref", None) for r in failures] == [None, email_log_ref(unknown)]


def test_email_log_ref_is_a_short_keyed_hash(monkeypatch):
    from app.config_utils import ConfigMapper

    ref = email_log_ref("Someone@Example.com ")
    assert ref == email_log_ref("someone@example.com") and len(ref) == 12
    assert ref != email_log_ref("other@example.com")
    assert email_log_ref(None) is None and email_log_ref("") is None

    settings = ConfigMapper.get()
    monkeypatch.setattr(settings, "INTERNAL_SECRET", "another-secret")
    assert email_log_ref("someone@example.com") != ref  # keyed: unguessable without the secret
    monkeypatch.setattr(settings, "INTERNAL_SECRET", "")
    assert email_log_ref("someone@example.com") is None  # no key, no hash


class _FakeSMTP:
    """Records how smtplib.SMTP is built; can refuse the recipient like a real server."""

    created: list[tuple] = []
    refuse = False

    def __init__(self, host, port, timeout=None):
        _FakeSMTP.created.append((host, port, timeout))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None): ...

    def login(self, user, password): ...

    def sendmail(self, sender, to, message):
        if _FakeSMTP.refuse:
            raise smtplib.SMTPRecipientsRefused({to: (550, b"no such user " + to.encode())})


def test_smtp_has_a_timeout_and_its_failures_log_no_address(monkeypatch, caplog, test_settings):
    from app.utils import notify

    monkeypatch.setattr(notify.smtplib, "SMTP", _FakeSMTP)
    _FakeSMTP.created.clear()
    notify.send_email("someone.private@example.com", "Hi", "<p>x</p>")
    assert _FakeSMTP.created == [(test_settings.SMTP_HOST, test_settings.SMTP_PORT, test_settings.SMTP_TIMEOUT_SECONDS)]

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(_FakeSMTP, "refuse", True)
    notify.send_email("someone.private@example.com", "Hi", "<p>x</p>")  # never raises
    failed = [r for r in caplog.records if r.getMessage() == "Failed to send email"]
    assert failed and failed[0].error == "SMTPRecipientsRefused" and failed[0].exc_info is None
    assert "someone.private" not in _all_log_text(caplog)
