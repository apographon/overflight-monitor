"""Unit tests for DFS receipt INBOX cleanup (search, match, trash)."""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
IMAP_RECEIPTS_PATH = (
    ROOT / "appdaemon/apps/overflight_monitor/engine/imap_inbox_receipts.py"
)


def load_receipts() -> Any:
    spec = importlib.util.spec_from_file_location("tested_imap_inbox_receipts", IMAP_RECEIPTS_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("imap_inbox_receipts module missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class FakeImap:
    def __init__(self, *, messages: dict[str, bytes], trash_folder: str = "Trash") -> None:
        self.messages = dict(messages)
        self.trash_folder = trash_folder
        self.login_calls: list[tuple[str, str]] = []
        self.move_calls: list[tuple[str, str]] = []
        self.deleted: list[str] = []
        self.logged_out = False
        self.mailboxes = [
            '(\\HasNoChildren \\Trash) "/" Trash',
            '(\\HasNoChildren) "/" INBOX',
        ]

    def login(self, user: str, password: str) -> tuple[str, list[Any]]:
        self.login_calls.append((user, password))
        return ("OK", [b"Logged in"])

    def select(self, mailbox: str, readonly: bool = False) -> tuple[str, list[Any]]:
        if mailbox not in {"INBOX", '"INBOX"'}:
            return ("NO", [b"bad mailbox"])
        return ("OK", [b"1"])

    def list(self) -> tuple[str, list[bytes]]:
        return ("OK", [row.encode("utf-8") for row in self.mailboxes])

    def uid(self, command: str, *args: Any) -> tuple[str, list[Any]]:
        cmd = command.upper()
        if cmd == "SEARCH":
            uids = list(self.messages.keys())
            return ("OK", [b" ".join(uid.encode("ascii") for uid in uids)])
        if cmd == "FETCH":
            uid = str(args[0])
            header = self.messages.get(uid)
            if header is None:
                return ("NO", [None])
            return ("OK", [(b"1 (BODY[HEADER] {%d})" % len(header), header)])
        if cmd == "COPY":
            return ("OK", [b"copied"])
        if cmd == "STORE":
            self.deleted.extend(str(args[0]).split(","))
            return ("OK", [b"stored"])
        return ("BAD", [b"unknown"])

    def move(self, uid_set: str, mailbox: str) -> tuple[str, list[Any]]:
        self.move_calls.append((uid_set, mailbox))
        for uid in uid_set.split(","):
            self.messages.pop(uid, None)
        return ("OK", [b"moved"])

    def expunge(self) -> tuple[str, list[Any]]:
        return ("OK", [b"expunged"])

    def logout(self) -> tuple[str, list[Any]]:
        self.logged_out = True
        return ("OK", [b"Bye"])


def receipt_header(*, subject: str = "Eingangsbestätigung Ihrer Mail") -> bytes:
    return (
        f"From: Fluglaerm <fluglaerm@dfs.de>\r\n"
        f"Subject: {subject}\r\n"
        f"Date: Mon, 17 Aug 2026 05:20:00 +0000\r\n"
        f"\r\n"
    ).encode("utf-8")


class ReceiptMatcherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_receipts()

    def test_is_dfs_receipt_message_positive(self) -> None:
        self.assertTrue(
            self.mod.is_dfs_receipt_message(
                from_header="Fluglaerm <fluglaerm@dfs.de>",
                subject="Eingangsbestätigung Ihrer Mail",
            )
        )

    def test_is_dfs_receipt_message_rejects_wrong_subject(self) -> None:
        self.assertFalse(
            self.mod.is_dfs_receipt_message(
                from_header="Fluglaerm <fluglaerm@dfs.de>",
                subject="Ihre Anfrage",
            )
        )

    def test_match_outgoing_mail_job_picks_nearest_prior(self) -> None:
        jobs = {
            "a": {
                "mail_job_id": "f1:auto:external",
                "channel": "external",
                "status": "submitted",
                "updated_at": "2026-08-16T18:00:00Z",
                "callsign": "ABC123",
            },
            "b": {
                "mail_job_id": "f2:auto:external",
                "channel": "external",
                "status": "submitted",
                "updated_at": "2026-08-17T04:00:00Z",
                "callsign": "XYZ789",
            },
            "c": {
                "mail_job_id": "f3:auto:internal_protocol",
                "channel": "internal_protocol",
                "status": "submitted",
                "updated_at": "2026-08-17T04:30:00Z",
            },
        }
        receipt_ts = 1_786_944_000.0  # 2026-08-17T05:20:00Z
        match = self.mod.match_outgoing_mail_job(jobs, receipt_ts, max_age_hours=48)
        self.assertIsNotNone(match)
        assert match is not None
        self.assertEqual(match["mail_job_id"], "f2:auto:external")
        self.assertEqual(match["callsign"], "XYZ789")
        self.assertEqual(match["confidence"], "heuristic_nearest_prior_external")


class ReceiptCleanupIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.mod = load_receipts()

    def test_process_moves_matching_receipt_and_logs_match(self) -> None:
        fake = FakeImap(
            messages={
                "101": receipt_header(),
                "102": receipt_header(subject="Newsletter"),
            },
            trash_folder="INBOX.Gelöschte Objekte",
        )
        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "dfs-receipts.jsonl"
            jobs = {
                "x": {
                    "mail_job_id": "flight1:auto:external",
                    "flight_id": "flight1",
                    "channel": "external",
                    "status": "submitted",
                    "updated_at": "2026-08-16T20:00:00Z",
                    "callsign": "TUI1AB",
                }
            }
            result = self.mod.process_inbox_receipts(
                imap_cfg={
                    "enabled": True,
                    "host": "imap.example.com",
                    "port": 993,
                    "username": "sender@example.com",
                    "password": "secret",
                },
                receipt_cfg={"inbox_folder": "INBOX", "trash_folder": "INBOX.Gelöschte Objekte"},
                audit_jobs=jobs,
                log_path=log_path,
                imap_factory=lambda *a, **k: fake,
                now_ts=1_786_944_000.0,
            )
            self.assertEqual(result["moved"], 1)
            self.assertEqual(result["candidates"], 2)
            self.assertEqual(len(fake.move_calls), 1)
            self.assertNotIn("101", fake.messages)
            self.assertIn("102", fake.messages)
            lines = log_path.read_text(encoding="utf-8").strip().splitlines()
            self.assertEqual(len(lines), 1)
            record = json.loads(lines[0])
            self.assertEqual(record["uid"], "101")
            self.assertEqual(record["match"]["mail_job_id"], "flight1:auto:external")

    def test_inbox_only_rejects_other_folder(self) -> None:
        with self.assertRaises(ValueError):
            self.mod.process_inbox_receipts(
                imap_cfg={
                    "enabled": True,
                    "host": "imap.example.com",
                    "port": 993,
                    "username": "sender@example.com",
                    "password": "secret",
                },
                receipt_cfg={"inbox_folder": "INBOX.Sent"},
                audit_jobs={},
                log_path=None,
                imap_factory=lambda *a, **k: FakeImap(messages={}),
            )

    def test_disabled_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.mod.process_inbox_receipts(
                imap_cfg={"enabled": False},
                receipt_cfg={"inbox_folder": "INBOX"},
                audit_jobs={},
                log_path=None,
            )


if __name__ == "__main__":
    unittest.main()
