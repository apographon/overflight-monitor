"""IMAP APPEND helper for archiving externally submitted mail into Sent."""

from __future__ import annotations

import email.message
import email.utils
import imaplib
import ssl
import time
from datetime import datetime, timezone
from typing import Any, Callable


def build_rfc822_message(
    *,
    from_header: str,
    to_addrs: list[str],
    subject: str,
    body: str,
    reply_to: str | None = None,
    date_ts: float | None = None,
) -> bytes:
    """Build a minimal RFC822 message matching the externally submitted content."""
    msg = email.message.EmailMessage()
    msg["From"] = str(from_header or "").strip() or "overflight-monitor@example.com"
    msg["To"] = ", ".join(a for a in to_addrs if str(a).strip())
    reply = str(reply_to or "").strip()
    if reply:
        msg["Reply-To"] = reply
    msg["Subject"] = str(subject or "").strip()
    when = datetime.fromtimestamp(date_ts or time.time(), tz=timezone.utc)
    msg["Date"] = email.utils.format_datetime(when)
    msg.set_content(str(body or ""))
    return msg.as_bytes()


def append_message_to_imap_folder(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    folder: str,
    raw_message: bytes,
    timeout_seconds: float = 30.0,
    imap_factory: Callable[..., Any] | None = None,
) -> str:
    """APPEND ``raw_message`` into ``folder``. Returns the mailbox name used.

    Failures raise; callers that must not roll back SMTP handoff should catch.
    """
    host = str(host or "").strip()
    username = str(username or "").strip()
    password = str(password or "")
    folder = str(folder or "").strip() or "Sent"
    if not host or not username or not password:
        raise ValueError("imap_sent_incomplete_credentials")
    if not raw_message:
        raise ValueError("imap_sent_empty_message")

    port_i = int(port)
    factory = imap_factory or imaplib.IMAP4_SSL
    context = ssl.create_default_context()
    client = factory(host, port_i, ssl_context=context, timeout=float(timeout_seconds))
    try:
        typ, _ = client.login(username, password)
        if typ != "OK":
            raise RuntimeError(f"imap_login_failed:{typ}")
        # Quoted mailbox name is safest for APPEND across servers.
        mailbox = f'"{folder}"' if not (folder.startswith('"') and folder.endswith('"')) else folder
        typ, _ = client.append(
            mailbox,
            "(\\Seen)",
            imaplib.Time2Internaldate(time.time()),
            raw_message,
        )
        if typ != "OK":
            raise RuntimeError(f"imap_append_failed:{typ}")
        return folder
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001
            pass


def append_external_mail_to_sent(
    *,
    imap_cfg: dict[str, Any],
    from_header: str,
    to_addrs: list[str],
    subject: str,
    body: str,
    reply_to: str | None = None,
    imap_factory: Callable[..., Any] | None = None,
) -> str:
    """High-level helper used by the AppDaemon wrapper after extern notify."""
    if not isinstance(imap_cfg, dict) or not imap_cfg.get("enabled"):
        raise ValueError("imap_sent_disabled")
    raw = build_rfc822_message(
        from_header=from_header,
        to_addrs=list(to_addrs),
        subject=subject,
        body=body,
        reply_to=reply_to,
    )
    return append_message_to_imap_folder(
        host=str(imap_cfg.get("host") or ""),
        port=int(imap_cfg.get("port") or 993),
        username=str(imap_cfg.get("username") or imap_cfg.get("user") or ""),
        password=str(imap_cfg.get("password") or ""),
        folder=str(imap_cfg.get("folder") or "Sent"),
        raw_message=raw,
        timeout_seconds=float(imap_cfg.get("timeout_seconds") or 30),
        imap_factory=imap_factory,
    )
