"""IMAP helper: find DFS receipt confirmations in INBOX and move them to trash.

DFS auto-replies have no In-Reply-To / References headers. When audit jobs are
available, the nearest prior external ``submitted`` job within a time window is
logged as a heuristic match (best effort, not proof).
"""

from __future__ import annotations

import email.header
import email.message
import email.utils
import imaplib
import json
import os
import re
import ssl
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable


DEFAULT_FROM_DOMAINS = ("dfs.de",)
DEFAULT_SUBJECT_NEEDLE = "Eingangsbestätigung"
DEFAULT_SUBJECT_PATTERN = re.compile(r"eingangsbest.tigung", re.IGNORECASE)
DEFAULT_INBOX_FOLDER = "INBOX"
DEFAULT_MATCH_HOURS = 168.0


def _decode_mime_header(raw: str | bytes | None) -> str:
    if raw is None:
        return ""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        parts = email.header.decode_header(str(raw))
    except (TypeError, ValueError, email.errors.HeaderParseError):
        return str(raw).strip()
    out: list[str] = []
    for chunk, charset in parts:
        if isinstance(chunk, bytes):
            out.append(chunk.decode(charset or "utf-8", errors="replace"))
        else:
            out.append(str(chunk))
    return "".join(out).strip()


def _parse_message_date(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        parsed = email.utils.parsedate_to_datetime(str(raw))
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _parse_iso_timestamp(raw: Any) -> datetime | None:
    if raw is None or raw == "":
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _subject_matches_receipt(subject: str, *, subject_needle: str) -> bool:
    subject_norm = _decode_mime_header(subject)
    if subject_needle.lower() in subject_norm.lower():
        return True
    return bool(DEFAULT_SUBJECT_PATTERN.search(subject_norm))


def _parse_header_fields(header_bytes: bytes) -> tuple[str, str, str | None]:
    msg = email.message_from_bytes(header_bytes)
    from_header = _decode_mime_header(msg.get("From"))
    subject = _decode_mime_header(msg.get("Subject"))
    if not _subject_matches_receipt(subject, subject_needle=DEFAULT_SUBJECT_NEEDLE):
        raw_text = header_bytes.decode("utf-8", errors="ignore")
        if DEFAULT_SUBJECT_PATTERN.search(raw_text):
            for line in raw_text.splitlines():
                if line.lower().startswith("subject:"):
                    subject = line.split(":", 1)[1].strip()
                    break
    date_raw = str(msg.get("Date") or "")
    return from_header, subject, date_raw or None


def is_dfs_receipt_message(
    *,
    from_header: str,
    subject: str,
    from_domains: tuple[str, ...] = DEFAULT_FROM_DOMAINS,
    subject_needle: str = DEFAULT_SUBJECT_NEEDLE,
) -> bool:
    """Return True for DFS-style receipt confirmations."""
    from_norm = _decode_mime_header(from_header).lower()
    if not _subject_matches_receipt(subject, subject_needle=subject_needle):
        return False
    return any(domain.lower() in from_norm for domain in from_domains)


def match_outgoing_mail_job(
    jobs: dict[str, dict[str, Any]],
    receipt_ts: float,
    *,
    max_age_hours: float = DEFAULT_MATCH_HOURS,
) -> dict[str, Any] | None:
    """Pick the latest external submitted job before ``receipt_ts`` (heuristic)."""
    best_job: dict[str, Any] | None = None
    best_send_ts: float | None = None
    window = float(max_age_hours) * 3600.0
    for job in jobs.values():
        if str(job.get("channel") or "") != "external":
            continue
        status = str(job.get("status") or "").lower()
        if status not in {"submitted", "partial"}:
            continue
        updated = _parse_iso_timestamp(job.get("updated_at"))
        if updated is None:
            continue
        send_ts = updated.timestamp()
        if send_ts > receipt_ts:
            continue
        age = receipt_ts - send_ts
        if age > window:
            continue
        if best_send_ts is None or send_ts > best_send_ts:
            best_job = job
            best_send_ts = send_ts
    if best_job is None or best_send_ts is None:
        return None
    return {
        "mail_job_id": best_job.get("mail_job_id"),
        "flight_id": best_job.get("flight_id"),
        "callsign": best_job.get("callsign"),
        "submitted_at": best_job.get("updated_at"),
        "delta_seconds": int(receipt_ts - best_send_ts),
        "confidence": "heuristic_nearest_prior_external",
    }


def _quote_mailbox(name: str) -> str:
    folder = str(name or "").strip()
    if folder.startswith('"') and folder.endswith('"'):
        return folder
    return f'"{folder}"'


def _list_mailboxes(client: imaplib.IMAP4) -> list[tuple[str, str]]:
    """Return ``[(flags, mailbox_name), ...]`` from LIST."""
    typ, data = client.list()
    if typ != "OK" or not data:
        return []
    rows: list[tuple[str, str]] = []
    for raw in data:
        if raw is None:
            continue
        line = raw.decode("utf-8", errors="replace") if isinstance(raw, bytes) else str(raw)
        match = re.match(r'\(([^)]*)\)\s+"([^"]*)"\s+(.+)$', line)
        if not match:
            continue
        flags, _delim, mailbox = match.groups()
        rows.append((flags, mailbox.strip().strip('"')))
    return rows


def _enable_imap_utf8(client: imaplib.IMAP4) -> None:
    """Enable UTF-8 mailbox names when the server supports RFC 6855."""
    try:
        if hasattr(client, "enable"):
            typ, _ = client.enable("UTF8=ACCEPT")
            if typ == "OK":
                client._encoding = "utf-8"  # noqa: SLF001
    except Exception:  # noqa: BLE001
        pass


def _mailbox_arg(name: str) -> str:
    folder = str(name or "").strip()
    if folder.upper() == "INBOX":
        return "INBOX"
    if folder.startswith('"') and folder.endswith('"'):
        return folder
    if any(ord(ch) > 127 for ch in folder) or " " in folder or "." in folder:
        return f'"{folder}"'
    return folder


def resolve_trash_folder(
    client: imaplib.IMAP4,
    *,
    configured: str | None = None,
) -> str:
    """Resolve trash folder from server LIST (\\Trash), optional config fallback."""
    rows = _list_mailboxes(client)
    for flags, mailbox in rows:
        if "\\Trash" in flags or "\\Deleted" in flags:
            return mailbox
    configured_name = str(configured or "").strip()
    if configured_name:
        names = {mailbox for _flags, mailbox in rows}
        if configured_name in names:
            return configured_name
    fallbacks = (
        "INBOX.Gelöschte Objekte",
        "INBOX.Trash",
        "Trash",
        "Deleted",
        "Deleted Items",
    )
    names = {mailbox for _flags, mailbox in rows}
    for candidate in fallbacks:
        if candidate in names:
            return candidate
    raise RuntimeError("imap_trash_folder_not_found")


def _connect_imap(
    *,
    host: str,
    port: int,
    username: str,
    password: str,
    timeout_seconds: float,
    imap_factory: Callable[..., Any] | None = None,
) -> imaplib.IMAP4:
    factory = imap_factory or imaplib.IMAP4_SSL
    context = ssl.create_default_context()
    client = factory(host, int(port), ssl_context=context, timeout=float(timeout_seconds))
    typ, _ = client.login(username, password)
    if typ != "OK":
        raise RuntimeError(f"imap_login_failed:{typ}")
    _enable_imap_utf8(client)
    return client


def _move_messages(
    client: imaplib.IMAP4,
    *,
    uids: list[str],
    trash_folder: str,
) -> None:
    if not uids:
        return
    uid_set = ",".join(str(uid) for uid in uids)
    mailbox = _mailbox_arg(trash_folder)
    move = getattr(client, "move", None)
    if callable(move):
        typ, _ = move(uid_set, trash_folder)
        if typ == "OK":
            return
    typ, _ = client.uid("COPY", uid_set, mailbox)
    if typ != "OK":
        raise RuntimeError(f"imap_copy_to_trash_failed:{typ}")
    typ, _ = client.uid("STORE", uid_set, "+FLAGS", "(\\Deleted)")
    if typ != "OK":
        raise RuntimeError(f"imap_mark_deleted_failed:{typ}")
    typ, _ = client.expunge()
    if typ != "OK":
        raise RuntimeError(f"imap_expunge_failed:{typ}")


def _append_receipt_log(path: Path, record: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, separators=(",", ":"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line + "\n")
        fh.flush()
        os.fsync(fh.fileno())


def process_inbox_receipts(
    *,
    imap_cfg: dict[str, Any],
    receipt_cfg: dict[str, Any],
    audit_jobs: dict[str, dict[str, Any]] | None = None,
    log_path: Path | None = None,
    imap_factory: Callable[..., Any] | None = None,
    now_ts: float | None = None,
) -> dict[str, Any]:
    """Search INBOX for DFS receipts, log optional matches, move to trash."""
    if not isinstance(imap_cfg, dict) or not imap_cfg.get("enabled"):
        raise ValueError("imap_receipt_cleanup_disabled")
    host = str(imap_cfg.get("host") or "").strip()
    username = str(imap_cfg.get("username") or imap_cfg.get("user") or "").strip()
    password = str(imap_cfg.get("password") or "")
    if not host or not username or not password:
        raise ValueError("imap_receipt_incomplete_credentials")

    inbox_folder = str(receipt_cfg.get("inbox_folder") or DEFAULT_INBOX_FOLDER).strip()
    if inbox_folder.upper() != "INBOX":
        raise ValueError("imap_receipt_inbox_only")
    subject_needle = str(receipt_cfg.get("subject_needle") or DEFAULT_SUBJECT_NEEDLE)
    from_domains = tuple(receipt_cfg.get("from_domains") or DEFAULT_FROM_DOMAINS)
    match_hours = float(receipt_cfg.get("match_hours") or DEFAULT_MATCH_HOURS)
    trash_folder_cfg = str(receipt_cfg.get("trash_folder") or "").strip() or None
    timeout_seconds = float(imap_cfg.get("timeout_seconds") or 30)

    clock = time.time() if now_ts is None else float(now_ts)
    processed: list[dict[str, Any]] = []
    client = _connect_imap(
        host=host,
        port=int(imap_cfg.get("port") or 993),
        username=username,
        password=password,
        timeout_seconds=timeout_seconds,
        imap_factory=imap_factory,
    )
    try:
        select_name = inbox_folder if inbox_folder.upper() == "INBOX" else _quote_mailbox(inbox_folder)
        typ, _ = client.select(select_name, readonly=False)
        if typ != "OK":
            raise RuntimeError(f"imap_select_inbox_failed:{typ}")

        trash_folder = resolve_trash_folder(client, configured=trash_folder_cfg)

        if len(from_domains) == 1:
            search_criteria = f'FROM "{from_domains[0]}"'
        else:
            search_criteria = "(OR " + " ".join(f'FROM "{d}"' for d in from_domains) + ")"
        typ, data = client.uid("SEARCH", None, search_criteria)
        if typ != "OK":
            raise RuntimeError(f"imap_search_failed:{typ}")
        uid_blob = (data[0] or b"").decode("ascii", errors="ignore").strip()
        candidate_uids = [uid for uid in uid_blob.split() if uid]

        matched_uids: list[str] = []
        for uid in candidate_uids:
            typ, fetched = client.uid("FETCH", uid, "(BODY.PEEK[HEADER])")
            if typ != "OK" or not fetched or not fetched[0]:
                continue
            header_bytes = fetched[0][1]
            if not isinstance(header_bytes, (bytes, bytearray)):
                continue
            from_header, subject, date_raw = _parse_header_fields(header_bytes)
            if not is_dfs_receipt_message(
                from_header=from_header,
                subject=subject,
                from_domains=from_domains,
                subject_needle=subject_needle,
            ):
                continue

            receipt_dt = _parse_message_date(date_raw)
            receipt_ts = receipt_dt.timestamp() if receipt_dt else clock
            match = None
            if audit_jobs:
                match = match_outgoing_mail_job(
                    audit_jobs,
                    receipt_ts,
                    max_age_hours=match_hours,
                )
            record = {
                "processed_at": datetime.fromtimestamp(clock, tz=timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ"
                ),
                "uid": uid,
                "from": _decode_mime_header(from_header),
                "subject": _decode_mime_header(subject),
                "receipt_date": receipt_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
                if receipt_dt
                else None,
                "trash_folder": trash_folder,
                "match": match,
            }
            if log_path is not None:
                _append_receipt_log(log_path, record)
            processed.append(record)
            matched_uids.append(uid)

        if matched_uids:
            _move_messages(client, uids=matched_uids, trash_folder=trash_folder)

        return {
            "checked_at": datetime.fromtimestamp(clock, tz=timezone.utc).strftime(
                "%Y-%m-%dT%H:%M:%SZ"
            ),
            "inbox_folder": inbox_folder,
            "trash_folder": trash_folder,
            "candidates": len(candidate_uids),
            "moved": len(matched_uids),
            "processed": processed,
        }
    finally:
        try:
            client.logout()
        except Exception:  # noqa: BLE001
            pass
