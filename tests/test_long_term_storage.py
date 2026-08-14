from __future__ import annotations

import importlib.util
import json
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = (
    ROOT
    / "appdaemon/apps/overflight_monitor/engine/long_term_storage.py"
)


def load_module() -> Any:
    spec = importlib.util.spec_from_file_location(
        "tested_long_term_storage",
        MODULE_PATH,
    )
    if spec is None or spec.loader is None:
        raise RuntimeError("Long-term storage module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def flight(
    flight_id: str,
    closest_at: str,
    *,
    email_sent: bool = False,
) -> dict[str, Any]:
    return {
        "id": flight_id,
        "icao24": f"icao-{flight_id}",
        "callsign": f"CALL-{flight_id}",
        "registration": "D-TEST",
        "aircraft_type": "A320",
        "category": 3,
        "status": "completed",
        "overflight_start": closest_at,
        "overflight_end": closest_at,
        "closest_at": closest_at,
        "closest_distance_km": 4.2,
        "closest_altitude_ft": 7000,
        "closest_speed_kts": 250,
        "closest_latitude": 48.1,
        "closest_longitude": 11.7,
        "departure_icao": "EDDM",
        "arrival_icao": "EDDF",
        "muc_related": True,
        "triggered_rules": ["corridor"],
        "enrichment_status": "complete",
        "enrichment_attempts": 1,
        "last_enrichment_at": closest_at,
        "email_sent": email_sent,
        "email_sent_at": closest_at if email_sent else None,
        "created_at": closest_at,
        "updated_at": closest_at,
        "future_legacy_field": {"must": "survive"},
    }


class LongTermStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.module = load_module()

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="overflight-sqlite-")
        self.base = Path(self.temp.name)
        self.database = self.base / "overflights.sqlite"
        self.snapshot = self.base / "backup/overflights-snapshot.sqlite"
        self.archive = self.module.LongTermArchive(self.database, self.snapshot)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_import_is_idempotent_and_preserves_complete_legacy_payload(self) -> None:
        records = [
            flight("old", "2024-01-15T12:00:00+00:00"),
            flight("new", "2026-07-28T12:00:00+00:00", email_sent=True),
        ]

        first = self.archive.import_records(records)
        second = self.archive.import_records(records)

        self.assertEqual(first.source_count, 2)
        self.assertEqual(second.source_count, 2)
        self.assertEqual(self.archive.count(), 2)
        self.assertEqual(self.archive.flight_ids(), {"old", "new"})
        with closing(sqlite3.connect(self.database)) as connection:
            rows = connection.execute(
                """
                SELECT flight_id, external_email_status, external_email_sent,
                       is_overflight, weather_status, manual_feedback_status,
                       legacy_json
                FROM overflights
                ORDER BY flight_id
                """
            ).fetchall()
        by_id = {row[0]: row for row in rows}
        self.assertEqual(by_id["old"][1], "legacy_unknown")
        self.assertEqual(by_id["old"][2], 0)
        self.assertIsNone(by_id["old"][3])
        self.assertEqual(by_id["old"][4], "not_configured")
        self.assertEqual(by_id["old"][5], "none")
        self.assertEqual(by_id["new"][1], "submitted")
        self.assertEqual(by_id["new"][2], 1)
        self.assertEqual(
            json.loads(by_id["old"][6])["future_legacy_field"],
            {"must": "survive"},
        )

    def test_records_older_than_ninety_days_and_one_year_are_retained(self) -> None:
        self.archive.import_records(
            [
                flight("older-than-year", "2024-01-01T00:00:00+00:00"),
                flight("older-than-90-days", "2026-01-01T00:00:00+00:00"),
                flight("current", "2026-07-28T00:00:00+00:00"),
            ]
        )

        self.assertEqual(
            self.archive.flight_ids(),
            {"older-than-year", "older-than-90-days", "current"},
        )

    def test_classification_and_corridor_are_updated_idempotently(self) -> None:
        record = flight("classified", "2026-08-14T10:00:00+00:00")
        record.update(
            {
                "aircraft_classification": "allowed_airliner",
                "aircraft_classification_reason": "airliner_category:A3",
                "aircraft_classification_rule_version": "260814.01",
                "corridor": "core",
            }
        )
        self.archive.import_records([record])
        record["corridor"] = "outside"
        self.archive.import_records([record])
        with closing(sqlite3.connect(self.database)) as connection:
            row = connection.execute(
                """
                SELECT classification_reason, classification_rule_version, corridor
                FROM overflights WHERE flight_id='classified'
                """
            ).fetchone()
        self.assertEqual(
            row,
            ("allowed_airliner:airliner_category:A3", "260814.01", "outside"),
        )

    def test_import_supports_more_than_historical_sqlite_parameter_limit(self) -> None:
        records = [
            flight(f"bulk-{index}", "2026-01-01T00:00:00+00:00")
            for index in range(1_050)
        ]

        report = self.archive.initialize_from_records(records)

        self.assertEqual(report.source_count, 1_050)
        self.assertEqual(report.database_count, 1_050)
        self.assertEqual(len(self.archive.flight_ids()), 1_050)

    def test_duplicate_or_missing_source_ids_fail_without_partial_import(self) -> None:
        for records in (
            [flight("same", "2026-01-01T00:00:00+00:00")] * 2,
            [{"closest_at": "2026-01-01T00:00:00+00:00"}],
        ):
            with self.subTest(records=records):
                with self.assertRaises(ValueError):
                    self.archive.import_records(records)
                self.assertFalse(self.database.exists())

    def test_unknown_future_schema_is_not_downgraded(self) -> None:
        with closing(sqlite3.connect(self.database)) as connection:
            connection.execute("PRAGMA user_version = 99")
            connection.commit()

        with self.assertRaisesRegex(RuntimeError, "Unsupported SQLite schema"):
            self.archive.import_records(
                [flight("a", "2026-01-01T00:00:00+00:00")]
            )
        with closing(sqlite3.connect(self.database)) as connection:
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 99)

    def test_snapshot_is_consistent_and_restorable(self) -> None:
        records = [
            flight("a", "2025-01-01T00:00:00+00:00"),
            flight("b", "2026-01-01T00:00:00+00:00"),
        ]
        self.archive.import_records(records)

        result = self.archive.create_snapshot()

        self.assertEqual(result, self.snapshot)
        self.assertTrue(self.snapshot.is_file())
        with closing(sqlite3.connect(self.snapshot)) as restored:
            self.assertEqual(restored.execute("PRAGMA integrity_check").fetchone()[0], "ok")
            self.assertEqual(
                {
                    row[0]
                    for row in restored.execute(
                        "SELECT flight_id FROM overflights"
                    )
                },
                {"a", "b"},
            )

    def test_first_initialization_is_atomic_and_idempotent(self) -> None:
        records = [flight("a", "2026-01-01T00:00:00+00:00")]

        first = self.archive.initialize_from_records(records)
        second = self.archive.initialize_from_records(records)

        self.assertEqual(first.inserted_count, 1)
        self.assertEqual(second.inserted_count, 0)
        self.assertEqual(self.archive.flight_ids(), {"a"})
        self.assertEqual(list(self.base.glob(".overflights.sqlite.*.tmp")), [])

    def test_failed_first_initialization_publishes_no_database(self) -> None:
        records = [flight("a", "2026-01-01T00:00:00+00:00")]

        with mock.patch.object(
            self.module.LongTermArchive,
            "_integrity_check",
            side_effect=RuntimeError("simulated integrity failure"),
        ):
            with self.assertRaisesRegex(RuntimeError, "integrity failure"):
                self.archive.initialize_from_records(records)

        self.assertFalse(self.database.exists())
        self.assertEqual(list(self.base.glob(".overflights.sqlite.*.tmp")), [])

    def test_snapshot_replace_failure_keeps_previous_snapshot(self) -> None:
        self.archive.initialize_from_records(
            [flight("a", "2026-01-01T00:00:00+00:00")]
        )
        self.snapshot.parent.mkdir(parents=True, exist_ok=True)
        self.snapshot.write_bytes(b"previous snapshot")

        with mock.patch.object(
            self.module.os,
            "replace",
            side_effect=OSError("simulated replace failure"),
        ):
            with self.assertRaisesRegex(OSError, "replace failure"):
                self.archive.create_snapshot()

        self.assertEqual(self.snapshot.read_bytes(), b"previous snapshot")
        self.assertEqual(
            list(self.snapshot.parent.glob(".overflights-snapshot.sqlite.*.tmp")),
            [],
        )

    def test_common_analysis_queries_are_supported(self) -> None:
        self.archive.import_records(
            [
                flight("jan", "2026-01-15T12:00:00+00:00"),
                flight("feb", "2026-02-15T12:00:00+00:00", email_sent=True),
            ]
        )
        with closing(sqlite3.connect(self.database)) as connection:
            monthly = connection.execute(
                """
                SELECT substr(closest_at, 1, 7), COUNT(*)
                FROM overflights
                GROUP BY substr(closest_at, 1, 7)
                ORDER BY 1
                """
            ).fetchall()
            reported = connection.execute(
                "SELECT COUNT(*) FROM overflights WHERE external_email_sent = 1"
            ).fetchone()[0]

        self.assertEqual(monthly, [("2026-01", 1), ("2026-02", 1)])
        self.assertEqual(reported, 1)


if __name__ == "__main__":
    unittest.main()
