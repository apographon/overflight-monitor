"""SQLite-backed long-term archive for completed overflight records.

The JSON/Home-Assistant archive remains the source of truth until this archive
is explicitly enabled and operationally accepted. Imports are idempotent and
retain the complete source record as canonical JSON.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

SCHEMA_VERSION = 1


@dataclass(frozen=True)
class ImportReport:
    source_count: int
    inserted_count: int
    database_count: int
    source_ids_verified: bool


def _canonical_json(record: dict[str, Any]) -> str:
    return json.dumps(
        record,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )


def _optional_bool(value: Any) -> int | None:
    if value is None:
        return None
    return int(bool(value))


def _external_email_status(record: dict[str, Any]) -> str:
    if record.get("email_sent") is True:
        return "submitted"
    # False in the legacy model does not distinguish "not selected", blocked,
    # dry-run and failed attempts. Do not invent a more precise status.
    return "legacy_unknown"


def _record_values(record: dict[str, Any]) -> tuple[Any, ...]:
    flight_id = str(record.get("id") or "").strip()
    if not flight_id:
        raise ValueError("Completed record has no stable id")
    email_status = _external_email_status(record)
    return (
        flight_id,
        record.get("icao24"),
        record.get("callsign"),
        record.get("registration"),
        record.get("aircraft_type"),
        record.get("category"),
        record.get("status"),
        record.get("overflight_start"),
        record.get("overflight_end"),
        record.get("closest_at"),
        record.get("closest_distance_km"),
        record.get("closest_altitude_ft"),
        record.get("closest_speed_kts"),
        record.get("closest_latitude"),
        record.get("closest_longitude"),
        record.get("departure_icao"),
        record.get("arrival_icao"),
        None,
        None,
        _optional_bool(record.get("muc_related")),
        _optional_bool(record.get("is_overflight")),
        ":".join(
            value
            for value in (
                str(record.get("aircraft_classification") or "").strip(),
                str(record.get("aircraft_classification_reason") or "").strip(),
            )
            if value
        )
        or None,
        record.get("aircraft_classification_rule_version"),
        record.get("corridor"),
        None,
        "not_configured",
        None,
        None,
        None,
        None,
        None,
        None,
        str(record.get("manual_feedback_status") or "none"),
        record.get("manual_feedback_type"),
        record.get("manual_feedback_at"),
        record.get("manual_feedback_source"),
        email_status,
        int(email_status == "submitted"),
        record.get("email_sent_at") if email_status == "submitted" else None,
        None,
        None,
        json.dumps(record.get("triggered_rules", []), ensure_ascii=False),
        record.get("enrichment_status"),
        record.get("enrichment_attempts"),
        record.get("last_enrichment_at"),
        record.get("created_at"),
        record.get("updated_at"),
        SCHEMA_VERSION,
        _canonical_json(record),
    )


class LongTermArchive:
    """Owns one SQLite file plus a consistent, atomically replaced snapshot."""

    def __init__(self, database_path: Path, snapshot_path: Path) -> None:
        self.database_path = Path(database_path)
        self.snapshot_path = Path(snapshot_path)

    @staticmethod
    def _connect(path: Path) -> sqlite3.Connection:
        connection = sqlite3.connect(path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 30000")
        return connection

    @staticmethod
    def _create_schema(connection: sqlite3.Connection) -> None:
        user_version = connection.execute("PRAGMA user_version").fetchone()[0]
        if user_version not in (0, SCHEMA_VERSION):
            raise RuntimeError(
                f"Unsupported SQLite schema version: {user_version}"
            )
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS archive_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS overflights (
                flight_id TEXT PRIMARY KEY,
                icao24 TEXT,
                callsign TEXT,
                registration TEXT,
                aircraft_type TEXT,
                category TEXT,
                status TEXT,
                overflight_start TEXT,
                overflight_end TEXT,
                closest_at TEXT,
                closest_distance_km REAL,
                closest_altitude_ft REAL,
                closest_speed_kts REAL,
                closest_latitude REAL,
                closest_longitude REAL,
                departure_icao TEXT,
                arrival_icao TEXT,
                route_source TEXT,
                route_confidence TEXT,
                muc_related INTEGER CHECK (muc_related IN (0, 1) OR muc_related IS NULL),
                is_overflight INTEGER CHECK (is_overflight IN (0, 1) OR is_overflight IS NULL),
                classification_reason TEXT,
                classification_rule_version TEXT,
                corridor TEXT,
                weather_observed_at TEXT,
                weather_status TEXT NOT NULL,
                weather_source_entity TEXT,
                weather_condition TEXT,
                cloud_coverage_percent REAL,
                precipitation TEXT,
                precipitation_mm REAL,
                sun_visible INTEGER CHECK (sun_visible IN (0, 1) OR sun_visible IS NULL),
                manual_feedback_status TEXT NOT NULL,
                manual_feedback_type TEXT,
                manual_feedback_at TEXT,
                manual_feedback_source TEXT,
                external_email_status TEXT NOT NULL,
                external_email_sent INTEGER NOT NULL CHECK (external_email_sent IN (0, 1)),
                external_email_submitted_at TEXT,
                external_email_policy_code TEXT,
                external_email_idempotency_key TEXT,
                triggered_rules_json TEXT NOT NULL,
                enrichment_status TEXT,
                enrichment_attempts INTEGER,
                last_enrichment_at TEXT,
                created_at TEXT,
                updated_at TEXT,
                schema_version INTEGER NOT NULL,
                legacy_json TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_overflights_closest_at
                ON overflights (closest_at);
            CREATE INDEX IF NOT EXISTS idx_overflights_route
                ON overflights (departure_icao, arrival_icao);
            CREATE INDEX IF NOT EXISTS idx_overflights_feedback
                ON overflights (manual_feedback_status, closest_at);
            CREATE INDEX IF NOT EXISTS idx_overflights_external_email
                ON overflights (external_email_status, closest_at);
            """
        )
        connection.execute(
            """
            INSERT INTO archive_metadata (key, value)
            VALUES ('schema_version', ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (str(SCHEMA_VERSION),),
        )
        connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")

    @staticmethod
    def _source_ids(records: Iterable[dict[str, Any]]) -> tuple[list[dict[str, Any]], set[str]]:
        materialized = list(records)
        ids = [str(item.get("id") or "").strip() for item in materialized]
        if any(not flight_id for flight_id in ids):
            raise ValueError("Every completed record must have a stable id")
        if len(ids) != len(set(ids)):
            raise ValueError("Completed records contain duplicate ids")
        return materialized, set(ids)

    @staticmethod
    def _integrity_check(connection: sqlite3.Connection) -> None:
        result = connection.execute("PRAGMA integrity_check").fetchone()
        if result is None or result[0] != "ok":
            raise RuntimeError(f"SQLite integrity check failed: {result!r}")

    @staticmethod
    def _existing_ids(
        connection: sqlite3.Connection,
        source_ids: set[str],
    ) -> set[str]:
        found: set[str] = set()
        ordered = sorted(source_ids)
        # Keep below SQLite's historical default parameter limit (999).
        for offset in range(0, len(ordered), 500):
            chunk = ordered[offset : offset + 500]
            placeholders = ",".join("?" for _ in chunk)
            found.update(
                row[0]
                for row in connection.execute(
                    f"SELECT flight_id FROM overflights WHERE flight_id IN ({placeholders})",
                    chunk,
                )
            )
        return found

    @staticmethod
    def _fsync_parent(path: Path) -> None:
        try:
            directory_fd = os.open(path.parent, os.O_RDONLY)
        except OSError:
            return
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)

    def ensure_schema(self) -> None:
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect(self.database_path)) as connection:
            self._create_schema(connection)
            self._integrity_check(connection)
            connection.commit()

    def import_records(self, records: Iterable[dict[str, Any]]) -> ImportReport:
        materialized, source_ids = self._source_ids(records)
        self.ensure_schema()
        with closing(self._connect(self.database_path)) as connection:
            existing_ids = self._existing_ids(connection, source_ids)
            connection.execute("BEGIN IMMEDIATE")
            try:
                connection.executemany(
                    """
                    INSERT INTO overflights (
                        flight_id, icao24, callsign, registration, aircraft_type,
                        category, status, overflight_start, overflight_end, closest_at,
                        closest_distance_km, closest_altitude_ft, closest_speed_kts,
                        closest_latitude, closest_longitude, departure_icao, arrival_icao,
                        route_source, route_confidence, muc_related, is_overflight,
                        classification_reason, classification_rule_version, corridor,
                        weather_observed_at, weather_status, weather_source_entity,
                        weather_condition, cloud_coverage_percent, precipitation,
                        precipitation_mm, sun_visible, manual_feedback_status,
                        manual_feedback_type, manual_feedback_at, manual_feedback_source,
                        external_email_status, external_email_sent,
                        external_email_submitted_at, external_email_policy_code,
                        external_email_idempotency_key, triggered_rules_json,
                        enrichment_status, enrichment_attempts, last_enrichment_at,
                        created_at, updated_at, schema_version, legacy_json
                    ) VALUES (
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                        ?, ?, ?, ?, ?, ?, ?, ?, ?
                    )
                    ON CONFLICT(flight_id) DO UPDATE SET
                        icao24=excluded.icao24,
                        callsign=excluded.callsign,
                        registration=excluded.registration,
                        aircraft_type=excluded.aircraft_type,
                        category=excluded.category,
                        status=excluded.status,
                        overflight_start=excluded.overflight_start,
                        overflight_end=excluded.overflight_end,
                        closest_at=excluded.closest_at,
                        closest_distance_km=excluded.closest_distance_km,
                        closest_altitude_ft=excluded.closest_altitude_ft,
                        closest_speed_kts=excluded.closest_speed_kts,
                        closest_latitude=excluded.closest_latitude,
                        closest_longitude=excluded.closest_longitude,
                        departure_icao=excluded.departure_icao,
                        arrival_icao=excluded.arrival_icao,
                        muc_related=excluded.muc_related,
                        classification_reason=excluded.classification_reason,
                        classification_rule_version=excluded.classification_rule_version,
                        corridor=excluded.corridor,
                        triggered_rules_json=excluded.triggered_rules_json,
                        enrichment_status=excluded.enrichment_status,
                        enrichment_attempts=excluded.enrichment_attempts,
                        last_enrichment_at=excluded.last_enrichment_at,
                        manual_feedback_status=excluded.manual_feedback_status,
                        manual_feedback_type=excluded.manual_feedback_type,
                        manual_feedback_at=excluded.manual_feedback_at,
                        manual_feedback_source=excluded.manual_feedback_source,
                        created_at=excluded.created_at,
                        updated_at=excluded.updated_at,
                        external_email_status=CASE
                            WHEN excluded.external_email_status='submitted'
                            THEN 'submitted'
                            ELSE overflights.external_email_status
                        END,
                        external_email_sent=MAX(
                            overflights.external_email_sent,
                            excluded.external_email_sent
                        ),
                        external_email_submitted_at=COALESCE(
                            excluded.external_email_submitted_at,
                            overflights.external_email_submitted_at
                        ),
                        legacy_json=excluded.legacy_json
                    """,
                    (_record_values(record) for record in materialized),
                )
                imported_ids = self._existing_ids(connection, source_ids)
                if imported_ids != source_ids:
                    raise RuntimeError("Imported SQLite id set differs from source id set")
                self._integrity_check(connection)
                connection.commit()
            except Exception:
                connection.rollback()
                raise
            inserted = len(source_ids - existing_ids)
            database_count = connection.execute(
                "SELECT COUNT(*) FROM overflights"
            ).fetchone()[0]
        return ImportReport(
            source_count=len(materialized),
            inserted_count=inserted,
            database_count=database_count,
            source_ids_verified=True,
        )

    def initialize_from_records(
        self,
        records: Iterable[dict[str, Any]],
    ) -> ImportReport:
        """Create a new archive off to the side and publish it atomically."""
        materialized, source_ids = self._source_ids(records)
        if self.database_path.exists():
            return self.import_records(materialized)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, raw_temp = tempfile.mkstemp(
            prefix=f".{self.database_path.name}.",
            suffix=".tmp",
            dir=self.database_path.parent,
        )
        os.close(descriptor)
        temp_path = Path(raw_temp)
        temp_archive = LongTermArchive(temp_path, self.snapshot_path)
        try:
            report = temp_archive.import_records(materialized)
            if report.database_count != len(source_ids):
                raise RuntimeError("New SQLite archive count differs from source")
            os.replace(temp_path, self.database_path)
            self._fsync_parent(self.database_path)
        finally:
            temp_path.unlink(missing_ok=True)
        return report

    def create_snapshot(self) -> Path:
        if not self.database_path.is_file():
            raise FileNotFoundError(self.database_path)
        self.snapshot_path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, raw_temp = tempfile.mkstemp(
            prefix=f".{self.snapshot_path.name}.",
            suffix=".tmp",
            dir=self.snapshot_path.parent,
        )
        os.close(descriptor)
        temp_path = Path(raw_temp)
        try:
            with closing(self._connect(self.database_path)) as source:
                with closing(self._connect(temp_path)) as target:
                    source.backup(target)
                    self._integrity_check(target)
            os.replace(temp_path, self.snapshot_path)
            self._fsync_parent(self.snapshot_path)
        finally:
            temp_path.unlink(missing_ok=True)
        return self.snapshot_path

    def count(self) -> int:
        with closing(self._connect(self.database_path)) as connection:
            return connection.execute("SELECT COUNT(*) FROM overflights").fetchone()[0]

    def flight_ids(self) -> set[str]:
        with closing(self._connect(self.database_path)) as connection:
            return {
                row[0]
                for row in connection.execute("SELECT flight_id FROM overflights")
            }
