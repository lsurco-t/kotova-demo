"""Message drafts with links that open the supervisor's own SMS or email app.

The server never sends anything: the link fills in the message, and the
supervisor sends it from their own phone or mailbox. Pure functions.
"""

from dataclasses import dataclass
from urllib.parse import quote

SMS = "sms"
EMAIL = "email"


@dataclass
class MessageDraft:
    channel: str      # SMS or EMAIL
    label: str        # e.g. "Tekstiviesti: Aino Korhonen"
    text: str
    link: str         # sms: or mailto: link with the text filled in
    link_label: str


def sms_link(body: str) -> str:
    """No recipient number: the demo has only fake people, so the supervisor picks the
    contact in their SMS app. "?&body=" is the form both Android and iOS understand."""
    return f"sms:?&body={quote(body)}"


def mailto_link(address: str, subject: str, body: str) -> str:
    return f"mailto:{address}?subject={quote(subject)}&body={quote(body)}"


def sms_draft(cleaner_name: str, text: str) -> MessageDraft:
    return MessageDraft(SMS, f"Tekstiviesti: {cleaner_name}", text, sms_link(text), "Avaa tekstiviesti")


def email_draft(address: str, subject: str, text: str) -> MessageDraft:
    label = f"Sähköposti asiakkaalle: {address}" if address else "Sähköposti asiakkaalle"
    return MessageDraft(EMAIL, label, text, mailto_link(address, subject, text), "Avaa sähköposti")
