import os

import resend


class EmailConfigurationError(RuntimeError):
    pass


class EmailDeliveryError(RuntimeError):
    pass


def build_invitation_url(token: str) -> str:
    frontend_origin = (
        os.getenv("FRONTEND_ORIGINS", "http://localhost:3000").split(",")[0].strip().rstrip("/")
    )

    return f"{frontend_origin}/invitations/{token}"


def send_invitation_email(
    invitee_email: str,
    invite_url: str,
) -> None:
    api_key = os.getenv("RESEND_API_KEY", "").strip()

    if not api_key:
        raise EmailConfigurationError("RESEND_API_KEY is not configured")

    sender = os.getenv("RESEND_FROM_EMAIL", "").strip() or (
        "Vacation Together <onboarding@resend.dev>"
    )

    resend.api_key = api_key

    try:
        resend.Emails.send(
            {
                "from": sender,
                "to": [invitee_email],
                "subject": "You're invited to Vacation Together",
                "html": (
                    "<h2>You've been invited to Vacation Together</h2>"
                    "<p>You've been invited to join a group trip.</p>"
                    f'<p><a href="{invite_url}">Join Trip</a></p>'
                    "<p>This invitation expires in 7 days.</p>"
                ),
            }
        )
    except Exception as error:
        raise EmailDeliveryError("Unable to send invitation email") from error
