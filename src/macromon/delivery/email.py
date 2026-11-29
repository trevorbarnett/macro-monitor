"""Optional SMTP delivery. Configure via env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD,
REPORT_EMAIL_TO, REPORT_EMAIL_FROM. Silently skipped when not configured."""
from __future__ import annotations

import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def configured() -> bool:
    return all(os.environ.get(k) for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "REPORT_EMAIL_TO"))


def send(subject: str, html: str, text: str) -> bool:
    if not configured():
        return False
    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = os.environ.get("REPORT_EMAIL_FROM", os.environ["SMTP_USER"])
    msg["To"] = os.environ["REPORT_EMAIL_TO"]
    msg.attach(MIMEText(text, "plain"))
    msg.attach(MIMEText(html, "html"))
    with smtplib.SMTP(os.environ["SMTP_HOST"], int(os.environ.get("SMTP_PORT", 587))) as s:
        s.starttls()
        s.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        s.send_message(msg)
    return True
