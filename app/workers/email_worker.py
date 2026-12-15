from app.utils.email import send_verification_email

async def send_verification_email_task(ctx, to_email: str, code: str):
    await send_verification_email(to_email, code)