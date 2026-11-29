"""Optional SMTP delivery. Configure via env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD,
REPORT_EMAIL_TO, REPORT_EMAIL_FROM. Silently skipped when not configured."""
from __future__ import annotations

import os
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


REQUIRED = ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "REPORT_EMAIL_TO")


def configured() -> bool:
    return all(os.environ.get(k) for k in REQUIRED)


def send(subject: str, html: str, text: str) -> bool:
    """Skips quietly only when no SMTP settings exist at all. A partial configuration is an
    error, so a mistyped secret name fails loudly instead of silently sending nothing."""
    present = [k for k in REQUIRED if os.environ.get(k)]
    if not present:
        print("Email delivery not configured (no SMTP secrets) - skipping.")
        return False
    missing = [k for k in REQUIRED if k not in present]
    if missing:
        raise RuntimeError(f"Email delivery is partly configured; missing secret(s): {', '.join(missing)}")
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
    print(f"Report emailed to {msg['To']}")
    return True
