"""Structured mail audit journal (JSONL) + materialized job state.

Home Assistant receives only compact projections from this module.
The legacy ``emails.log`` is registered and kept append-only elsewhere;
this journal is the durable source of truth for new mail transitions.
"""

from __future__ import annotations

import hashlib
import json
import os
import secrets
import tempfile
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

SCHEMA_VERSION = 1

Origin = Literal["auto", "manual"]
Channel = Literal["external", "internal_protocol", "internal_test"]

MailStatus = Literal[
    "selected",
    "prepared",
    "submitting",
    "submitted",
    "partial",
    "unknown",
    "failed_retryable",
    "failed_terminal",
    "suppressed",
    "not_selected",
    "expired",
]

HA_RESULT_STATES = frozenset(
    {"none", "submitted", "partial", "failed", "suppressed", "simulated", "unknown"}
)

ALLOWED_ORIGINS = frozenset({"auto", "manual"})
ALLOWED_CHANNELS = frozenset({"external", "internal_protocol", "internal_test"})
ALLOWED_STATUSES = frozenset(
    {
        "selected",
        "prepared",
        "submitting",
        "submitted",
        "partial",
        "unknown",
        "failed_retryable",
        "failed_terminal",
        "suppressed",
        "not_selected",
        "expired",
    }
)

MAX_RETRY_ATTEMPTS = 3
RETRY_BACKOFF_SECONDS = (60, 300, 900)

RECIPIENT_ROLE_AUTHORITY = "authority"
RECIPIENT_ROLE_INTERNAL_ARCHIVE = "internal_archive"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso_timestamp(raw: Any) -> datetime | None:
    if raw is None or raw == "":
        return None
    try:
        return datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None


def _positive_int(raw: Any) -> int | None:
    """Return a positive int or None when the value is not a safe integer."""
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw if raw >= 1 else None
    if isinstance(raw, str) and raw.strip().isdigit():
        value = int(raw.strip())
        return value if value >= 1 else None
    return None


def message_sha256(subject: str, body: str) -> str:
    payload = f"{subject}\n\n{body}".encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def mail_job_id(
    flight_id: str,
    *,
    origin: Origin,
    channel: Channel,
    feedback_count: int | None = None,
) -> str:
    """Stable channel-scoped job id (never from subject/time/random template)."""
    flight = str(flight_id or "").strip() or "unknown"
    if origin == "manual":
        count = int(feedback_count or 1)
        return f"{flight}:manual:{count}:{channel}"
    return f"{flight}:{origin}:{channel}"


def retry_delay_seconds(attempt: int, *, jitter_ratio: float = 0.1) -> float:
    """Backoff 1/5/15 minutes with small jitter. ``attempt`` is 1-based after failure."""
    idx = max(0, min(int(attempt) - 1, len(RETRY_BACKOFF_SECONDS) - 1))
    base = float(RETRY_BACKOFF_SECONDS[idx])
    jitter = base * float(jitter_ratio) * (secrets.randbelow(1000) / 1000.0)
    return base + jitter


def next_retry_iso(attempt: int, *, now: float | None = None) -> str:
    clock = time.time() if now is None else float(now)
    when = datetime.fromtimestamp(clock + retry_delay_seconds(attempt), tz=timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def ha_result_state(to_status: str, *, channel: str | None = None) -> str:
    """Map internal job status onto the compact HA last_result sensor state."""
    if to_status == "submitted":
        if channel == "internal_test":
            return "simulated"
        return "submitted"
    if to_status == "partial":
        return "partial"
    if to_status in {"failed_retryable", "failed_terminal"}:
        return "failed"
    if to_status in {"suppressed", "not_selected", "expired"}:
        return "suppressed"
    if to_status == "unknown":
        return "unknown"
    return "none"


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(raw)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_name, path)
        # Best-effort directory fsync so the rename survives power loss.
        try:
            dir_fd = os.open(str(path.parent), os.O_RDONLY)
        except OSError:
            dir_fd = -1
        if dir_fd >= 0:
            try:
                os.fsync(dir_fd)
            finally:
                os.close(dir_fd)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def _count_lines(path: Path) -> int:
    count = 0
    with path.open("rb") as fh:
        for _ in fh:
            count += 1
    return count


