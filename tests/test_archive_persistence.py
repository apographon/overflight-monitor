from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any
from unittest import mock


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
ENGINE_DIR = ENGINE_PATH.parent


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)
    spec = importlib.util.spec_from_file_location("tested_archive_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class ArchivePersistenceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="overflight-archive-")
        self.base = Path(self.temp.name)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def make_app(self, completed: list[dict[str, Any]]) -> Any:
        app = object.__new__(self.engine.OverflightMonitor)
        app.engine = self.engine
        app.runner = types.SimpleNamespace(store={"completed": completed})
        app.archive_path = self.base / "archive.storage"
        app._archive_fingerprint = self.engine.archive_fingerprint(completed)
        app.log = lambda *_args, **_kwargs: None
        return app

    def test_atomic_round_trip_preserves_archive_format(self) -> None:
        archive = self.base / "archive.storage"
        completed = [{"id": "flight-a", "status": "completed"}]

        self.engine.save_ha_storage(archive, completed)

        self.assertEqual(self.engine.load_ha_storage(archive), completed)
        raw = json.loads(archive.read_text(encoding="utf-8"))
        self.assertEqual(raw["version"], 1)
        self.assertEqual(raw["data"]["completed"], completed)
        self.assertEqual(list(self.base.glob(".archive.storage.*.tmp")), [])

    def test_replace_failure_keeps_old_archive_and_removes_temp_file(self) -> None:
        archive = self.base / "archive.storage"
        archive.write_text("old archive\n", encoding="utf-8")

        with mock.patch.object(
            self.engine.os,
            "replace",
            side_effect=OSError("simulated replace failure"),
        ):
            with self.assertRaises(OSError):
                self.engine.save_ha_storage(archive, [{"id": "new"}])

        self.assertEqual(archive.read_text(encoding="utf-8"), "old archive\n")
        self.assertEqual(list(self.base.glob(".archive.storage.*.tmp")), [])

    def test_invalid_archives_fail_instead_of_becoming_empty(self) -> None:
        invalid_payloads = (
            [],
            {},
            {"version": 2, "data": {"completed": []}},
            {"version": 1, "data": []},
            {"version": 1, "data": {}},
            {"version": 1, "data": {"completed": {}}},
            {"version": 1, "data": {"completed": ["not-an-object"]}},
        )
        for index, payload in enumerate(invalid_payloads):
            with self.subTest(payload=payload):
                archive = self.base / f"invalid-{index}.storage"
                archive.write_text(json.dumps(payload), encoding="utf-8")
                with self.assertRaises(ValueError):
                    self.engine.load_ha_storage(archive)

    def test_one_hundred_unchanged_polls_write_nothing(self) -> None:
        completed = [{"id": "flight-a", "overflight_end": self.engine.utc_now_iso()}]
        app = self.make_app(completed)

        with mock.patch.object(self.engine, "save_ha_storage") as save:
            results = [app._persist_archive() for _ in range(100)]

        self.assertEqual(results, [False] * 100)
        save.assert_not_called()

    def test_changed_archive_writes_once_then_becomes_clean(self) -> None:
        app = self.make_app([])
        app.runner.store["completed"].append(
            {"id": "flight-a", "overflight_end": self.engine.utc_now_iso()}
        )

        with mock.patch.object(self.engine, "save_ha_storage") as save:
            first = app._persist_archive()
            second = app._persist_archive()

        self.assertTrue(first)
        self.assertFalse(second)
        save.assert_called_once()

    def test_persist_never_prunes_old_completed_records(self) -> None:
        completed = [
            {
                "id": "historic-flight",
                "overflight_end": "2020-01-01T00:00:00+00:00",
            },
            {
                "id": "current-flight",
                "overflight_end": self.engine.utc_now_iso(),
            },
        ]
        app = self.make_app([])
        app.runner.store["completed"] = completed

        self.assertTrue(app._persist_archive())
        self.assertEqual(app.runner.store["completed"], completed)
        self.assertEqual(self.engine.load_ha_storage(app.archive_path), completed)

    def test_failed_write_remains_dirty_and_is_retried(self) -> None:
        app = self.make_app([])
        app.runner.store["completed"].append(
            {"id": "flight-a", "overflight_end": self.engine.utc_now_iso()}
        )

        with mock.patch.object(
            self.engine,
            "save_ha_storage",
            side_effect=OSError("disk full"),
        ) as save:
            self.assertFalse(app._persist_archive())
            self.assertFalse(app._persist_archive())

        self.assertEqual(save.call_count, 2)

    def test_existing_empty_archive_does_not_reimport_legacy_file(self) -> None:
        archive = self.base / "archive.storage"
        legacy = self.base / "overflights.txt"
        self.engine.save_ha_storage(archive, [])
        legacy.write_text(
            json.dumps(
                {
                    "active": {},
                    "candidates": {},
                    "completed": [{"id": "legacy-flight"}],
                    "pending_verification": [],
                }
            ),
            encoding="utf-8",
        )
        app = object.__new__(self.engine.OverflightMonitor)
        app.engine = self.engine
        app.archive_path = archive
        app.runner = types.SimpleNamespace(db_path=legacy)
        app.log = lambda *_args, **_kwargs: None

        completed = app._bootstrap_archive()

        self.assertEqual(completed, [])
        self.assertTrue(legacy.exists())
        self.assertFalse(legacy.with_suffix(".txt.migrated").exists())

    def test_legacy_bootstrap_copies_all_records_and_keeps_source(self) -> None:
        archive = self.base / "archive.storage"
        legacy = self.base / "overflights.txt"
        completed = [
            {
                "id": "historic-flight",
                "overflight_end": "2020-01-01T00:00:00+00:00",
            }
        ]
        legacy.write_text(
            json.dumps(
                {
                    "active": {},
                    "candidates": {},
                    "completed": completed,
                    "pending_verification": [],
                }
            ),
            encoding="utf-8",
        )
        app = object.__new__(self.engine.OverflightMonitor)
        app.engine = self.engine
        app.archive_path = archive
        app.runner = types.SimpleNamespace(db_path=legacy)
        app.log = lambda *_args, **_kwargs: None

        result = app._bootstrap_archive()

        self.assertEqual(result, completed)
        self.assertEqual(self.engine.load_ha_storage(archive), completed)
        self.assertTrue(legacy.exists())
        self.assertFalse(legacy.with_suffix(".txt.migrated").exists())

    def test_long_term_archive_requires_explicit_enablement(self) -> None:
        app = object.__new__(self.engine.OverflightMonitor)
        app.runner = types.SimpleNamespace(config={})
        app.project_dir = self.base
        app.log = lambda *_args, **_kwargs: None
        app.long_term_archive = None

        app._initialize_long_term_archive(ENGINE_DIR, [{"id": "flight-a"}])

        self.assertIsNone(app.long_term_archive)
        self.assertEqual(list(self.base.rglob("*.sqlite")), [])

    def test_enabled_long_term_archive_imports_and_snapshots(self) -> None:
        app = object.__new__(self.engine.OverflightMonitor)
        app.runner = types.SimpleNamespace(
            config={
                "long_term_storage": {
                    "enabled": True,
                    "database_path": "data/overflights.sqlite",
                    "snapshot_path": "data/backup/overflights-snapshot.sqlite",
                    "snapshot_interval_hours": 24,
                }
            }
        )
        app.project_dir = self.base
        app.log = lambda *_args, **_kwargs: None
        app.long_term_archive = None
        completed = [
            {
                "id": "flight-a",
                "closest_at": "2020-01-01T00:00:00+00:00",
                "email_sent": False,
            }
        ]

        app._initialize_long_term_archive(ENGINE_DIR, completed)

        self.assertIsNotNone(app.long_term_archive)
        self.assertEqual(app.long_term_archive.flight_ids(), {"flight-a"})
        self.assertTrue(
            (self.base / "data/backup/overflights-snapshot.sqlite").is_file()
        )


if __name__ == "__main__":
    unittest.main()
