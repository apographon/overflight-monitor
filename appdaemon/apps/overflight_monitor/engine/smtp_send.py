"""Direct SMTP send for external authority mail (bypasses HA notify schema).

Modern Home Assistant SMTP notify entities type ``target`` as an entity dict,
not a list of email addresses. Passing ``target=[addr, ...]`` fails websocket
validation while AppDaemon may still log success. Direct smtplib avoids that.

Loaded via importlib (same as ``imap_sent``); keep this module self-contained.
"""

from __future__ import annotations

import email.message
import email.utils
import smtplib
import ssl
import time
from datetime import datetime, timezone
from typing import Any, Callable


def _build_rfc822_message(
    *,
    from_header: str,
    to_addrs: list[str],
    subject: str,
    body: str,
    reply_to: str | None = None,
    date_ts: float | None = None,
) -> bytes:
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


def envelope_from_address(from_header: str) -> str:
    """Extract the SMTP envelope sender from a From header."""
    _name, addr = email.utils.parseaddr(str(from_header or "").strip())
    addr = (addr or "").strip()
    if addr:
        return addr
    raw = str(from_header or "").strip()
    if "@" in raw:
        return raw
    raise ValueError("smtp_missing_envelope_from")


def send_email_smtp(
    *,
    smtp_cfg: dict[str, Any],
    from_header: str,
    to_addrs: list[str],
    subject: str,
    body: str,
    reply_to: str | None = None,
    smtp_factory: Callable[..., Any] | None = None,
) -> str:
    """Send one plain-text message via SMTP. Returns a short path detail string.

    Raises on configuration or transport failure (caller decides retry policy).
    """
    if not isinstance(smtp_cfg, dict) or not smtp_cfg.get("enabled"):
        raise ValueError("smtp_disabled")

    recipients = [str(a).strip() for a in to_addrs if str(a).strip()]
    if not recipients:
        raise ValueError("smtp_no_recipients")

    host = str(smtp_cfg.get("host") or "").strip()
    username = str(smtp_cfg.get("username") or smtp_cfg.get("user") or "").strip()
    password = str(smtp_cfg.get("password") or "")
    if not host or not username or not password:
        raise ValueError("smtp_incomplete_credentials")

    try:
        port = int(smtp_cfg.get("port") or 587)
    except (TypeError, ValueError) as exc:
        raise ValueError("smtp_invalid_port") from exc

    encryption = str(smtp_cfg.get("encryption") or "starttls").strip().lower()
    if encryption not in {"starttls", "tls", "none"}:
        raise ValueError(f"smtp_invalid_encryption:{encryption}")

    try:
        timeout_seconds = float(smtp_cfg.get("timeout_seconds") or 30)
    except (TypeError, ValueError):
        timeout_seconds = 30.0

    envelope_from = envelope_from_address(from_header)
    raw = _build_rfc822_message(
        from_header=from_header,
        to_addrs=recipients,
        subject=subject,
        body=body,
        reply_to=reply_to,
    )

    factory = smtp_factory
    client: Any
    if encryption == "tls":
        context = ssl.create_default_context()
        if factory is None:
            client = smtplib.SMTP_SSL(
                host, port, context=context, timeout=timeout_seconds
            )
        else:
            client = factory(host, port, timeout=timeout_seconds)
    else:
        if factory is None:
            client = smtplib.SMTP(host, port, timeout=timeout_seconds)
        else:
            client = factory(host, port, timeout=timeout_seconds)

    try:
        if encryption == "starttls":
            context = ssl.create_default_context()
            client.ehlo()
            client.starttls(context=context)
            client.ehlo()
        client.login(username, password)
        client.sendmail(envelope_from, recipients, raw)
    finally:
        try:
            client.quit()
        except Exception:  # noqa: BLE001
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    return f"smtp_direct:to={len(recipients)}"
