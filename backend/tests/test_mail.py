import asyncio
import ssl
from unittest.mock import MagicMock

from margono.mail import SmtpMailer


def test_mail_adapter_delivers_only_to_intended_recipient(monkeypatch):
    connection = MagicMock()
    transport = connection.return_value.__enter__.return_value
    monkeypatch.setattr("margono.mail.smtplib.SMTP_SSL", connection)
    mailer = SmtpMailer("smtp.example.invalid", 465, "margono@example.invalid", "test-user", "test-password")
    link = "https://margono.example.invalid/#konfirmasi/grant/synthetic-token"
    asyncio.run(mailer.send_link("subject@example.invalid", "grant", link))
    assert connection.call_args.args == ("smtp.example.invalid", 465)
    context = connection.call_args.kwargs["context"]
    assert context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED
    transport.login.assert_called_once_with("test-user", "test-password")
    message = transport.send_message.call_args.args[0]
    assert message["To"] == "subject@example.invalid"
    assert message["From"] == "margono@example.invalid"
    assert link in message.get_content()
