"""
Quick SMTP email test — run from project root:
  python test_email.py
"""
import smtplib, ssl, getpass
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText

SMTP_HOST = "smtp.office365.com"
SMTP_PORT = 587
FROM_EMAIL = "jianbo.zhao@aumovio.com"
TO_EMAIL   = "jianbo.zhao@aumovio.com"   # send to yourself

password = getpass.getpass(f"Enter Outlook password for {FROM_EMAIL}: ")

msg = MIMEMultipart("alternative")
msg["Subject"] = "Test email — UX Agents Store"
msg["From"]    = FROM_EMAIL
msg["To"]      = TO_EMAIL
msg.attach(MIMEText(
    "<h2>It works!</h2><p>The UX Agents Store can send emails via Office 365.</p>",
    "html", "utf-8"
))

print(f"Connecting to {SMTP_HOST}:{SMTP_PORT} ...")
context = ssl.create_default_context()
with smtplib.SMTP(SMTP_HOST, SMTP_PORT, timeout=15) as server:
    server.ehlo()
    server.starttls(context=context)
    server.ehlo()
    server.login(FROM_EMAIL, password)
    server.sendmail(FROM_EMAIL, TO_EMAIL, msg.as_string())

print(f"✓ Email sent successfully to {TO_EMAIL}")
print(f"\nTo make this permanent, add to .env:")
print(f"  SMTP_EMAIL={FROM_EMAIL}")
print(f"  SMTP_PASSWORD=<your-password>")
