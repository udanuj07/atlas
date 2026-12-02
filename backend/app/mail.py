import smtplib
from email.message import EmailMessage

from flask import current_app


def send_reset_email(to: str, link: str) -> None:
    """Send the reset link by SMTP, or log it when SMTP is not configured (dev)."""
    cfg = current_app.config
    if not cfg["SMTP_HOST"]:
        current_app.logger.warning("SMTP not configured. Password reset link for %s: %s", to, link)
        return
    msg = EmailMessage()
    msg["Subject"] = "Reset your Atlas password"
    msg["From"] = cfg["MAIL_FROM"]
    msg["To"] = to
    msg.set_content(
        f"Someone asked to reset the password for your Atlas account.\n\n{link}\n\n"
        f"This link works once and expires in {cfg['RESET_TOKEN_MINUTES']} minutes. "
        "If you did not request it, ignore this email."
    )
    try:
        with smtplib.SMTP(cfg["SMTP_HOST"], cfg["SMTP_PORT"], timeout=10) as smtp:
            smtp.starttls()
            if cfg["SMTP_USER"]:
                smtp.login(cfg["SMTP_USER"], cfg["SMTP_PASSWORD"])
            smtp.send_message(msg)
    except (smtplib.SMTPException, OSError) as exc:
        # Never reveal delivery problems to the caller (would leak which emails exist).
        current_app.logger.error("Failed to send reset email: %s", exc)
