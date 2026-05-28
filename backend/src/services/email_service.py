"""
Email service (T089).
Sends transactional emails via SendGrid.
Gracefully degrades when SENDGRID_API_KEY is not configured.
"""
import os
from typing import Optional
from ..logging_config import logger

SENDGRID_API_KEY = os.environ.get("SENDGRID_API_KEY", "")
FROM_EMAIL = os.environ.get("FROM_EMAIL", "noreply@agentmanager.dev")
APP_BASE_URL = os.environ.get("APP_BASE_URL", "http://localhost:8000")


class EmailService:
    """Thin wrapper around SendGrid (or a stub when not configured)."""

    def __init__(self, api_key: Optional[str] = None):
        self._api_key = api_key or SENDGRID_API_KEY

    async def send_share_email(
        self,
        recipient_email: str,
        agent_name: str,
        message: str,
        sender_user_id: str,
    ) -> None:
        """
        Send an agent share notification email.

        Raises:
            RuntimeError: if SendGrid is not configured or the API call fails.
        """
        if not self._api_key:
            logger.info(
                "SendGrid not configured — skipping share email",
                recipient=recipient_email,
                agent=agent_name,
            )
            return  # graceful no-op

        subject = f"Someone shared a VS Code agent with you: {agent_name}"
        body = self._share_email_body(agent_name, message)
        await self._send(recipient_email, subject, body)

    async def send_publish_notification(
        self,
        recipient_email: str,
        agent_name: str,
        version: str,
    ) -> None:
        """Notify an agent author that their agent is now live."""
        if not self._api_key:
            return

        subject = f"Your agent '{agent_name}' v{version} is now live!"
        body = (
            f"<h2>Agent Published</h2>"
            f"<p>Your agent <strong>{agent_name}</strong> version {version} "
            f"is now available in the Agent Manager marketplace.</p>"
            f'<p><a href="{APP_BASE_URL}">Browse agents</a></p>'
        )
        await self._send(recipient_email, subject, body)

    async def send_password_reset_email(
        self,
        recipient_email: str,
        reset_token: str,
        username: str,
    ) -> None:
        """
        Send a password reset link to the user.
        Logs a warning and no-ops gracefully when SendGrid is not configured.
        """
        reset_url = f"{APP_BASE_URL}/pages/reset-password.html?token={reset_token}"

        if not self._api_key:
            logger.warning(
                "SendGrid not configured — password reset link (log only)",
                recipient=recipient_email,
                reset_url=reset_url,
            )
            return

        subject = "Reset your UX Agents Store password"
        body = (
            f"<h2>Password Reset Request</h2>"
            f"<p>Hi <strong>{username}</strong>,</p>"
            f"<p>We received a request to reset your password. "
            f"Click the link below to set a new password. "
            f"This link expires in <strong>1 hour</strong>.</p>"
            f'<p><a href="{reset_url}" style="background:#4f46e5;color:#fff;padding:10px 20px;'
            f'border-radius:6px;text-decoration:none;display:inline-block;">Reset Password</a></p>'
            f"<p>If you did not request this, you can safely ignore this email.</p>"
            f"<hr><p style='font-size:0.85em;color:#888'>This link will expire in 1 hour.</p>"
        )
        await self._send(recipient_email, subject, body)

    async def _send(self, to: str, subject: str, html_body: str) -> None:
        """Send via SendGrid HTTP API (async-compatible)."""
        import httpx  # imported lazily so the module doesn't fail without httpx at import time

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "personalizations": [{"to": [{"email": to}]}],
            "from": {"email": FROM_EMAIL},
            "subject": subject,
            "content": [{"type": "text/html", "value": html_body}],
        }

        async with httpx.AsyncClient() as client:
            response = await client.post(
                "https://api.sendgrid.com/v3/mail/send",
                json=payload,
                headers=headers,
                timeout=10.0,
            )

        if response.status_code not in (200, 202):
            raise RuntimeError(
                f"SendGrid returned {response.status_code}: {response.text[:200]}"
            )

        logger.info("Email sent via SendGrid", to=to, subject=subject)

    # ------------------------------------------------------------------
    # Template helpers
    # ------------------------------------------------------------------

    def _share_email_body(self, agent_name: str, message: str) -> str:
        msg_section = f"<blockquote>{message}</blockquote>" if message else ""
        return (
            f"<h2>🤖 {agent_name}</h2>"
            f"<p>A friend thought you'd enjoy this VS Code agent.</p>"
            f"{msg_section}"
            f'<p><a href="{APP_BASE_URL}">Browse it on Agent Manager →</a></p>'
        )
