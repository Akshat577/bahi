"""Emails about the account, sent in the background so the reply doesn't wait on the mail provider."""

from app.shared import mail
from app.worker import broker


def _check(sent: bool) -> None:
    # Raising lets the queue retry (with Redis). Unconfigured email isn't a failure: the link is in the log.
    if not sent and mail.configured():
        raise RuntimeError("The email provider didn't accept the message")


@broker.task(task_name="auth.send_verify_email", retry_on_error=True, max_retries=3)
def send_verify_email(email: str, name: str, token: str) -> None:
    _check(mail.send_verify(email, name, token))


@broker.task(task_name="auth.send_reset_email", retry_on_error=True, max_retries=3)
def send_reset_email(email: str, name: str, token: str) -> None:
    _check(mail.send_reset(email, name, token))
