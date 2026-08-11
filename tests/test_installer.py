from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "appdaemon"


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class InstallerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory(prefix="overflight-installer-")
        self.base = Path(self.temp.name)
        self.source = self.base / "source"
        shutil.copytree(SOURCE, self.source)
        self.installer = self.source / "install.sh"

    def tearDown(self) -> None:
        self.temp.cleanup()

    def run_installer(
        self,
        *args: str,
        env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        run_env = os.environ.copy()
        if env:
            run_env.update(env)
        return subprocess.run(
            ["bash", str(self.installer), *args],
            check=False,
            capture_output=True,
            text=True,
            env=run_env,
        )

    def test_check_and_dry_run_do_not_create_target(self) -> None:
        for mode in ("--check", "--dry-run"):
            with self.subTest(mode=mode):
                target = self.base / mode.removeprefix("-")
                result = self.run_installer(mode, "--dest", str(target))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertFalse(target.exists())

    def test_unsafe_targets_are_rejected(self) -> None:
        for target in ("/", "relative/path"):
            with self.subTest(target=target):
                result = self.run_installer("--dest", target)
                self.assertEqual(result.returncode, 2)

    def test_dashboard_source_and_target_are_required_together(self) -> None:
        target = self.base / "config/appdaemon"
        dashboard = self.base / "dashboard.yaml"
        dashboard.write_text("title: Test\n", encoding="utf-8")
        source_only = self.run_installer(
            "--dest",
            str(target),
            "--dashboard-source",
            str(dashboard),
        )
        target_only = self.run_installer(
            "--dest",
            str(target),
            "--dashboard-target",
            str(self.base / "config/lovelace/dashboard.yaml"),
        )
        self.assertEqual(source_only.returncode, 2)
        self.assertEqual(target_only.returncode, 2)

    def test_dashboard_target_cannot_escape_config_root(self) -> None:
        target = self.base / "config/appdaemon"
        dashboard = self.base / "dashboard.yaml"
        dashboard.write_text("title: Test\nviews: []\n", encoding="utf-8")
        escaped = self.run_installer(
            "--dry-run",
            "--dest",
            str(target),
            "--dashboard-source",
            str(dashboard),
            "--dashboard-target",
            str(self.base / "config/../outside.yaml"),
        )

        self.assertEqual(escaped.returncode, 2)
        self.assertFalse(target.exists())

    def test_dashboard_target_cannot_escape_through_symlink_parent(self) -> None:
        config_root = self.base / "config"
        outside = self.base / "outside"
        config_root.mkdir()
        outside.mkdir()
        (config_root / "linked").symlink_to(outside, target_is_directory=True)
        dashboard = self.base / "dashboard.yaml"
        dashboard.write_text("title: Test\nviews: []\n", encoding="utf-8")

        escaped = self.run_installer(
            "--dry-run",
            "--dest",
            str(config_root / "appdaemon"),
            "--dashboard-source",
            str(dashboard),
            "--dashboard-target",
            str(config_root / "linked/overflight.yaml"),
        )

        self.assertEqual(escaped.returncode, 2)

    def test_missing_source_does_not_touch_target(self) -> None:
        target = self.base / "target"
        (self.source / "apps/overflight_monitor/engine/overflight_monitor.py").unlink()
        result = self.run_installer("--dest", str(target))
        self.assertEqual(result.returncode, 3)
        self.assertFalse(target.exists())

    def test_install_is_idempotent_and_preserves_local_files(self) -> None:
        target = self.base / "target"
        first = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.01",
        )
        self.assertEqual(first.returncode, 0, first.stderr)

        engine = target / "apps/overflight_monitor/engine"
        config = engine / "config.json"
        site = engine / "config.site.json"
        texts_site = engine / "email_texts.site.json"
        apps_yaml = target / "apps.yaml"

        # No silent Example → productive config seeding.
        self.assertFalse(config.exists())
        self.assertFalse(site.exists())
        self.assertFalse(texts_site.exists())
        self.assertTrue((engine / "config.base.json").is_file())
        self.assertTrue((engine / "config.site.json.example").is_file())
        self.assertTrue((engine / "email_texts.json.example").is_file())

        site.write_text('{"location": {"name": "Local", "latitude": 1.0, "longitude": 2.0}}\n', encoding="utf-8")
        texts_site.write_text('{"version": 1, "slots": {}}\n', encoding="utf-8")
        apps_yaml.write_text("---\nlocal: true\n", encoding="utf-8")
        before = (digest(site), digest(texts_site), digest(apps_yaml))

        second = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.02",
        )
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(before, (digest(site), digest(texts_site), digest(apps_yaml)))
        self.assertFalse(config.exists())
        self.assertEqual(
            (target / "apps/overflight_monitor/DEPLOYED_VERSION")
            .read_text(encoding="utf-8")
            .strip(),
            "260101.02",
        )
        self.assertTrue(
            (
                target
                / "apps/overflight_monitor/engine/long_term_storage.py"
            ).is_file()
        )
        self.assertTrue(
            (
                target
                / "apps/overflight_monitor/engine/email_audit.py"
            ).is_file()
        )
        self.assertEqual(
            digest(SOURCE / "apps/overflight_monitor/engine/email_audit.py"),
            digest(target / "apps/overflight_monitor/engine/email_audit.py"),
        )

    def test_first_install_does_not_seed_example_as_live_config(self) -> None:
        target = self.base / "target"
        result = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.03",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        engine = target / "apps/overflight_monitor/engine"
        self.assertFalse((engine / "config.json").exists())
        self.assertFalse((engine / "config.site.json").exists())
        self.assertFalse((engine / "email_texts.site.json").exists())
        self.assertIn("config.site.json fehlt", result.stderr)
        base = (engine / "config.base.json").read_text(encoding="utf-8")
        self.assertIn('"latitude": 48.0', base)
        self.assertIn('"_placeholder": true', base)

    def test_activation_failure_restores_existing_code(self) -> None:
        target = self.base / "target"
        app = target / "apps/overflight_monitor"
        engine = app / "engine"
        engine.mkdir(parents=True)
        old_files = {
            app / "overflight_monitor.py": "old wrapper\n",
            app / "__init__.py": "old init\n",
            engine / "overflight_monitor.py": "old engine\n",
            engine / "long_term_storage.py": "old long-term storage\n",
            engine / "email_audit.py": "old email audit\n",
            app / "DEPLOYED_VERSION": "260101.10\n",
            engine / "config.json": '{"local": true}\n',
            target / "apps.yaml": "---\nlocal: true\n",
        }
        for path, content in old_files.items():
            path.write_text(content, encoding="utf-8")

        result = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.11",
            env={"OVERFLIGHT_INSTALL_TEST_FAIL_AFTER": "engine"},
        )

        self.assertEqual(result.returncode, 6, result.stderr)
        for path, content in old_files.items():
            self.assertEqual(path.read_text(encoding="utf-8"), content)

    def test_failed_first_install_leaves_no_partial_target(self) -> None:
        target = self.base / "target"
        result = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.11",
            env={"OVERFLIGHT_INSTALL_TEST_FAIL_AFTER": "wrapper"},
        )
        self.assertEqual(result.returncode, 6, result.stderr)
        self.assertFalse(target.exists())

    def test_install_avoids_appledouble_reserved_tempfile_prefix(self) -> None:
        target = self.base / "target"
        fake_bin = self.base / "fake-bin"
        fake_bin.mkdir()
        real_mktemp = shutil.which("mktemp")
        if real_mktemp is None:
            self.skipTest("mktemp is unavailable")
        guarded_mktemp = fake_bin / "mktemp"
        guarded_mktemp.write_text(
            "#!/usr/bin/env bash\n"
            "for argument in \"$@\"; do\n"
            "  case \"$argument\" in\n"
            "    */.__*) exit 73 ;;\n"
            "  esac\n"
            "done\n"
            f'exec "{real_mktemp}" "$@"\n',
            encoding="utf-8",
        )
        guarded_mktemp.chmod(0o755)
        guarded_path = f"{fake_bin}{os.pathsep}{os.environ.get('PATH', '')}"

        result = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.12",
            env={"PATH": guarded_path},
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            (
                target
                / "apps/overflight_monitor/DEPLOYED_VERSION"
            ).read_text(encoding="utf-8").strip(),
            "260101.12",
        )
        self.assertEqual(
            list(target.rglob(".overflight-tmp.*")),
            [],
        )

    def test_dashboard_is_staged_and_installed_only_when_explicit(self) -> None:
        target = self.base / "config/appdaemon"
        dashboard_source = self.base / "dashboard.yaml"
        dashboard_target = self.base / "config/lovelace/overflight.yaml"
        dashboard_source.write_text(
            "title: Overflight\nviews: []\n",
            encoding="utf-8",
        )

        result = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.13",
            "--dashboard-source",
            str(dashboard_source),
            "--dashboard-target",
            str(dashboard_target),
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(
            dashboard_target.read_text(encoding="utf-8"),
            dashboard_source.read_text(encoding="utf-8"),
        )

    def test_dashboard_rollback_restores_previous_file_and_code(self) -> None:
        target = self.base / "config/appdaemon"
        first = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.10",
        )
        self.assertEqual(first.returncode, 0, first.stderr)

        wrapper = target / "apps/overflight_monitor/overflight_monitor.py"
        engine = target / "apps/overflight_monitor/engine/overflight_monitor.py"
        version = target / "apps/overflight_monitor/DEPLOYED_VERSION"
        before = (digest(wrapper), digest(engine), digest(version))

        dashboard_source = self.base / "dashboard-new.yaml"
        dashboard_target = self.base / "config/lovelace/overflight.yaml"
        dashboard_source.write_text("title: New\n", encoding="utf-8")
        dashboard_target.parent.mkdir(parents=True)
        dashboard_target.write_text("title: Old\n", encoding="utf-8")

        result = self.run_installer(
            "--dest",
            str(target),
            "--release-id",
            "260101.11",
            "--dashboard-source",
            str(dashboard_source),
            "--dashboard-target",
            str(dashboard_target),
            env={"OVERFLIGHT_INSTALL_TEST_FAIL_AFTER": "dashboard"},
        )

        self.assertEqual(result.returncode, 6, result.stderr)
        self.assertEqual(dashboard_target.read_text(encoding="utf-8"), "title: Old\n")
        self.assertEqual(before, (digest(wrapper), digest(engine), digest(version)))

    def test_release_id_rejects_legacy_slug(self) -> None:
        result = self.run_installer(
            "--check",
            "--dest",
            str(self.base / "target"),
            "--release-id",
            "2026-08-04-report-labels",
        )
        self.assertEqual(result.returncode, 2)
        self.assertIn("YYMMDD.NN", result.stderr)

    def test_release_id_rejects_malformed(self) -> None:
        for bad in ("260804.1", "260804.001", "abc", "26-08-04.01"):
            with self.subTest(release_id=bad):
                result = self.run_installer(
                    "--check",
                    "--dest",
                    str(self.base / "target"),
                    "--release-id",
                    bad,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("YYMMDD.NN", result.stderr)

    def test_release_id_accepts_yymmdd_nn(self) -> None:
        result = self.run_installer(
            "--check",
            "--dest",
            str(self.base / "target"),
            "--release-id",
            "260804.06",
        )
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
