"""
Email service (T089).
Sends transactional emails via:
  1. Microsoft Graph API — when AZURE_TENANT_ID + AZURE_CLIENT_ID + AZURE_CLIENT_SECRET are set
  2. Office 365 SMTP (smtp.office365.com:587) — when SMTP_EMAIL + SMTP_PASSWORD are set
  3. SendGrid — fallback when SENDGRID_API_KEY is set
  4. Log-only fallback — prints the reset URL to the server console
"""
import os
import asyncio
import smtplib
import ssl
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from typing import Optional
from ..logging_config import logger

SENDGRID_API_KEY    = os.environ.get("SENDGRID_API_KEY", "")
FROM_EMAIL          = os.environ.get("SMTP_EMAIL", os.environ.get("FROM_EMAIL", ""))
SMTP_PASSWORD       = os.environ.get("SMTP_PASSWORD", "")
SMTP_HOST           = os.environ.get("SMTP_HOST", "smtp.office365.com")
SMTP_PORT           = int(os.environ.get("SMTP_PORT", "587"))
APP_BASE_URL        = os.environ.get("APP_BASE_URL", "http://localhost:3000")
AZURE_TENANT_ID     = os.environ.get("AZURE_TENANT_ID", "")
AZURE_CLIENT_ID     = os.environ.get("AZURE_CLIENT_ID", "")
AZURE_CLIENT_SECRET = os.environ.get("AZURE_CLIENT_SECRET", "")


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
        Tries Outlook COM first, then SendGrid, then logs the URL as fallback.
        """
        reset_url = f"{APP_BASE_URL}/pages/reset-password.html?token={reset_token}"

        subject = "Reset your UX AI Store password"
        body = (
            f"<h2>Password Reset Request</h2>"
            f"<p>Hi <strong>{username}</strong>,</p>"
            f"<p>We received a request to reset your password. "
            f"Click the link below to set a new password. "
            f"This link expires in <strong>1 hour</strong>.</p>"
            f'<p><a href="{reset_url}" style="background:#4f46e5;color:#fff;padding:10px 20px;'
            f'border-radius:6px;text-decoration:none;display:inline-block;">Reset Password</a></p>'
            f"<p>If you did not request this, you can safely ignore this email.</p>"
            f"<hr><p style='font-size:0.85em;color:#888'>This link expires in 1 hour.</p>"
        )
        await self._send(recipient_email, subject, body, reset_url=reset_url)

    def _get_base_url(self) -> str:
        return APP_BASE_URL

    async def _send(self, to: str, subject: str, html_body: str, reset_url: str = "") -> None:
        """
        Send email. Priority:
          1. Outlook COM automation  — when running on Windows with Outlook installed
          2. Microsoft Graph API     — when AZURE_TENANT_ID + AZURE_CLIENT_ID + AZURE_CLIENT_SECRET set
          3. Office 365 SMTP         — when SMTP_EMAIL + SMTP_PASSWORD env vars are set
          4. SendGrid                — when SENDGRID_API_KEY env var is set
          5. Log-only fallback       — prints reset URL to server console
        """
        # ── 1. Try Outlook COM automation (local Outlook) ─────────────────
        if os.name == "nt" and os.environ.get("DISABLE_OUTLOOK_EMAIL", "").lower() not in ("1", "true", "yes"):
            try:
                await asyncio.wait_for(
                    asyncio.get_event_loop().run_in_executor(
                        None, self._send_via_outlook, to, subject, html_body
                    ),
                    timeout=30,
                )
                logger.info("Email sent via Outlook COM", to=to, subject=subject)
                return
            except Exception as exc:
                logger.warning("Outlook COM send failed", error=str(exc))

        # ── 2. Try Microsoft Graph API ────────────────────────────────────
        if AZURE_TENANT_ID and AZURE_CLIENT_ID and AZURE_CLIENT_SECRET and FROM_EMAIL:
            try:
                await asyncio.get_event_loop().run_in_executor(
                    None, self._send_via_graph_api, to, subject, html_body
                )
                logger.info("Email sent via Microsoft Graph API", to=to, subject=subject)
                return
            except Exception as exc:
                logger.warning("Graph API send failed", error=str(exc))

        # ── 2. Try Office 365 SMTP ────────────────────────────────────────
        if FROM_EMAIL and SMTP_PASSWORD:
            try:
                await asyncio.get_event_loop().run_in_executor(
                    None, self._send_via_smtp, to, subject, html_body
                )
                logger.info("Email sent via Office 365 SMTP", to=to, subject=subject)
                return
            except Exception as exc:
                logger.warning("SMTP send failed", error=str(exc))

        # ── 2. Try SendGrid ───────────────────────────────────────────────
        if self._api_key:
            try:
                await self._send_via_sendgrid(to, subject, html_body)
                logger.info("Email sent via SendGrid", to=to, subject=subject)
                return
            except Exception as exc:
                logger.warning("SendGrid send failed", error=str(exc))

        # ── 3. Log fallback ───────────────────────────────────────────────
        logger.warning(
            "Email delivery not configured — reset URL printed to console",
            recipient=to,
        )
        print(f"\n{'='*60}")
        print(f"[PASSWORD RESET] To: {to}")
        print(f"Subject: {subject}")
        print(f"Reset URL: {reset_url}")
        print(f"{'='*60}\n")

    @staticmethod
    def _send_via_outlook(to: str, subject: str, html_body: str) -> None:
        """Send via the local Outlook desktop app using COM automation (Windows only)."""
        import pythoncom
        import win32com.client as win32

        pythoncom.CoInitialize()
        try:
            outlook = win32.Dispatch("Outlook.Application")
            mail = outlook.CreateItem(0)  # 0 = olMailItem
            mail.To = to
            mail.Subject = subject
            mail.HTMLBody = html_body
            mail.Send()
        finally:
            pythoncom.CoUninitialize()

    @staticmethod
    def _send_via_graph_api(to: str, subject: str, html_body: str) -> None:
        import msal
        import requests as req

        authority = f"https://login.microsoftonline.com/{AZURE_TENANT_ID}"
        app = msal.ConfidentialClientApplication(
            AZURE_CLIENT_ID,
            authority=authority,
            client_credential=AZURE_CLIENT_SECRET,
        )
        result = app.acquire_token_for_client(
            scopes=["https://graph.microsoft.com/.default"]
        )
        if "access_token" not in result:
            raise RuntimeError(
                f"Failed to acquire token: {result.get('error_description', str(result))}"
            )

        headers = {
            "Authorization": f"Bearer {result['access_token']}",
            "Content-Type": "application/json",
        }
        payload = {
            "message": {
                "subject": subject,
                "body": {"contentType": "HTML", "content": html_body},
                "toRecipients": [{"emailAddress": {"address": to}}],
            }
        }
        response = req.post(
            f"https://graph.microsoft.com/v1.0/users/{FROM_EMAIL}/sendMail",
            json=payload,
            headers=headers,
            timeout=15,
        )
        if response.status_code != 202:
            raise RuntimeError(
                f"Graph API returned {response.status_code}: {response.text[:300]}"
            )

    @staticmethod
    def _send_via_smtp(to: str, subject: str, html_body: str) -> None:
        """Send via Office 365 SMTP using STARTTLS (runs in a thread executor)."""
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"]    = FROM_EMAIL
        msg["To"]      = to
        msg.attach(MIMEText(html_body, "html", "utf-8"))

        context = ssl.create_default_context()
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
            server.ehlo()
            server.starttls(context=context)
            server.ehlo()
            server.login(FROM_EMAIL, SMTP_PASSWORD)
            server.sendmail(FROM_EMAIL, to, msg.as_string())

    async def _send_via_sendgrid(self, to: str, subject: str, html_body: str) -> None:
        """Send via SendGrid HTTP API (async-compatible)."""
        import httpx

        headers = {
            "Authorization": f"Bearer {self._api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "personalizations": [{"to": [{"email": to}]}],
            "from": {"email": FROM_EMAIL or "noreply@agentmanager.dev"},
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
