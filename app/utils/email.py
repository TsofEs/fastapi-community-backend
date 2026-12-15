import smtplib
import asyncio
from email.mime.text import MIMEText
from email.header import Header
from app.core.config import settings

def _send_email_sync(to_email: str, code: str):

    smtp_host = settings.smtp_host
    smtp_port = settings.smtp_port
    sender = settings.smtp_sender
    password = settings.smtp_password

    message = MIMEText(f"您的邮箱验证码是: {code}，5分钟内有效", "plain", "utf-8")
    message["Subject"] = Header("【社区论坛】验证码", "utf-8")
    message["From"] = sender
    message["To"] = to_email

    with smtplib.SMTP_SSL(smtp_host, smtp_port) as server:
        server.login(sender, password)
        server.sendmail(sender, [to_email], message.as_string())


async def send_verification_email(to_email: str, code: str):
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(None, _send_email_sync, to_email, code)

    