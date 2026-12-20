# email_sender.py
# Sends emails over SMTP (Simple Mail Transfer Protocol, the standard way programs send email).
# Like payment_client.py, it is a "repository" for an OUTSIDE service: the email service
# decides WHAT to send, and only this class knows HOW to send it.
# On the laptop SMTP goes to Mailpit (docker compose), so no real email is sent.
# A test passes a FAKE sender instead, so tests need no Mailpit.

import smtplib
from email.message import EmailMessage


# The email could not be sent (Mailpit not running, wrong password, ...).
# The consumer lets it go up, so the runner tries 3 times and then uses the dead-letter topic.
class EmailSendError(Exception):
    pass


class SmtpEmailSender:
    def __init__(self, host: str, port: int, sender: str, use_tls: bool = False,
                 username: str = "", password: str = ""):
        self.host = host
        self.port = port
        self.sender = sender            # the "From" line, e.g. "SnackTrack <orders@...>"
        self.use_tls = use_tls
        self.username = username
        self.password = password

    # Sends one email with TWO versions of the same message:
    #   text = plain text, for email apps that don't show HTML
    #   html = the nicer version most email apps show
    def send(self, to: str, subject: str, text: str, html: str):
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = to
        message["Subject"] = subject
        message.set_content(text)                    # the plain text version
        message.add_alternative(html, subtype="html") # the HTML version
        try:
            # "with" closes the connection afterwards, even if something fails
            with smtplib.SMTP(self.host, self.port, timeout=10) as smtp:
                if self.use_tls:
                    smtp.starttls()                  # encrypt the connection (real providers)
                if self.username:
                    smtp.login(self.username, self.password)
                smtp.send_message(message)
        except (OSError, smtplib.SMTPException) as error:
            # OSError = can't connect at all; SMTPException = the server said no
            raise EmailSendError(f"Could not send email to {to}: {error}")
