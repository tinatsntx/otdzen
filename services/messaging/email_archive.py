from __future__ import annotations

import imaplib
import logging

from services.messaging.models import ArchiveResult


logger = logging.getLogger("otdzen.messaging.archive")


def append_to_imap_mailbox(
    *,
    host: str,
    port: int,
    use_tls: bool,
    username: str,
    password: str,
    mailbox: str,
    raw_message: bytes,
) -> ArchiveResult:
    if not host or not username or not password or not mailbox:
        return ArchiveResult(
            mode="imap_append",
            attempted=False,
            success=False,
            detail="imap_not_configured",
        )

    client: imaplib.IMAP4 | imaplib.IMAP4_SSL
    client = imaplib.IMAP4_SSL(host, port) if use_tls else imaplib.IMAP4(host, port)
    try:
        client.login(username, password)
        status, _ = client.append(mailbox, None, None, raw_message)
        if status == "OK":
            return ArchiveResult(
                mode="imap_append",
                attempted=True,
                success=True,
                detail=mailbox,
            )
        logger.warning("IMAP append failed for mailbox %s", mailbox)
        return ArchiveResult(
            mode="imap_append",
            attempted=True,
            success=False,
            detail=f"append_failed:{mailbox}",
        )
    except Exception:
        logger.warning("IMAP append failed for mailbox %s", mailbox, exc_info=True)
        return ArchiveResult(
            mode="imap_append",
            attempted=True,
            success=False,
            detail=f"append_failed:{mailbox}",
        )
    finally:
        _close_imap_client(client)


def _close_imap_client(client: imaplib.IMAP4 | imaplib.IMAP4_SSL) -> None:
    try:
        client.close()
    except Exception:
        pass
    try:
        client.logout()
    except Exception:
        pass
