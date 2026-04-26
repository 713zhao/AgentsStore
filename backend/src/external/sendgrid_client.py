"""
SendGrid email service client wrapper
"""
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail, Email, To
from ..config import settings
from ..logging_config import logger
from typing import Optional, List

sendgrid_client = None


async def init_sendgrid():
    """Initialize SendGrid client"""
    global sendgrid_client
    try:
        sendgrid_client = SendGridAPIClient(settings.sendgrid_api_key)
        logger.info("SendGrid client initialized")
    except Exception as e:
        logger.error("Failed to initialize SendGrid client", error=str(e))
        raise


async def get_sendgrid():
    """Get SendGrid client for dependency injection"""
    return sendgrid_client


async def send_email(
    to_email: str,
    subject: str,
    html_content: str,
    from_email: str = "noreply@agentmanager.dev",
    reply_to: Optional[str] = None,
) -> dict:
    """
    Send email via SendGrid
    
    Args:
        to_email: Recipient email address
        subject: Email subject
        html_content: HTML body
        from_email: Sender email (default: noreply)
        reply_to: Reply-to email (optional)
    
    Returns:
        Response dict with status_code and message_id
    """
    try:
        message = Mail(
            from_email=from_email,
            to_emails=to_email,
            subject=subject,
            html_content=html_content,
        )
        
        if reply_to:
            message.reply_to = Email(reply_to)
        
        response = sendgrid_client.send(message)
        
        logger.info(
            "Email sent successfully",
            to=to_email,
            status_code=response.status_code,
            message_id=response.headers.get("X-Message-Id"),
        )
        
        return {
            "status_code": response.status_code,
            "message_id": response.headers.get("X-Message-Id"),
        }
    
    except Exception as e:
        logger.error("Failed to send email", to=to_email, error=str(e))
        raise


async def send_welcome_email(user_email: str, username: str) -> dict:
    """Send welcome email to new user"""
    html_content = f"""
    <html>
        <body>
            <h1>Welcome to Agent Manager!</h1>
            <p>Hi {username},</p>
            <p>Thank you for signing up! You can now discover, install, and manage VS Code agents.</p>
            <p><a href="https://agentmanager.dev/dashboard">Get Started</a></p>
            <p>Questions? <a href="https://agentmanager.dev/support">Contact Support</a></p>
        </body>
    </html>
    """
    return await send_email(user_email, "Welcome to Agent Manager", html_content)


async def send_password_reset_email(user_email: str, reset_token: str) -> dict:
    """Send password reset email"""
    reset_link = f"https://agentmanager.dev/reset-password?token={reset_token}"
    html_content = f"""
    <html>
        <body>
            <h1>Reset Your Password</h1>
            <p>Click the link below to reset your password:</p>
            <p><a href="{reset_link}">Reset Password</a></p>
            <p>This link expires in 24 hours.</p>
            <p>If you didn't request this, ignore this email.</p>
        </body>
    </html>
    """
    return await send_email(user_email, "Reset Your Password", html_content)


async def send_agent_published_notification(developer_email: str, agent_name: str) -> dict:
    """Send notification when agent is published"""
    html_content = f"""
    <html>
        <body>
            <h1>Agent Published!</h1>
            <p>Your agent "{agent_name}" has been published and is now available in Agent Manager.</p>
            <p><a href="https://agentmanager.dev/agents/{agent_name}">View Agent</a></p>
            <p>Thank you for contributing!</p>
        </body>
    </html>
    """
    return await send_email(developer_email, f"Your Agent '{agent_name}' Published", html_content)