class EmailAuditStore:
    """Append-only monthly JSONL audit + atomically replaced job materialization."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.root, 0o700)
        except OSError:
            pass
        self.jobs_path = self.root / "jobs.json"
        self.legacy_path = self.root / "legacy.json"
        self._jobs: dict[str, dict[str, Any]] = {}
        self._legacy: dict[str, Any] = {}
        self._event_count: int | None = 0
        self._last_event: dict[str, Any] | None = None
        self._problem: dict[str, Any] | None = None
        self._corrupt_tail: bool = False
        self._external_send_blocked: bool = False
        try:
            self._load_materialization()
        except Exception:
            # Never let journal recovery crash app startup / flight detection.
            self._jobs = {}
            self._event_count = None
            self._last_event = None
            self._block_external_send("jobs_materialization_corrupt")

    @property
    def external_send_blocked(self) -> bool:
        """True when jobs materialization is unsafe for external idempotency."""
        return bool(self._external_send_blocked)

    def _month_path(self, when: datetime | None = None) -> Path:
        stamp = when or datetime.now(timezone.utc)
        return self.root / f"{stamp.year:04d}-{stamp.month:02d}.jsonl"

    def _jsonl_paths(self) -> list[Path]:
        return sorted(self.root.glob("????-??.jsonl"))

    def _apply_event_to_jobs(
        self,
        jobs: dict[str, dict[str, Any]],
        event: dict[str, Any],
    ) -> None:
        mail_job_id = str(event.get("mail_job_id") or "").strip()
        if not mail_job_id:
            return
        attempt = _positive_int(event.get("attempt"))
        if attempt is None:
            attempt = _positive_int((jobs.get(mail_job_id) or {}).get("attempt")) or 1
        job = dict(jobs.get(mail_job_id) or {})
        extra = event.get("extra") if isinstance(event.get("extra"), dict) else {}
        job.update(
            {
                "mail_job_id": mail_job_id,
                "flight_id": event.get("flight_id") or job.get("flight_id"),
                "origin": event.get("origin") or job.get("origin"),
                "channel": event.get("channel") or job.get("channel"),
                "status": event.get("to_status") or job.get("status"),
                "result_code": event.get("result_code") or job.get("result_code"),
                "attempt": attempt,
                "next_retry_at": event.get("next_retry_at"),
                "message_sha256": event.get("message_sha256")
                or job.get("message_sha256"),
                "template_id": event.get("template_id") or job.get("template_id"),
                "slot_id": event.get("slot_id") or job.get("slot_id"),
                "tone": event.get("tone") or job.get("tone"),
                "feedback_count": event.get("feedback_count")
                if event.get("feedback_count") is not None
                else job.get("feedback_count"),
                "updated_at": event.get("occurred_at") or job.get("updated_at"),
                "callsign": extra.get("callsign") or job.get("callsign"),
            }
        )
        jobs[mail_job_id] = job

    def _event_is_compatible(self, event: dict[str, Any]) -> bool:
        """Reject journal lines that cannot uniquely and safely advance job state."""
        required = ("mail_job_id", "flight_id", "origin", "channel", "to_status", "result_code")
        for key in required:
            if not str(event.get(key) or "").strip():
                return False

        schema_raw = event.get("schema_version", SCHEMA_VERSION)
        # Require a real int (reject bool/str/float) matching the current schema.
        if isinstance(schema_raw, bool) or not isinstance(schema_raw, int):
            return False
        if schema_raw != SCHEMA_VERSION:
            return False

        origin = str(event.get("origin") or "")
        channel = str(event.get("channel") or "")
        to_status = str(event.get("to_status") or "")
        if origin not in ALLOWED_ORIGINS:
            return False
        if channel not in ALLOWED_CHANNELS:
            return False
        if to_status not in ALLOWED_STATUSES:
            return False

        attempt_raw = event.get("attempt", 1)
        if isinstance(attempt_raw, bool) or not isinstance(attempt_raw, int):
            return False
        if attempt_raw < 1:
            return False

        for key in ("occurred_at", "next_retry_at"):
            raw = event.get(key)
            if raw is None or raw == "":
                continue
            if _parse_iso_timestamp(raw) is None:
                return False

        flight_id = str(event.get("flight_id") or "").strip()
        mail_job_id = str(event.get("mail_job_id") or "").strip()
        if not mail_job_id.startswith(f"{flight_id}:"):
            return False
        if not mail_job_id.endswith(f":{channel}"):
            return False
        # Channel segment must match the event channel exactly.
        parts = mail_job_id.split(":")
        if len(parts) < 3 or parts[-1] != channel:
            return False
        if origin == "auto" and parts[1] != "auto":
            return False
        if origin == "manual" and parts[1] != "manual":
            return False
        return True

    def _rebuild_jobs_from_jsonl(self) -> tuple[bool, str | None]:
        """Rebuild jobs from monthly JSONL.

        Returns ``(True, None)`` only when every non-empty journal line was
        fully validated. Any corrupt/incompatible line returns
        ``(False, reason)`` so external send stays fail-closed.
        """
        paths = self._jsonl_paths()
        if not paths:
            return False, "jsonl_missing"
        jobs: dict[str, dict[str, Any]] = {}
        event_count = 0
        last_event: dict[str, Any] | None = None
        for path in paths:
            try:
                with path.open("r", encoding="utf-8") as fh:
                    for line_no, line in enumerate(fh, start=1):
                        text = line.strip()
                        if not text:
                            continue
                        try:
                            event = json.loads(text)
                        except json.JSONDecodeError:
                            return False, f"jsonl_corrupt_line:{path.name}:{line_no}"
                        if not isinstance(event, dict) or not self._event_is_compatible(event):
                            return False, f"jsonl_incompatible_event:{path.name}:{line_no}"
                        try:
                            self._apply_event_to_jobs(jobs, event)
                        except (TypeError, ValueError, KeyError):
                            return False, f"jsonl_incompatible_event:{path.name}:{line_no}"
                        event_count += 1
                        extra = event.get("extra") if isinstance(event.get("extra"), dict) else {}
                        last_event = {
                            "occurred_at": event.get("occurred_at"),
                            "to_status": event.get("to_status"),
                            "channel": event.get("channel"),
                            "origin": event.get("origin"),
                            "result_code": event.get("result_code"),
                            "mail_job_id": event.get("mail_job_id"),
                            "callsign": extra.get("callsign"),
                        }
            except OSError:
                return False, f"jsonl_read_failed:{path.name}"
        if event_count <= 0:
            return False, "jsonl_empty"
        self._jobs = jobs
        self._event_count = event_count
        self._last_event = last_event
        return True, None

    def _block_external_send(self, code: str, *, persist: bool = False) -> None:
        self._external_send_blocked = True
        now = utc_now_iso()
        self._problem = {
            "code": code,
            "since": (self._problem or {}).get("since") or now,
            "last_error_at": now,
            "retry_at": None,
        }
        if persist:
            try:
                self._persist_materialization()
            except OSError:
                pass

    def _load_materialization(self) -> None:
        jobs_corrupt = False
        jobs_missing = not self.jobs_path.is_file()
        if not jobs_missing:
            try:
                raw = json.loads(self.jobs_path.read_text(encoding="utf-8"))
                jobs = raw.get("jobs") if isinstance(raw, dict) else None
                if isinstance(jobs, dict):
                    self._jobs = {
                        str(k): v for k, v in jobs.items() if isinstance(v, dict)
                    }
                else:
                    jobs_corrupt = True
                    self._jobs = {}
                self._event_count = (
                    int(raw.get("event_count"))
                    if isinstance(raw, dict) and raw.get("event_count") is not None
                    else None
                )
                last = raw.get("last_event") if isinstance(raw, dict) else None
                self._last_event = last if isinstance(last, dict) else None
                problem = raw.get("problem") if isinstance(raw, dict) else None
                self._problem = problem if isinstance(problem, dict) else None
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                jobs_corrupt = True
                self._jobs = {}
                self._event_count = None
                self._last_event = None

        has_jsonl = bool(self._jsonl_paths())
        # Missing materialization with an existing journal is as unsafe as a
        # corrupt jobs.json: both must rebuild before any external send.
        need_rebuild = jobs_corrupt or (jobs_missing and has_jsonl)
        if need_rebuild:
            ok, reason = self._rebuild_jobs_from_jsonl()
            if ok:
                self._external_send_blocked = False
                self._problem = {
                    "code": "jobs_materialization_rebuilt",
                    "since": utc_now_iso(),
                    "last_error_at": utc_now_iso(),
                    "retry_at": None,
                }
                try:
                    self._persist_materialization()
                except OSError:
                    self._block_external_send("jobs_materialization_corrupt")
            else:
                code = "jobs_materialization_corrupt"
                if reason and reason.startswith("jsonl_corrupt"):
                    code = "audit_corrupt_tail"
                elif reason and reason.startswith("jsonl_incompatible"):
                    code = "audit_incompatible_event"
                self._block_external_send(code)
                if reason and isinstance(self._problem, dict):
                    self._problem["detail"] = reason
        elif jobs_corrupt and not has_jsonl:
            self._block_external_send("jobs_materialization_corrupt")

        if self.legacy_path.is_file():
            try:
                legacy = json.loads(self.legacy_path.read_text(encoding="utf-8"))
                self._legacy = legacy if isinstance(legacy, dict) else {}
            except (OSError, json.JSONDecodeError, TypeError, ValueError):
                self._legacy = {}

    def _outbox_path(self, mail_job_id: str) -> Path:
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in mail_job_id)
        return self.root / "outbox" / f"{safe}.json"

    def save_outbox(
        self,
        mail_job_id: str,
        *,
        subject: str,
        body: str,
        to_addrs: list[str],
        bcc_addrs: list[str],
        message_sha256_value: str,
        template_id: str | None = None,
        slot_id: str | None = None,
        tone: str | None = None,
    ) -> None:
        """Persist the exact rendered external payload for identical protocol retries."""
        path = self._outbox_path(mail_job_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(path.parent, 0o700)
        except OSError:
            pass
        payload = {
            "mail_job_id": mail_job_id,
            "subject": subject,
            "body": body,
            "to": list(to_addrs),
            "bcc": list(bcc_addrs),
            "message_sha256": message_sha256_value,
            "template_id": template_id,
            "slot_id": slot_id,
            "tone": tone,
            "saved_at": utc_now_iso(),
        }
        _atomic_write_json(path, payload)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass

    def load_outbox(self, mail_job_id: str) -> dict[str, Any] | None:
        path = self._outbox_path(mail_job_id)
        if not path.is_file():
            return None
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError, TypeError, ValueError):
            return None
        if not isinstance(raw, dict):
            return None
        if str(raw.get("message_sha256") or "") == "":
            return None
        return raw

    def clear_outbox(self, mail_job_id: str) -> None:
        path = self._outbox_path(mail_job_id)
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass

    def _persist_materialization(self) -> None:
        payload = {
            "schema_version": SCHEMA_VERSION,
            "updated_at": utc_now_iso(),
            "event_count": self._event_count,
            "last_event": self._last_event,
            "problem": self._problem,
            "jobs": self._jobs,
        }
        _atomic_write_json(self.jobs_path, payload)

    def register_legacy_log(self, email_log: Path) -> dict[str, Any]:
        """Record size/lines/sha of existing emails.log without modifying it."""
        path = Path(email_log)
        record: dict[str, Any] = {
            "registered_at": utc_now_iso(),
            "path_basename": path.name,
            "exists": path.is_file(),
            "legacy": True,
        }
        if path.is_file():
            record["size_bytes"] = path.stat().st_size
            record["line_count"] = _count_lines(path)
            record["sha256"] = _file_sha256(path)
        else:
            record["size_bytes"] = 0
            record["line_count"] = 0
            record["sha256"] = None
            record["note"] = "emails.log not present at registration time"
        self._legacy = record
        _atomic_write_json(self.legacy_path, record)
        return dict(record)

    def legacy_fingerprint(self) -> dict[str, Any]:
        return dict(self._legacy)

    def append_event(
        self,
        *,
        mail_job_id: str,
        flight_id: str,
        origin: Origin,
        channel: Channel,
        from_status: str | None,
        to_status: MailStatus | str,
        result_code: str,
        attempt: int = 1,
        feedback_count: int | None = None,
        next_retry_at: str | None = None,
        message_sha256_value: str | None = None,
        template_id: str | None = None,
        slot_id: str | None = None,
        tone: str | None = None,
        recipient_roles: list[str] | None = None,
        extra: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Append one JSONL event and update materialization. Raises on I/O failure."""
        occurred = utc_now_iso()
        event: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "event_id": str(uuid.uuid4()),
            "occurred_at": occurred,
            "mail_job_id": mail_job_id,
            "flight_id": flight_id,
            "origin": origin,
            "feedback_count": feedback_count,
            "channel": channel,
            "from_status": from_status,
            "to_status": to_status,
            "result_code": result_code,
            "attempt": int(attempt),
            "next_retry_at": next_retry_at,
            "message_sha256": message_sha256_value,
            "template_id": template_id,
            "slot_id": slot_id,
            "tone": tone,
            "recipient_roles": list(recipient_roles or []),
        }
        if extra:
            # Never persist secrets / raw addresses / full bodies via extra.
            for key in ("password", "token", "secret", "body", "subject", "to", "bcc"):
                if key in extra:
                    raise ValueError(f"audit extra must not contain {key}")
            event["extra"] = extra

        path = self._month_path()
        line = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")
            fh.flush()
            os.fsync(fh.fileno())

        job = dict(self._jobs.get(mail_job_id) or {})
        job.update(
            {
                "mail_job_id": mail_job_id,
                "flight_id": flight_id,
                "origin": origin,
                "channel": channel,
                "status": to_status,
                "result_code": result_code,
                "attempt": int(attempt),
                "next_retry_at": next_retry_at,
                "message_sha256": message_sha256_value or job.get("message_sha256"),
                "template_id": template_id or job.get("template_id"),
                "slot_id": slot_id or job.get("slot_id"),
                "tone": tone or job.get("tone"),
                "feedback_count": feedback_count
                if feedback_count is not None
                else job.get("feedback_count"),
                "updated_at": occurred,
                "callsign": (extra or {}).get("callsign") or job.get("callsign"),
            }
        )
        self._jobs[mail_job_id] = job
        if isinstance(self._event_count, int):
            self._event_count += 1
        self._last_event = {
            "occurred_at": occurred,
            "to_status": to_status,
            "channel": channel,
            "origin": origin,
            "result_code": result_code,
            "mail_job_id": mail_job_id,
            "callsign": job.get("callsign"),
        }
        self._persist_materialization()
        return event

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        job = self._jobs.get(job_id)
        return dict(job) if isinstance(job, dict) else None

    def jobs(self) -> dict[str, dict[str, Any]]:
        return {k: dict(v) for k, v in self._jobs.items()}

    def set_problem(
        self,
        code: str,
        *,
        since: str | None = None,
        last_error_at: str | None = None,
        retry_at: str | None = None,
        clear: bool = False,
    ) -> None:
        if clear:
            self._problem = None
        else:
            now = utc_now_iso()
            existing = self._problem if isinstance(self._problem, dict) else {}
            self._problem = {
                "code": code,
                "since": since or existing.get("since") or now,
                "last_error_at": last_error_at or now,
                "retry_at": retry_at,
            }
        self._persist_materialization()

    def clear_problem_if_codes(self, codes: set[str]) -> None:
        if isinstance(self._problem, dict) and self._problem.get("code") in codes:
            self._problem = None
            self._persist_materialization()

    def problem(self) -> dict[str, Any] | None:
        return dict(self._problem) if isinstance(self._problem, dict) else None

    def recover_on_start(self) -> list[dict[str, Any]]:
        """Mark ``submitting`` jobs as ``unknown`` (no blind external retry)."""
        recovered: list[dict[str, Any]] = []
        for job_id, job in list(self._jobs.items()):
            if job.get("status") != "submitting":
                continue
            event = self.append_event(
                mail_job_id=job_id,
                flight_id=str(job.get("flight_id") or ""),
                origin=job.get("origin") or "auto",  # type: ignore[arg-type]
                channel=job.get("channel") or "external",  # type: ignore[arg-type]
                from_status="submitting",
                to_status="unknown",
                result_code="submit_outcome_unknown",
                attempt=int(job.get("attempt") or 1),
                feedback_count=job.get("feedback_count"),
                message_sha256_value=job.get("message_sha256"),
                template_id=job.get("template_id"),
                slot_id=job.get("slot_id"),
                tone=job.get("tone"),
                extra={"callsign": job.get("callsign"), "recovery": "startup_submitting"},
            )
            recovered.append(event)
        self.set_problem("submit_outcome_unknown") if recovered else None
        if recovered:
            self.set_problem("submit_outcome_unknown")
        return recovered

    def scan_jsonl_integrity(self) -> dict[str, Any]:
        """Detect truncated/invalid JSONL lines; keep prior events readable but fail-closed."""
        path = self._month_path()
        result = {
            "path": str(path),
            "corrupt_tail": False,
            "usable_lines": 0,
        }
        if not path.is_file():
            return result
        usable = 0
        dirty = False
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                text = line.strip()
                if not text:
                    continue
                try:
                    event = json.loads(text)
                except json.JSONDecodeError:
                    dirty = True
                    continue
                if not isinstance(event, dict) or not self._event_is_compatible(event):
                    dirty = True
                    continue
                usable += 1
        result["usable_lines"] = usable
        result["corrupt_tail"] = dirty
        self._corrupt_tail = dirty
        if dirty:
            self._block_external_send("audit_corrupt_tail", persist=True)
        return result

    def pending_jobs(self, *, now: float | None = None) -> list[dict[str, Any]]:
        """Open mail jobs including those waiting on backoff.

        Each entry includes ``pending_state`` of ``due`` or ``waiting``.
        """
        clock = time.time() if now is None else float(now)
        pending: list[dict[str, Any]] = []
        for job in self._jobs.values():
            status = job.get("status")
            open_status = status in {"prepared", "failed_retryable", "submitting", "selected"}
            partial_open = status == "partial"
            if not (open_status or partial_open):
                continue
            entry = dict(job)
            retry_at = job.get("next_retry_at")
            waiting = False
            if retry_at:
                try:
                    due = datetime.fromisoformat(
                        str(retry_at).replace("Z", "+00:00")
                    ).timestamp()
                    waiting = clock < due
                except ValueError:
                    waiting = False
            entry["pending_state"] = "waiting" if waiting else "due"
            pending.append(entry)
        return pending

    def ha_projection(self) -> dict[str, Any]:
        """Compact HA sensor payloads (no lines/text/recipients/subject/body/path)."""
        last = self._last_event or {}
        last_status = str(last.get("to_status") or "")
        last_channel = last.get("channel")
        result_state = ha_result_state(last_status, channel=str(last_channel or ""))
        if not last:
            result_state = "none"

        pending = self.pending_jobs()
        due_count = sum(1 for job in pending if job.get("pending_state") == "due")
        waiting_count = sum(1 for job in pending if job.get("pending_state") == "waiting")
        oldest_due = None
        next_retry = None
        for job in pending:
            updated = job.get("updated_at")
            if updated and (oldest_due is None or str(updated) < str(oldest_due)):
                oldest_due = updated
            retry_at = job.get("next_retry_at")
            if retry_at and (next_retry is None or str(retry_at) < str(next_retry)):
                next_retry = retry_at

        problem = self.problem()
        if self._corrupt_tail and (problem is None or problem.get("code") != "audit_corrupt_tail"):
            problem = {
                "code": "audit_corrupt_tail",
                "since": utc_now_iso(),
                "last_error_at": utc_now_iso(),
                "retry_at": None,
            }
        if self._external_send_blocked and problem is None:
            problem = {
                "code": "jobs_materialization_corrupt",
                "since": utc_now_iso(),
                "last_error_at": utc_now_iso(),
                "retry_at": None,
            }

        email_log_attrs = {
            "friendly_name": "Overflight Monitor E-Mail-Protokoll",
            "icon": "mdi:email-search",
            "legacy": True,
            "last_event_at": last.get("occurred_at"),
            "last_status": last_status or None,
            "last_channel": last_channel,
            "last_origin": last.get("origin"),
            "last_error_code": last.get("result_code")
            if last_status in {"failed_retryable", "failed_terminal", "unknown"}
            else None,
        }
        # Strip Nones to keep payload small / stable.
        email_log_attrs = {k: v for k, v in email_log_attrs.items() if v is not None}

        last_result_attrs = {
            "friendly_name": "Overflight Monitor E-Mail letzter Ausgang",
            "icon": "mdi:email-check-outline",
            "occurred_at": last.get("occurred_at"),
            "origin": last.get("origin"),
            "channel": last_channel,
            "callsign": last.get("callsign"),
            "result_code": last.get("result_code"),
        }
        last_result_attrs = {
            k: v for k, v in last_result_attrs.items() if v is not None
        }

        pending_attrs = {
            "friendly_name": "Overflight Monitor E-Mail wartend",
            "icon": "mdi:email-sync-outline",
            "unit_of_measurement": "Jobs",
            "state_class": "measurement",
            "due_count": due_count,
            "waiting_count": waiting_count,
        }
        if oldest_due:
            pending_attrs["oldest_due_at"] = oldest_due
        if next_retry:
            pending_attrs["next_retry_at"] = next_retry

        problem_attrs = {
            "friendly_name": "Overflight Monitor E-Mail Problem",
            "device_class": "problem",
            "icon": "mdi:email-alert",
        }
        if problem:
            problem_attrs.update(
                {
                    "code": problem.get("code"),
                    "since": problem.get("since"),
                    "last_error_at": problem.get("last_error_at"),
                    "retry_at": problem.get("retry_at"),
                }
            )
            problem_attrs = {k: v for k, v in problem_attrs.items() if v is not None}

        count_state = (
            "unknown" if self._event_count is None else str(int(self._event_count))
        )
        return {
            "email_log": {"state": count_state, "attributes": email_log_attrs},
            "last_result": {"state": result_state, "attributes": last_result_attrs},
            "pending": {"state": str(len(pending)), "attributes": pending_attrs},
            "problem": {
                "state": "on" if problem else "off",
                "attributes": problem_attrs,
            },
        }


def payload_size_bytes(state: str, attributes: dict[str, Any]) -> int:
    """Approximate HA state payload size used in regression tests."""
    return len(json.dumps({"state": state, "attributes": attributes}, ensure_ascii=False).encode("utf-8"))
