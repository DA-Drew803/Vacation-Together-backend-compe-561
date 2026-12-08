import pytest

from app.services import email as email_service


def test_build_invitation_url(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FRONTEND_ORIGINS", "http://localhost:3000")

    url = email_service.build_invitation_url("test-token")

    assert url == "http://localhost:3000/invitations/test-token"


def test_build_invitation_url_uses_first_frontend_origin(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(
        "FRONTEND_ORIGINS",
        "http://localhost:3000,https://example.com",
    )

    url = email_service.build_invitation_url("test-token")

    assert url == "http://localhost:3000/invitations/test-token"


def test_send_invitation_email_requires_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("RESEND_API_KEY", raising=False)

    with pytest.raises(
        email_service.EmailConfigurationError,
        match="RESEND_API_KEY is not configured",
    ):
        email_service.send_invitation_email(
            "member@example.com",
            "http://localhost:3000/invitations/test-token",
        )


def test_send_invitation_email_calls_resend(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESEND_API_KEY", "test-key")

    sent_payloads: list[dict] = []

    def fake_send(payload: dict):
        sent_payloads.append(payload)
        return {"id": "test-email-id"}

    monkeypatch.setattr(email_service.resend.Emails, "send", fake_send)

    email_service.send_invitation_email(
        "member@example.com",
        "http://localhost:3000/invitations/test-token",
    )

    assert len(sent_payloads) == 1

    payload = sent_payloads[0]

    assert payload["to"] == ["member@example.com"]
    assert payload["subject"] == "You're invited to Vacation Together"
    assert "http://localhost:3000/invitations/test-token" in payload["html"]


def test_send_invitation_email_wraps_delivery_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RESEND_API_KEY", "test-key")

    def fake_send(payload: dict):
        raise RuntimeError("Resend unavailable")

    monkeypatch.setattr(email_service.resend.Emails, "send", fake_send)

    with pytest.raises(
        email_service.EmailDeliveryError,
        match="Unable to send invitation email",
    ):
        email_service.send_invitation_email(
            "member@example.com",
            "http://localhost:3000/invitations/test-token",
        )
