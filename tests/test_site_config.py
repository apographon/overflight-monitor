from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ENGINE_PATH = ROOT / "appdaemon/apps/overflight_monitor/engine/overflight_monitor.py"
ENGINE_DIR = ENGINE_PATH.parent
SITE_EXAMPLE = ENGINE_DIR / "config.site.json.example"
# Non-example.com addresses so evaluate_site_config accepts the fixture
# (example.com is intentionally treated as placeholder identity).
SYNTHETIC_FOOTER = "Fixture Observer\nobserver@local.test"
STALE_FOOTER = "Legacy Name\nExample Street 1\n12345 Example Town"


def load_engine() -> Any:
    hassapi = types.ModuleType("hassapi")
    hassapi.Hass = object
    sys.modules.setdefault("hassapi", hassapi)

    spec = importlib.util.spec_from_file_location("tested_site_config_engine", ENGINE_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError("Engine module cannot be loaded")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _seed_base_and_site(engine_dir: Path, *, site: dict[str, Any] | None = None) -> None:
    (engine_dir / "config.base.json").write_text(
        (ENGINE_DIR / "config.base.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    payload = site if site is not None else _synthetic_site()
    (engine_dir / "config.site.json").write_text(
        json.dumps(payload, indent=2) + "\n",
        encoding="utf-8",
    )
    texts_src = ENGINE_DIR / "email_texts.json.example"
    (engine_dir / "email_texts.site.json").write_text(
        texts_src.read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def _synthetic_site() -> dict[str, Any]:
    return {
        "location": {
            "name": "Fixture Town",
            "latitude": 48.1752,
            "longitude": 11.7914,
        },
        "reference_airport": {
            "name": "Reference airport",
            "icao": "EDDM",
            "latitude": 48.3538,
            "longitude": 11.7861,
        },
        "email": {
            "from_name": "Fixture Observer",
            "from_email": "observer@local.test",
            "reply_to_name": "Fixture Observer",
            "reply_to_email": "observer@local.test",
            "to": ["authority@local.test"],
            "bcc": ["observer@local.test"],
            "footer": SYNTHETIC_FOOTER,
            "texts_file": "email_texts.site.json",
            "dry_run": {"enabled": True, "to": ["observer@local.test"], "bcc": []},
            "presence": {
                "mode": "always",
                "entity": "device_tracker.example_phone",
                "home_states": ["home"],
            },
            "enabled": True,
        },
    }


class SiteConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.engine = load_engine()
        if not SITE_EXAMPLE.is_file():
            raise unittest.SkipTest(f"missing {SITE_EXAMPLE}")

    def test_placeholder_location_is_detected(self) -> None:
        self.assertTrue(
            self.engine.is_placeholder_location(
                {"name": "x", "latitude": 48.0, "longitude": 11.0}
            )
        )
        self.assertFalse(
            self.engine.is_placeholder_location(
                {"name": "Fixture Town", "latitude": 48.1752, "longitude": 11.7914}
            )
        )

    def test_base_plus_synthetic_site_is_ok(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine_dir = Path(tmp)
            _seed_base_and_site(engine_dir)
            bundle = self.engine.load_config_bundle(engine_dir)
            self.assertEqual(bundle.mode, "base+site")
            status = self.engine.evaluate_site_config(
                bundle.config,
                engine_dir=engine_dir,
                config_mode=bundle.mode,
            )
            self.assertTrue(status.ok, status.detail)
            self.assertEqual(status.code, "ok")
            self.assertFalse(self.engine.is_placeholder_location(bundle.config["location"]))
            self.assertEqual(bundle.config["email"]["footer"], SYNTHETIC_FOOTER)

    def test_stale_legacy_monolith_does_not_override_site_footer(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine_dir = Path(tmp)
            _seed_base_and_site(engine_dir)
            (engine_dir / "config.json").write_text(
                json.dumps(
                    {
                        "email": {
                            "footer": STALE_FOOTER,
                            "texts_file": "email_texts.json",
                        }
                    }
                ),
                encoding="utf-8",
            )
            bundle = self.engine.load_config_bundle(
                engine_dir,
                preferred_path=engine_dir / "config.json",
            )
            self.assertEqual(bundle.mode, "base+site")
            self.assertEqual(bundle.config["email"]["footer"], SYNTHETIC_FOOTER)
            self.assertNotIn("Example Street", bundle.config["email"]["footer"])

    def test_apps_yaml_points_at_site_config(self) -> None:
        paths = [ROOT / "appdaemon" / "apps.yaml.example"]
        live = ROOT / "appdaemon" / "apps.yaml"
        if live.is_file():
            paths.append(live)
        for path in paths:
            with self.subTest(path=str(path.relative_to(ROOT))):
                text = path.read_text(encoding="utf-8")
                self.assertIn("engine/config.site.json", text)
                self.assertNotIn("engine/config.json\n", text)
                self.assertNotIn("engine/config.json\r\n", text)
                self.assertIn("/config/apps/overflight_monitor", text)
                self.assertNotIn("/config/appdaemon/apps/overflight_monitor", text)
                for behavior_key in (
                    "poll_interval:",
                    "email_kill_switch_entity:",
                    "email_dry_run_entity:",
                    "email_external_communication_entity:",
                    "email_presence_mode:",
                    "email_presence_entity:",
                    "email_presence_home_states:",
                    "paths:",
                ):
                    self.assertNotIn(behavior_key, text)

    def test_site_example_stays_placeholder(self) -> None:
        text = SITE_EXAMPLE.read_text(encoding="utf-8")
        self.assertIn("example.com", text)
        self.assertNotIn("@statera.de", text)
        site = json.loads(text)
        # Example uses 0/0 coords + example.com identity — not production-ready.
        self.assertTrue(self.engine._is_placeholder_airport(site["reference_airport"]))
        self.assertTrue(self.engine._looks_like_example_identity(site["email"]))

    def test_base_only_blocks_adsb(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            engine_dir = Path(tmp)
            base = json.loads((ENGINE_DIR / "config.base.json").read_text(encoding="utf-8"))
            (engine_dir / "config.base.json").write_text(
                json.dumps(base),
                encoding="utf-8",
            )
            bundle = self.engine.load_config_bundle(engine_dir)
            self.assertEqual(bundle.mode, "base_only")
            status = self.engine.evaluate_site_config(
                bundle.config,
                engine_dir=engine_dir,
                config_mode=bundle.mode,
            )
            self.assertFalse(status.ok)
            self.assertEqual(status.code, "missing_site")

            runner = self.engine.OverflightMonitorRunner(
                engine_dir=engine_dir,
                persist="ha",
            )
            stats = runner.poll()
            self.assertIsNotNone(runner.last_adsb_fetch)
            assert runner.last_adsb_fetch is not None
            self.assertEqual(runner.last_adsb_fetch.error_code, "site_misconfigured")
            self.assertIsInstance(stats, dict)

    def test_deep_merge_keeps_nested_site_overrides(self) -> None:
        merged = self.engine.deep_merge_config(
            {"email": {"dry_run": {"enabled": True, "to": ["a@example.com"]}, "footer": "A"}},
            {"email": {"dry_run": {"to": ["b@example.com"]}, "footer": "B"}},
        )
        self.assertEqual(merged["email"]["footer"], "B")
        self.assertEqual(merged["email"]["dry_run"]["enabled"], True)
        self.assertEqual(merged["email"]["dry_run"]["to"], ["b@example.com"])


if __name__ == "__main__":
    unittest.main()
