"""
Overflight Monitor AppDaemon app – 24/7 Überflug-Monitor für Home Assistant.

Lädt die Engine aus apps/overflight_monitor/engine/overflight_monitor.py (siehe appdaemon/install.sh).

Persistenz (Home Assistant):
- Abgeschlossene Überflüge landen im HA-Recorder (`sensor.<prefix>_flight` + Event)
  und dauerhaft in `/homeassistant/.storage/{storage_basename}`.
- Statistik/Korridor beziehen sich auf den lokalen Kalendertag (Europe/Berlin).
"""

from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Any

import hassapi as hass


def json_dumps_stable(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _load_engine_module(engine_dir: Path) -> Any:
    engine_path = engine_dir / "overflight_monitor.py"
    if not engine_path.is_file():
        raise FileNotFoundError(f"Overflight Monitor engine nicht gefunden: {engine_path}")
    spec = importlib.util.spec_from_file_location("overflight_monitor_engine", engine_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Overflight Monitor engine konnte nicht geladen werden: {engine_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_long_term_storage_module(engine_dir: Path) -> Any:
    module_path = engine_dir / "long_term_storage.py"
    if not module_path.is_file():
        raise FileNotFoundError(
            f"Long-term storage module nicht gefunden: {module_path}"
        )
    spec = importlib.util.spec_from_file_location(
        "overflight_monitor_long_term_storage",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(
            f"Long-term storage module konnte nicht geladen werden: {module_path}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_email_audit_module(engine_dir: Path) -> Any:
    module_path = engine_dir / "email_audit.py"
    if not module_path.is_file():
        raise FileNotFoundError(f"Mail-Audit-Modul nicht gefunden: {module_path}")
    spec = importlib.util.spec_from_file_location(
        "overflight_monitor_email_audit",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Mail-Audit-Modul konnte nicht geladen werden: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_imap_sent_module(engine_dir: Path) -> Any:
    module_path = engine_dir / "imap_sent.py"
    if not module_path.is_file():
        raise FileNotFoundError(f"IMAP-Sent-Modul nicht gefunden: {module_path}")
    spec = importlib.util.spec_from_file_location(
        "overflight_monitor_imap_sent",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"IMAP-Sent-Modul konnte nicht geladen werden: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_imap_inbox_receipts_module(engine_dir: Path) -> Any:
    module_path = engine_dir / "imap_inbox_receipts.py"
    if not module_path.is_file():
        raise FileNotFoundError(
            f"IMAP-Inbox-Receipts-Modul nicht gefunden: {module_path}"
        )
    spec = importlib.util.spec_from_file_location(
        "overflight_monitor_imap_inbox_receipts",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(
            f"IMAP-Inbox-Receipts-Modul konnte nicht geladen werden: {module_path}"
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_smtp_send_module(engine_dir: Path) -> Any:
    module_path = engine_dir / "smtp_send.py"
    if not module_path.is_file():
        raise FileNotFoundError(f"SMTP-Send-Modul nicht gefunden: {module_path}")
    spec = importlib.util.spec_from_file_location(
        "overflight_monitor_smtp_send",
        module_path,
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"SMTP-Send-Modul konnte nicht geladen werden: {module_path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _find_engine_dir(app_dir: Path) -> Path:
    candidates = [
        app_dir / "engine",
        app_dir.parent.parent.parent / "engine",
    ]
    for candidate in candidates:
        if (candidate / "overflight_monitor.py").is_file():
            return candidate
    raise FileNotFoundError(
        "Overflight Monitor engine not found. Bitte appdaemon/install.sh auf Home Assistant ausführen."
    )


class OverflightMonitor(hass.Hass):
    # Fixed slots so the Lovelace map card can list stable entity IDs.
    MAP_SLOTS = 16

    def initialize(self) -> None:
        # Avoid assigning self.app_dir — AppDaemon 4.5+ exposes that as a read-only property.
        print(f"OVERFLIGHT_INIT {__file__}", flush=True)
        self.install_dir = Path(
            self.args.get("app_dir", str(Path(__file__).resolve().parent))
        )
        self.project_dir = Path(self.args.get("project_dir", str(self.install_dir)))
        engine_dir = _find_engine_dir(self.install_dir)
        self.engine = _load_engine_module(engine_dir)
        self.log(
            f"Source: {__file__} | install_dir={self.install_dir} | project_dir={self.project_dir} | engine_dir={engine_dir}"
        )

        # Path only anchors engine_dir; loader prefers base+site over legacy monolith.
        config_path = Path(self.args.get("config", str(engine_dir / "config.site.json")))
        config_overrides: dict[str, Any] = {}

        opensky_id = self.args.get("opensky_client_id", "").strip()
        opensky_secret = self.args.get("opensky_client_secret", "").strip()
        if opensky_id and opensky_secret:
            config_overrides["opensky"] = {
                "client_id": opensky_id,
                "client_secret": opensky_secret,
            }

        poll_override = self.args.get("poll_interval")
        if poll_override is not None:
            config_overrides.setdefault("detection", {})["poll_interval_seconds"] = int(poll_override)

        if self.args.get("paths"):
            config_overrides["paths"] = dict(self.args["paths"])

        email_overrides: dict[str, Any] = {}
        kill_switch_entity = str(
            self.args.get("email_kill_switch_entity") or ""
        ).strip()
        if kill_switch_entity:
            email_overrides["kill_switch_entity"] = kill_switch_entity
        external_communication_entity = str(
            self.args.get("email_external_communication_entity") or ""
        ).strip()
        if external_communication_entity:
            email_overrides[
                "external_communication_entity"
            ] = external_communication_entity
        dry_run_entity = str(
            self.args.get("email_dry_run_entity")
            or self.args.get("email_internal_communication_entity")
            or ""
        ).strip()
        presence_mode = str(self.args.get("email_presence_mode") or "").strip()
        presence_entity = str(self.args.get("email_presence_entity") or "").strip()
        presence_home_states = self.args.get("email_presence_home_states")
        if presence_mode or presence_entity or presence_home_states is not None:
            presence_cfg: dict[str, Any] = {}
            if presence_mode:
                presence_cfg["mode"] = presence_mode
            if presence_entity:
                presence_cfg["entity"] = presence_entity
            if presence_home_states is not None:
                presence_cfg["home_states"] = presence_home_states
            email_overrides["presence"] = presence_cfg
        if dry_run_entity:
            email_overrides["internal_communication_entity"] = dry_run_entity
            email_overrides["dry_run_entity"] = dry_run_entity
        if email_overrides:
            config_overrides.setdefault("email", {}).update(email_overrides)

        self.engine.configure_sinks(
            log_fn=self._log_engine,
            alert_fn=self._on_alert,
            state_fn=self.get_state,
            project_dir=self.project_dir,
        )

        self.runner = self.engine.OverflightMonitorRunner(
            config_path,
            engine_dir=engine_dir,
            project_dir=self.project_dir,
            config_overrides=config_overrides or None,
            persist="ha",
        )
        site = self.runner.site_status
        self.log(
            f"Site-Config: mode={self.runner.config_mode} status={site.code} "
            f"location={site.location_name!r} "
            f"lat={site.latitude} lon={site.longitude} "
            f"texts={site.texts_file!r}"
        )
        if not site.ok:
            self.log(
                f"Site-Config gesperrt ({site.code}): {site.detail} — ADS-B bleibt aus",
                level="ERROR",
            )
        if dry_run_entity:
            email_cfg = self.runner.config.setdefault("email", {})
            email_cfg["internal_communication_entity"] = dry_run_entity
            email_cfg["dry_run_entity"] = dry_run_entity
            dry_run_cfg = email_cfg.get("dry_run")
            if not isinstance(dry_run_cfg, dict):
                dry_run_cfg = {}
                email_cfg["dry_run"] = dry_run_cfg
            dry_run_cfg["entity"] = dry_run_entity
            internal_cfg = email_cfg.get("internal")
            if not isinstance(internal_cfg, dict):
                internal_cfg = {}
                email_cfg["internal"] = internal_cfg
            internal_cfg["entity"] = dry_run_entity
            # Keep internal recipient list from legacy dry_run.to when present.
            if dry_run_cfg.get("to") and not internal_cfg.get("to"):
                internal_cfg["to"] = dry_run_cfg.get("to")

        # No fallback to the push service: complaint mail must be explicit.
        self.email_notify_service = str(
            self.args.get("email_notify_service") or ""
        ).strip()
        # Legacy SMTP notify action that accepts email addresses in `target`
        # (needed for external recipients). Service slug comes from the HA SMTP
        # External SMTP notify entity (override in apps.yaml; no personal default).
        self.email_external_notify_service = str(
            self.args.get("email_external_notify_service")
            or "notify.overflight_monitor_external"
        ).strip()
        self._configure_smtp_send_from_args()
        self._configure_imap_sent_from_args()
        self._configure_imap_receipt_cleanup_from_args()
        self.email_trigger_entity = (
            self.args.get("email_trigger_entity")
            or "input_button.overflight_monitor_hat_gestort"
        ).strip()
        self.entity_prefix = self.args.get("entity_prefix", "sensor.overflight_monitor").rstrip(".")
        self.display_name = (self.args.get("display_name") or "Overflight Monitor").strip()
        self.app_slug = (self.args.get("app_slug") or "").strip() or self._slug_from_entity_prefix(self.entity_prefix)
        self.storage_basename = (self.args.get("storage_basename") or "").strip() or f"{self.app_slug}_overflights"
        raw_slots = self.args.get("map_slots", self.MAP_SLOTS)
        try:
            slots = int(raw_slots)
        except (TypeError, ValueError):
            slots = self.MAP_SLOTS
        # 0 / negative accidentally disables the map — fall back to default.
        self.map_slots = slots if slots > 0 else self.MAP_SLOTS
        self._map_slot_for_icao: dict[str, int] = {}
        self._icao_for_slot: dict[int, str] = {}
        self.archive_path = self._resolve_archive_path()
        self._archived_ids: set[str] = set()
        self.long_term_archive: Any = None
        self._long_term_snapshot_interval_seconds = 24 * 60 * 60
        self._last_long_term_snapshot_monotonic = 0.0
        # In-memory debounce for button double-fires before archive persists.
        self._manual_trigger_lock_flight_id: str | None = None
        self._manual_trigger_lock_until = None
        self._published_states: dict[str, tuple[str, str]] = {}
        self.email_audit = self._init_email_audit(engine_dir)

        completed = self._bootstrap_archive()
        self._archive_fingerprint = self.engine.archive_fingerprint(completed)
        self.runner.load_completed(completed)
        suppressed = self.engine.suppress_pending_emails(self.runner.store)
        if suppressed:
            self.log(
                f"Auto-Mail: {suppressed} historische offene Mail-Schuld unterdrückt "
                "(kein Nachversand alter Flüge)"
            )
            self._persist_archive()
        self._archived_ids = {str(item.get("id")) for item in completed if item.get("id")}
        self._initialize_long_term_archive(engine_dir, completed)

        poll_seconds = int(
            poll_override or self.runner.config["detection"]["poll_interval_seconds"]
        )

        self.log(
            f"{self.display_name} gestartet – Poll alle {poll_seconds}s, Persistenz HA "
            f"({self.archive_path}, {len(completed)} Flüge), "
            f"E-Mail-Notify: {self.email_notify_service or 'deaktiviert'}, "
            f"SMTP-Direkt: {'an' if (self.smtp_cfg or {}).get('enabled') else 'aus'}, "
            f"IMAP-Sent: {'an' if (self.imap_sent_cfg or {}).get('enabled') else 'aus'}, "
            f"IMAP-Receipt-Cleanup: {'an' if (self.imap_receipt_cfg or {}).get('enabled') else 'aus'}, "
            f"Mail-Button: {self.email_trigger_entity or 'deaktiviert'}, "
            f"Map-Slots: {self.map_slots}, "
            f"Args: {sorted(self.args.keys())}"
        )
        self.log(
            "Mail args: "
            f"email_notify_service={self.args.get('email_notify_service')!r}, "
            f"email_presence_mode={self.args.get('email_presence_mode')!r}, "
            f"email_kill_switch_entity={self.args.get('email_kill_switch_entity')!r}"
        )

        try:
            self._ensure_map_slots()
            self._publish_deployed_version()
            self._publish_site_status()
            self._run_email_preflight()
            self._publish_email_ops()
            self._ensure_last_feedback()
            if self.email_trigger_entity:
                self._register_email_trigger_listener()
            self._register_email_channel_listeners()
            self.run_every(self.poll, "now", poll_seconds)
            self.poll({})
            if (self.imap_receipt_cfg or {}).get("enabled"):
                interval = int(self.imap_receipt_cfg.get("interval_seconds") or 300)
                # Poll-gestützter Cleanup (zuverlässiger als separater Scheduler).
                self._last_receipt_cleanup_monotonic = time.monotonic() - float(interval)
        except Exception as exc:  # noqa: BLE001
            self.log(f"{self.display_name} initialize failed: {exc}", level="ERROR")
            try:
                self.runner.error_log.write(traceback.format_exc())
            except Exception:  # noqa: BLE001
                pass
            raise

    @staticmethod
    def _slug_from_entity_prefix(prefix: str) -> str:
        if "." in prefix:
            return prefix.split(".", 1)[1]
        return prefix.replace("-", "_")

    def _tracker_dev_id(self, slot: int) -> str:
        return f"{self.app_slug}_{slot:02d}"

    def _event_name(self, kind: str) -> str:
        return f"{self.app_slug}_{kind}"

    def _tracker_active_attr(self) -> str:
        return f"{self.app_slug}_active"

    def _last_run_entity(self) -> str:
        return f"{self.entity_prefix}_last_run"

    def _zone_home_distance_km(self) -> float | None:
        """Distance from configured observer to Home Assistant zone.home, if available."""
        status = self.runner.site_status
        if status.latitude is None or status.longitude is None:
            return None
        try:
            home_lat = self.get_state("zone.home", attribute="latitude")
            home_lon = self.get_state("zone.home", attribute="longitude")
            if home_lat is None or home_lon is None:
                attrs = self.get_state("zone.home", attribute="all")
                if isinstance(attrs, dict):
                    nested = attrs.get("attributes") if isinstance(attrs.get("attributes"), dict) else attrs
                    home_lat = nested.get("latitude")
                    home_lon = nested.get("longitude")
            home_lat_f = float(home_lat)
            home_lon_f = float(home_lon)
        except (TypeError, ValueError, AttributeError, Exception):  # noqa: BLE001
            return None
        return round(
            self.engine.haversine_km(
                status.latitude,
                status.longitude,
                home_lat_f,
                home_lon_f,
            ),
            3,
        )

    def _publish_site_status(self) -> None:
        """Publish observer / site-config readiness for the dashboard."""
        status = self.runner.site_status
        distance_km = self._zone_home_distance_km()
        self.set_state(
            f"{self.entity_prefix}_site",
            state="ok" if status.ok else status.code,
            attributes={
                "friendly_name": f"{self.display_name} Standort",
                "icon": "mdi:map-marker-check" if status.ok else "mdi:map-marker-alert",
                "ok": status.ok,
                "code": status.code,
                "detail": status.detail,
                "issues": list(status.issues),
                "config_mode": status.config_mode or self.runner.config_mode,
                "location_name": status.location_name,
                "latitude": status.latitude,
                "longitude": status.longitude,
                "reference_airport": status.reference_airport,
                "texts_file": status.texts_file,
                "distance_to_zone_home_km": distance_km,
            },
        )

    def _publish_email_log(self) -> None:
        """Compat wrapper — compact mail ops projection (no raw log tails)."""
        self._publish_email_ops()

    def _init_email_audit(self, engine_dir: Path) -> Any:
        """Create JSONL audit store and register legacy emails.log fingerprint."""
        audit_mod = _load_email_audit_module(engine_dir)
        paths = self.runner.config.get("paths") or {}
        raw = paths.get("email_audit") or "data/email-audit"
        audit_path = Path(str(raw))
        if not audit_path.is_absolute():
            audit_path = self.project_dir / audit_path
        store = audit_mod.EmailAuditStore(audit_path)
        try:
            fingerprint = store.register_legacy_log(self.runner.email_log)
            self.log(
                "Mail-Audit: Legacy emails.log registriert "
                f"(exists={fingerprint.get('exists')} "
                f"bytes={fingerprint.get('size_bytes')} "
                f"lines={fingerprint.get('line_count')} "
                f"sha256={(fingerprint.get('sha256') or '-')[:12]})"
            )
        except Exception as exc:  # noqa: BLE001
            self.log(f"Mail-Audit: Legacy-Registrierung fehlgeschlagen: {exc}", level="WARNING")
            store.set_problem("audit_write_failed")
        try:
            store.scan_jsonl_integrity()
            recovered = store.recover_on_start()
            if recovered:
                self.log(
                    f"Mail-Audit: {len(recovered)} submitting→unknown nach Neustart",
                    level="WARNING",
                )
        except Exception as exc:  # noqa: BLE001
            self.log(f"Mail-Audit: Start-Recovery fehlgeschlagen: {exc}", level="WARNING")
            try:
                store.set_problem("audit_write_failed")
            except Exception:  # noqa: BLE001
                pass
        self._email_audit_mod = audit_mod
        return store

    def _set_state_if_changed(
        self,
        entity_id: str,
        state: str,
        attributes: dict[str, Any] | None = None,
    ) -> bool:
        """Publish only when normalized state/attributes actually change."""
        if not hasattr(self, "_published_states") or self._published_states is None:
            self._published_states = {}
        attrs = dict(attributes or {})
        # Stable JSON for comparison; drop volatile keys that must never force updates.
        attrs.pop("updated_at", None)
        attrs.pop("checked_at", None)
        fingerprint = json_dumps_stable({"state": str(state), "attributes": attrs})
        previous = self._published_states.get(entity_id)
        if previous == fingerprint:
            return False
        try:
            self.set_state(entity_id, state=str(state), attributes=attrs)
        except Exception:  # noqa: BLE001
            # Unit tests may construct the app without a full Hass set_state.
            return False
        self._published_states[entity_id] = fingerprint
        return True

    def _publish_email_ops(self) -> None:
        """Publish compact Guard / last result / pending / problem / email_log."""
        try:
            self._publish_email_guard()
        except Exception:  # noqa: BLE001
            pass
        audit = getattr(self, "email_audit", None)
        if audit is None:
            return
        try:
            projection = audit.ha_projection()
        except Exception as exc:  # noqa: BLE001
            self.log(f"Mail-HA-Projektion fehlgeschlagen: {exc}", level="WARNING")
            return

        prefix = getattr(self, "entity_prefix", "sensor.overflight_monitor")
        slug = getattr(self, "app_slug", None) or self._slug_from_entity_prefix(prefix)
        display = getattr(self, "display_name", "Overflight Monitor")

        log_proj = projection["email_log"]
        log_attrs = dict(log_proj["attributes"])
        log_attrs["friendly_name"] = f"{display} E-Mail-Protokoll"
        self._set_state_if_changed(
            f"{prefix}_email_log",
            str(log_proj["state"]),
            log_attrs,
        )

        last = projection["last_result"]
        last_attrs = dict(last["attributes"])
        last_attrs["friendly_name"] = f"{display} E-Mail letzter Ausgang"
        self._set_state_if_changed(
            f"{prefix}_email_last_result",
            str(last["state"]),
            last_attrs,
        )

        pending = projection["pending"]
        pending_attrs = dict(pending["attributes"])
        pending_attrs["friendly_name"] = f"{display} E-Mail wartend"
        self._set_state_if_changed(
            f"{prefix}_email_pending",
            str(pending["state"]),
            pending_attrs,
        )

        problem = projection["problem"]
        problem_attrs = dict(problem["attributes"])
        problem_attrs["friendly_name"] = f"{display} E-Mail Problem"
        problem_attrs["device_class"] = "problem"
        self._set_state_if_changed(
            f"binary_sensor.{slug}_email_problem",
            str(problem["state"]),
            problem_attrs,
        )

    def _run_email_preflight(self) -> None:
        """Validate mail config/templates/audit writability without sending."""
        issues: list[str] = []
        email_cfg = self.runner.config.get("email") or {}
        if email_cfg.get("enabled") is not True:
            issues.append("email_disabled")
        if not self.email_notify_service:
            issues.append("internal_notify_missing")
        smtp_ok = bool((getattr(self, "smtp_cfg", None) or {}).get("enabled"))
        if not smtp_ok and not self.email_external_notify_service:
            issues.append("external_transport_missing")
        try:
            texts = self.engine.load_email_texts(self.runner.config)
            if not texts:
                issues.append("templates_missing")
        except Exception:  # noqa: BLE001
            # load_email_texts may not exist under that name — fall back.
            try:
                templates = self.engine._email_templates(self.runner.config)
                if not templates:
                    issues.append("templates_missing")
            except Exception:  # noqa: BLE001
                issues.append("templates_invalid")
        audit = getattr(self, "email_audit", None)
        if audit is None:
            issues.append("audit_unavailable")
        else:
            try:
                probe = audit.root / ".write_probe"
                probe.write_text("ok\n", encoding="utf-8")
                probe.unlink(missing_ok=True)
            except OSError:
                issues.append("audit_not_writable")
                try:
                    audit.set_problem("audit_write_failed")
                except Exception:  # noqa: BLE001
                    pass
        if issues:
            self.log(f"Mail-Preflight: {', '.join(issues)}", level="WARNING")
            if audit is not None and "audit_not_writable" not in issues:
                # Config issues are terminal for ops visibility, but do not block detection.
                try:
                    audit.set_problem(issues[0])
                except Exception:  # noqa: BLE001
                    pass
        else:
            self.log("Mail-Preflight: ok")

    def _publish_email_guard(self) -> None:
        """Publish current mail-policy health without changing persisted data."""
        decision = self.engine.evaluate_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        internal_decision = self.engine.evaluate_internal_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        external_decision = self.engine.evaluate_external_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        email_cfg = self.runner.config.get("email", {})
        internal_cfg = (
            email_cfg.get("internal")
            if isinstance(email_cfg.get("internal"), dict)
            else email_cfg.get("dry_run") if isinstance(email_cfg.get("dry_run"), dict) else {}
        )
        internal_entity = str(
            email_cfg.get("internal_communication_entity")
            or (internal_cfg or {}).get("entity")
            or email_cfg.get("dry_run_entity")
            or ""
        ).strip()
        internal_helper_state = "not_configured"
        if internal_entity:
            try:
                internal_helper_state = str(self.get_state(internal_entity) or "unavailable")
            except Exception:  # noqa: BLE001
                internal_helper_state = "unavailable"
        external_entity = str(email_cfg.get("external_communication_entity") or "").strip()
        external_helper_state = "not_configured"
        if external_entity:
            try:
                external_helper_state = str(self.get_state(external_entity) or "unavailable")
            except Exception:  # noqa: BLE001
                external_helper_state = "unavailable"

        # Extern = Behördenmail; Intern = BCC/Protokoll (auch allein als Test).
        if decision.allowed and external_decision.external_allowed and internal_decision.internal_allowed:
            delivery_mode = "both"
        elif decision.allowed and external_decision.external_allowed:
            delivery_mode = "external"
        elif decision.allowed and internal_decision.internal_allowed:
            delivery_mode = "internal"
        else:
            delivery_mode = "none"

        guard_state = (
            "armed"
            if decision.allowed
            and (
                external_decision.external_allowed
                or internal_decision.internal_allowed
            )
            else "blocked"
        )
        guard_attrs = {
            "friendly_name": f"{self.display_name} E-Mail-Schutz",
            "icon": "mdi:email-lock",
            "policy_code": decision.code,
            "terminal": decision.terminal,
            "kill_switch_entity": email_cfg.get("kill_switch_entity"),
            "email_enabled": email_cfg.get("enabled") is True,
            "notify_configured": bool(self.email_notify_service),
            "internal_policy_code": internal_decision.code,
            "internal_policy_detail": internal_decision.detail,
            "internal_allowed": internal_decision.internal_allowed,
            "internal_helper_entity": internal_entity or None,
            "internal_helper_state": internal_helper_state,
            "external_policy_code": external_decision.code,
            "external_policy_detail": external_decision.detail,
            "external_allowed": external_decision.external_allowed,
            "external_helper_entity": external_entity or None,
            "external_helper_state": external_helper_state,
            "delivery_mode": delivery_mode,
            "protocol_copy_enabled": bool(
                decision.allowed and internal_decision.internal_allowed
            ),
            # Legacy attribute names for older dashboard cards.
            "dry_run_helper_entity": internal_entity or None,
            "dry_run_helper_state": internal_helper_state,
            "dry_run_effective": internal_decision.internal_allowed,
            "dry_run_detail": internal_decision.code,
            "dry_run_config_enabled": False,
        }
        self._set_state_if_changed(
            f"{self.entity_prefix}_email_guard",
            guard_state,
            guard_attrs,
        )

    def _publish_deployed_version(self) -> None:
        """Publish ``DEPLOYED_VERSION`` (format ``YYMMDD.NN``, e.g. ``260804.01``)."""
        version_path = None
        for candidate in (
            self.install_dir / "DEPLOYED_VERSION",
            self.project_dir / "DEPLOYED_VERSION",
        ):
            if candidate.is_file():
                version_path = candidate
                break
        version = "unknown"
        if version_path is not None:
            try:
                version = version_path.read_text(encoding="utf-8").strip() or "unknown"
            except Exception as exc:  # noqa: BLE001
                self.log(f"DEPLOYED_VERSION konnte nicht gelesen werden: {exc}", level="WARNING")
        self.set_state(
            f"{self.entity_prefix}_version",
            state=version,
            attributes={
                "friendly_name": f"{self.display_name} Version",
                "icon": "mdi:tag",
                "version_source": "DEPLOYED_VERSION",
                "version_scheme": "YYMMDD.NN",
                "version_path": str(version_path) if version_path is not None else None,
                "app_dir": str(self.install_dir),
                "project_dir": str(self.project_dir),
                "checked_at": self.engine.utc_now_iso(),
            },
        )

    def _overflight_selection_key(self, item: dict[str, Any]) -> tuple[float, float, float]:
        return self.engine.manual_overflight_selection_key(item)

    def _manual_email_overflight(self) -> dict[str, Any] | None:
        """Pick a flight for button feedback+mail; only within the 15-minute window.

        Dashboard button is „Letzten Alarm melden“ → prefer that alert when still
        inside the window. Otherwise prefer rule hits over random nearby traffic.
        """
        max_age = float(self.engine.MANUAL_TRIGGER_MAX_AGE_MINUTES)
        now = self.engine.utc_now()

        last_alert = self._latest_alert_overflight()
        if last_alert is not None and self.engine.overflight_within_manual_window(
            last_alert, now=now, max_age_minutes=max_age
        ):
            return last_alert

        candidates: list[dict[str, Any]] = []
        for item in self.runner.active_overflights():
            if self.engine.overflight_within_manual_window(
                item, now=now, max_age_minutes=max_age
            ):
                candidates.append(item)
        for item in self.runner.store.get("completed", []):
            if self.engine.overflight_within_manual_window(
                item, now=now, max_age_minutes=max_age
            ):
                candidates.append(item)
        return self.engine.pick_manual_feedback_overflight(candidates)

    def _register_email_trigger_listener(self) -> None:
        trigger_domain = self.email_trigger_entity.split(".", 1)[0]
        if trigger_domain in {"input_button", "button"}:
            self.listen_event(self._on_email_trigger_event, "call_service")
            self.log(f"Mail-Button lauscht auf call_service für {self.email_trigger_entity}")
            return
        self.listen_state(self._on_email_trigger_state, self.email_trigger_entity)
        self.log(f"Mail-Button lauscht auf state changes für {self.email_trigger_entity}")

    def _email_channel_entities(self) -> list[str]:
        """Master + Intern + Extern helpers that gate outbound auto-mail."""
        email_cfg = self.runner.config.get("email")
        if not isinstance(email_cfg, dict):
            return []
        entities: list[str] = []
        for key in (
            "kill_switch_entity",
            "internal_communication_entity",
            "external_communication_entity",
        ):
            entity_id = str(email_cfg.get(key) or "").strip()
            if entity_id and entity_id not in entities:
                entities.append(entity_id)
        return entities

    @staticmethod
    def _entity_is_on(raw: Any) -> bool:
        return str(raw or "").strip().lower() in {"on", "true", "1"}

    def _register_email_channel_listeners(self) -> None:
        """On re-enable of a mail gate, drop backlog — do not flood history."""
        for entity_id in self._email_channel_entities():
            self.listen_state(self._on_email_channel_state, entity_id)
            self.log(f"Mail-Kanal lauscht auf Re-Enable für {entity_id}")

    def _suppress_email_backlog(self, *, reason: str, origin: str) -> int:
        suppressed = self.engine.suppress_pending_emails(
            self.runner.store,
            reason=reason,
        )
        if suppressed:
            self._persist_archive()
            self.log(
                f"{origin}: {suppressed} offene Auto-Mail(s) verworfen "
                "(kein Backlog-Nachversand)"
            )
        return suppressed

    def _on_email_channel_state(self, entity, attribute, old, new, **kwargs) -> None:
        # Ignore startup (old is None) — initialize already suppressed history.
        if old is None or old == new:
            return
        if not self._entity_is_on(new) or self._entity_is_on(old):
            return
        self._suppress_email_backlog(
            reason="suppressed_before_channel_on",
            origin=f"Mail-Kanal {entity} an",
        )

    def _entity_id_matches_trigger(self, entity_id: Any) -> bool:
        if isinstance(entity_id, str):
            return entity_id == self.email_trigger_entity
        if isinstance(entity_id, list):
            return self.email_trigger_entity in entity_id
        return False

    def _attach_slot_email_pick(
        self,
        overflight: dict[str, Any],
        *,
        enforce_quota: bool,
        enforce_sampling: bool,
        force_refresh: bool = False,
        enforce_disposition: bool | None = None,
    ) -> str | None:
        """Select slot text; return block reason or None when send may proceed."""
        if force_refresh:
            # Manual tests must never reuse a sticky archive pick from an older
            # text generation (subject/body templates change over time).
            overflight.pop("email_pick", None)
        elif isinstance(overflight.get("email_pick"), dict):
            return None
        if not self.engine._email_slots(self.runner.config):
            return None
        store = self.runner.store
        # Temporarily neutralize sampling when not enforced.
        config = self.runner.config
        sampling_backup = None
        if not enforce_sampling:
            email_cfg = config.setdefault("email", {})
            sampling_backup = email_cfg.get("sampling")
            email_cfg["sampling"] = {
                **(sampling_backup if isinstance(sampling_backup, dict) else {}),
                "probability": 1.0,
            }
        if enforce_disposition is None:
            enforce_disposition = enforce_quota
        try:
            decision = self.engine.prepare_slot_email(
                config,
                store,
                overflight,
                state_getter=self.get_state,
                enforce_disposition=enforce_disposition,
            )
        finally:
            if not enforce_sampling:
                email_cfg = config.setdefault("email", {})
                if sampling_backup is None:
                    email_cfg.pop("sampling", None)
                else:
                    email_cfg["sampling"] = sampling_backup

        if decision.action == "defer":
            return decision.reason
        if decision.action == "skip" and decision.reason != "slots_disabled":
            return decision.reason
        if decision.action == "send" and decision.reason in {
            "selected",
            "always_low",
            "always_rule",
        }:
            self.engine.apply_email_pick(overflight, decision)
        elif decision.action == "send":
            self.engine.apply_email_pick(overflight, decision)
        return None

    def _consume_email_pick(self, overflight: dict[str, Any]) -> None:
        """Keep slot metadata, drop sticky subject/body templates before persist."""
        pick = overflight.pop("email_pick", None)
        if not isinstance(pick, dict):
            return
        if pick.get("slot_id"):
            overflight["email_slot_id"] = pick["slot_id"]
        if pick.get("tone"):
            overflight["email_tone"] = pick["tone"]
        if pick.get("template_id"):
            overflight["email_template_id"] = pick["template_id"]
        if pick.get("altitude_tier"):
            overflight["email_altitude_tier"] = pick["altitude_tier"]
        if pick.get("disposition") or pick.get("altitude_tier"):
            overflight["email_disposition"] = pick.get("disposition") or pick.get(
                "altitude_tier"
            )

    def _send_email_for_overflight(self, overflight: dict[str, Any], *, origin: str) -> bool:
        """Master + independent internal/external channels (0–2 notify calls)."""
        decision = self.engine.evaluate_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        if not decision.allowed:
            self.log(
                f"{origin}: Mailversand blockiert ({decision.code})",
                level="WARNING",
            )
            return False

        pick_block = self._attach_slot_email_pick(
            overflight,
            enforce_quota=origin == "Auto-Mail",
            enforce_sampling=origin == "Auto-Mail",
            force_refresh=origin == "Mail-Button",
            # Button must never be blocked by rule never / sample hour quota.
            enforce_disposition=origin == "Auto-Mail",
        )
        if pick_block:
            self.log(
                f"{origin}: Mailversand blockiert ({pick_block})",
                level="WARNING",
            )
            overflight.pop("email_pick", None)
            return False

        # Re-check master immediately before channel evaluation.
        decision = self.engine.evaluate_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        if not decision.allowed:
            self.log(
                f"{origin}: Mailversand vor Serviceaufruf blockiert ({decision.code})",
                level="WARNING",
            )
            return False

        internal_decision = self.engine.evaluate_internal_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        external_decision = self.engine.evaluate_external_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        # Dual-read for external (same race protection as before).
        if external_decision.external_allowed:
            second_external = self.engine.evaluate_external_email_policy(
                self.runner.config,
                state_getter=self.get_state,
            )
            if not second_external.external_allowed:
                external_decision = second_external

        # Extern = Behördenmail; Intern = BCC/Protokoll (allein = Test an dich).
        if not external_decision.external_allowed and not internal_decision.internal_allowed:
            self.log(
                f"{origin}: Mailversand blockiert (kein Kanal aktiv: "
                f"internal={internal_decision.code}, external={external_decision.code})",
                level="WARNING",
            )
            return False

        rules = self.engine.evaluate_rules(self.runner.config, overflight)
        if external_decision.external_allowed:
            ok = self._dispatch_email_channel(
                overflight,
                rules=rules,
                origin=origin,
                channel="external",
                include_protocol_copy=internal_decision.internal_allowed,
            )
            if not ok:
                self.log(
                    f"{origin}: Mailversand fehlgeschlagen (Extern nicht zugestellt)",
                    level="ERROR",
                )
                return False
        else:
            ok = self._dispatch_email_channel(
                overflight,
                rules=rules,
                origin=origin,
                channel="internal",
            )
            if not ok:
                self.log(
                    f"{origin}: Mailversand fehlgeschlagen (Intern/Test nicht zugestellt)",
                    level="ERROR",
                )
                return False

        if origin == "Mail-Button":
            self._consume_email_pick(overflight)
            try:
                self._persist_archive()
            except Exception as exc:  # noqa: BLE001
                self.log(
                    f"{origin}: Archiv nach Mail-Pick-Cleanup nicht geschrieben: {exc}",
                    level="WARNING",
                )
        return True

    def _configure_smtp_send_from_args(self) -> None:
        """Optional direct SMTP for external authority mail (preferred over HA notify)."""
        enabled_raw = self.args.get("email_smtp_enabled")
        if isinstance(enabled_raw, str):
            enabled = enabled_raw.strip().lower() in {"1", "true", "yes", "on"}
        else:
            enabled = bool(enabled_raw)

        host = str(
            self.args.get("email_smtp_host")
            or self.args.get("email_imap_host")
            or ""
        ).strip()
        user = str(
            self.args.get("email_smtp_user")
            or self.args.get("email_smtp_username")
            or self.args.get("email_imap_user")
            or self.args.get("email_imap_username")
            or ""
        ).strip()
        password = str(
            self.args.get("email_smtp_password")
            or self.args.get("email_imap_password")
            or ""
        )
        encryption = str(self.args.get("email_smtp_encryption") or "starttls").strip().lower()
        try:
            port = int(self.args.get("email_smtp_port") or 587)
        except (TypeError, ValueError):
            port = 587
        try:
            timeout_seconds = float(self.args.get("email_smtp_timeout_seconds") or 30)
        except (TypeError, ValueError):
            timeout_seconds = 30.0

        complete = bool(host and user and password)
        self.smtp_cfg: dict[str, Any] = {
            "enabled": bool(enabled and complete),
            "host": host,
            "port": port,
            "username": user,
            "password": password,
            "encryption": encryption if encryption in {"starttls", "tls", "none"} else "starttls",
            "timeout_seconds": timeout_seconds,
        }
        if enabled and not self.smtp_cfg["enabled"]:
            self.log(
                "SMTP-Direkt konfiguriert als an, aber Host/User/Passwort unvollständig — "
                "fällt auf HA-Notify zurück",
                level="WARNING",
            )

    def _configure_imap_sent_from_args(self) -> None:
        """Optional IMAP APPEND of externally submitted mail into Sent."""
        enabled_raw = self.args.get("email_imap_sent_enabled")
        if isinstance(enabled_raw, str):
            enabled = enabled_raw.strip().lower() in {"1", "true", "yes", "on"}
        else:
            enabled = bool(enabled_raw)
        host = str(self.args.get("email_imap_host") or "").strip()
        user = str(
            self.args.get("email_imap_user")
            or self.args.get("email_imap_username")
            or ""
        ).strip()
        password = str(self.args.get("email_imap_password") or "")
        folder = str(self.args.get("email_imap_folder") or "Sent").strip() or "Sent"
        try:
            port = int(self.args.get("email_imap_port") or 993)
        except (TypeError, ValueError):
            port = 993
        try:
            timeout_seconds = float(self.args.get("email_imap_timeout_seconds") or 30)
        except (TypeError, ValueError):
            timeout_seconds = 30.0
        self.imap_sent_cfg: dict[str, Any] = {
            "enabled": bool(enabled and host and user and password),
            "host": host,
            "port": port,
            "username": user,
            "password": password,
            "folder": folder,
            "timeout_seconds": timeout_seconds,
        }
        if enabled and not self.imap_sent_cfg["enabled"]:
            self.log(
                "IMAP-Sent konfiguriert als an, aber Host/User/Passwort unvollständig — Append bleibt aus",
                level="WARNING",
            )

    def _configure_imap_receipt_cleanup_from_args(self) -> None:
        """Optional scheduled INBOX cleanup for DFS receipt confirmations."""
        enabled_raw = self.args.get("email_imap_receipt_cleanup_enabled")
        if isinstance(enabled_raw, str):
            enabled = enabled_raw.strip().lower() in {"1", "true", "yes", "on"}
        else:
            enabled = bool(enabled_raw)
        host = str(self.args.get("email_imap_host") or "").strip()
        user = str(
            self.args.get("email_imap_user")
            or self.args.get("email_imap_username")
            or ""
        ).strip()
        password = str(self.args.get("email_imap_password") or "")
        try:
            port = int(self.args.get("email_imap_port") or 993)
        except (TypeError, ValueError):
            port = 993
        try:
            timeout_seconds = float(self.args.get("email_imap_timeout_seconds") or 30)
        except (TypeError, ValueError):
            timeout_seconds = 30.0
        try:
            interval_seconds = int(
                self.args.get("email_imap_receipt_cleanup_interval_seconds") or 300
            )
        except (TypeError, ValueError):
            interval_seconds = 300
        try:
            match_hours = float(self.args.get("email_imap_receipt_match_hours") or 168)
        except (TypeError, ValueError):
            match_hours = 168.0
        inbox_folder = str(
            self.args.get("email_imap_receipt_inbox_folder") or "INBOX"
        ).strip() or "INBOX"
        trash_folder = str(self.args.get("email_imap_trash_folder") or "").strip()
        log_raw = str(
            self.args.get("email_imap_receipt_log")
            or "data/dfs-receipts.jsonl"
        ).strip()
        complete = bool(host and user and password)
        self.imap_receipt_cfg: dict[str, Any] = {
            "enabled": bool(enabled and complete),
            "interval_seconds": max(300, interval_seconds),
            "imap": {
                "enabled": True,
                "host": host,
                "port": port,
                "username": user,
                "password": password,
                "timeout_seconds": timeout_seconds,
            },
            "inbox_folder": inbox_folder,
            "trash_folder": trash_folder,
            "match_hours": match_hours,
            "log_path": log_raw,
        }
        if enabled and not self.imap_receipt_cfg["enabled"]:
            self.log(
                "IMAP-Receipt-Cleanup konfiguriert als an, aber Host/User/Passwort "
                "unvollständig — bleibt aus",
                level="WARNING",
            )

    def _resolve_receipt_log_path(self) -> Path:
        raw = str((self.imap_receipt_cfg or {}).get("log_path") or "data/dfs-receipts.jsonl")
        path = Path(raw)
        if not path.is_absolute():
            path = self.project_dir / path
        return path

    def _maybe_run_imap_receipt_cleanup(self) -> None:
        """Run receipt cleanup on the live poll loop (interval from apps.yaml)."""
        cfg = getattr(self, "imap_receipt_cfg", None)
        if not isinstance(cfg, dict) or not cfg.get("enabled"):
            return
        try:
            interval = float(cfg.get("interval_seconds") or 300)
        except (TypeError, ValueError):
            interval = 300.0
        now = time.monotonic()
        last = float(getattr(self, "_last_receipt_cleanup_monotonic", 0.0) or 0.0)
        if now - last < interval:
            return
        self._last_receipt_cleanup_monotonic = now
        self._run_imap_receipt_cleanup({})

    def _run_imap_receipt_cleanup(self, _kwargs: dict[str, Any] | None = None) -> None:
        """Search INBOX for DFS receipts, log heuristic matches, move to trash."""
        cfg = getattr(self, "imap_receipt_cfg", None)
        if not isinstance(cfg, dict) or not cfg.get("enabled"):
            return
        try:
            engine_dir = _find_engine_dir(self.install_dir)
            receipts_mod = getattr(self, "_imap_inbox_receipts_mod", None)
            if receipts_mod is None:
                receipts_mod = _load_imap_inbox_receipts_module(engine_dir)
                self._imap_inbox_receipts_mod = receipts_mod
            audit_jobs: dict[str, dict[str, Any]] = {}
            audit = getattr(self, "email_audit", None)
            if audit is not None and hasattr(audit, "jobs"):
                audit_jobs = audit.jobs()
            result = receipts_mod.process_inbox_receipts(
                imap_cfg=dict(cfg.get("imap") or {}),
                receipt_cfg={
                    "inbox_folder": cfg.get("inbox_folder"),
                    "trash_folder": cfg.get("trash_folder"),
                    "match_hours": cfg.get("match_hours"),
                },
                audit_jobs=audit_jobs,
                log_path=self._resolve_receipt_log_path(),
            )
            moved = int(result.get("moved") or 0)
            candidates = int(result.get("candidates") or 0)
            if moved:
                self.log(
                    f"IMAP-Receipt-Cleanup: {moved} DFS-Eingangsbestätigung(en) "
                    f"aus INBOX → {result.get('trash_folder')}"
                )
                for item in result.get("processed") or []:
                    match = item.get("match") if isinstance(item.get("match"), dict) else None
                    if match and match.get("mail_job_id"):
                        self.log(
                            "IMAP-Receipt-Cleanup: heuristische Zuordnung "
                            f"{match.get('mail_job_id')} "
                            f"(Δ {match.get('delta_seconds')}s, "
                            f"callsign={match.get('callsign') or '-'})"
                        )
            elif candidates:
                self.log(
                    f"IMAP-Receipt-Cleanup: {candidates} DFS-Absender-Kandidat(en), "
                    "keine Eingangsbestätigung im Betreff"
                )
        except Exception as exc:  # noqa: BLE001
            self.log(f"IMAP-Receipt-Cleanup fehlgeschlagen: {exc}", level="WARNING")
            try:
                self.runner.error_log.write(
                    f"imap_receipt_cleanup_failed:{type(exc).__name__}:{exc}"
                )
            except Exception:  # noqa: BLE001
                pass

    def _append_external_mail_to_sent(
        self,
        *,
        message: dict[str, Any],
        to_addrs: list[str],
        subject: str,
        body: str,
    ) -> str:
        """Best-effort Sent-folder archive; never fails the SMTP handoff."""
        cfg = getattr(self, "imap_sent_cfg", None)
        if not isinstance(cfg, dict) or not cfg.get("enabled"):
            return "sent_append=skipped"
        try:
            engine_dir = _find_engine_dir(self.install_dir)
            imap_mod = getattr(self, "_imap_sent_mod", None)
            if imap_mod is None:
                imap_mod = _load_imap_sent_module(engine_dir)
                self._imap_sent_mod = imap_mod
            folder = imap_mod.append_external_mail_to_sent(
                imap_cfg=cfg,
                from_header=str(message.get("from") or ""),
                to_addrs=list(to_addrs),
                subject=subject,
                body=body,
                reply_to=str(message.get("reply_to") or "") or None,
            )
            self.log(f"IMAP-Sent Append ok → {folder} ({len(to_addrs)} Empfänger)")
            return "sent_append=ok"
        except Exception as exc:  # noqa: BLE001
            self.log(f"IMAP-Sent Append fehlgeschlagen: {exc}", level="WARNING")
            try:
                self.runner.error_log.write(f"imap_sent_append_failed:{type(exc).__name__}")
            except Exception:  # noqa: BLE001
                pass
            return f"sent_append=failed:{type(exc).__name__}"

    def _call_internal_notify(self, *, subject: str, body: str) -> str:
        """Deliver via the configured internal notify service; return notify path."""
        notify_ref = self.email_notify_service
        if not notify_ref:
            raise RuntimeError("email_notify_service missing")
        parts = notify_ref.split(".", 1)
        if len(parts) != 2:
            raise RuntimeError(f"invalid notify: {notify_ref}")
        if notify_ref.startswith("notify.") and self.entity_exists(notify_ref):
            self.call_service(
                "notify/send_message",
                entity_id=notify_ref,
                title=subject,
                message=body,
            )
            return f"notify.send_message:{notify_ref}"
        self.call_service(
            f"{parts[0]}/{parts[1]}",
            title=subject,
            message=body,
        )
        return notify_ref

    def _send_external_protocol_copy(
        self,
        *,
        origin: str,
        subject: str,
        body: str,
        to_addrs: list[str],
        bcc_addrs: list[str],
    ) -> str:
        """HA SMTP has no real BCC — archive external mail via internal notify."""
        if not bcc_addrs:
            return ""
        protocol_subject = f"[Protokoll Extern] {subject}".strip()
        protocol_body = (
            "Protokollkopie der externen Beschwerde-Mail\n"
            f"An: {', '.join(to_addrs)}\n"
            f"BCC-Ziel (Archiv): {', '.join(bcc_addrs)}\n"
            "\n"
            f"{body}"
        )
        path = self._call_internal_notify(subject=protocol_subject, body=protocol_body)
        self.log(
            f"{origin}: Protokollkopie Extern via {path} → {', '.join(bcc_addrs)}"
        )
        return path

    def _send_internal_only_copy(
        self,
        *,
        origin: str,
        subject: str,
        body: str,
        to_addrs: list[str],
        bcc_addrs: list[str],
    ) -> str:
        """Test/protocol mail to self when Extern is off and Intern is on."""
        protocol_subject = f"Nur Intern: {subject}".strip()
        protocol_body = (
            "Interner Testversand (Extern aus) — Protokollkopie der Beschwerde-Mail\n"
            f"Würde extern an: {', '.join(to_addrs) if to_addrs else '—'}\n"
            f"BCC-Ziel (Archiv): {', '.join(bcc_addrs) if bcc_addrs else '—'}\n"
            "\n"
            f"{body}"
        )
        path = self._call_internal_notify(subject=protocol_subject, body=protocol_body)
        self.log(f"{origin}: Intern-Test (Nur Intern) via {path}")
        return path

    def _dispatch_email_channel(
        self,
        overflight: dict[str, Any],
        *,
        rules: list[str],
        origin: str,
        channel: str,
        include_protocol_copy: bool = False,
    ) -> bool:
        """Send external and/or internal protocol mail with durable audit transitions."""
        audit = self._require_email_audit()
        audit_mod = getattr(self, "_email_audit_mod", None)
        if audit is None or audit_mod is None:
            self.log(
                f"{origin}: Mailversand fail-closed (Audit nicht verfügbar)",
                level="ERROR",
            )
            return False
        if getattr(audit, "external_send_blocked", False):
            self.log(
                f"{origin}: Mailversand fail-closed (jobs.json unsicher / nicht rekonstruiert)",
                level="ERROR",
            )
            try:
                audit.set_problem("jobs_materialization_corrupt")
            except Exception:  # noqa: BLE001
                pass
            self._publish_email_ops()
            return False

        origin_key = "manual" if "Button" in origin or "button" in origin.lower() else "auto"
        flight_id = str(overflight.get("id") or overflight.get("icao24") or "unknown")
        feedback_count = overflight.get("manual_feedback_count")
        callsign = (overflight.get("callsign") or overflight.get("icao24") or "?").strip()

        # Map UI channel names onto audit channels.
        if channel == "internal":
            audit_channel = "internal_test"
            recipient_roles = [audit_mod.RECIPIENT_ROLE_INTERNAL_ARCHIVE]
        else:
            audit_channel = "external"
            recipient_roles = [audit_mod.RECIPIENT_ROLE_AUTHORITY]

        job_id = audit_mod.mail_job_id(
            flight_id,
            origin=origin_key,  # type: ignore[arg-type]
            channel=audit_channel,  # type: ignore[arg-type]
            feedback_count=int(feedback_count) if feedback_count else None,
        )
        existing = audit.get_job(job_id)
        if existing and existing.get("status") in {
            "submitted",
            "partial",
            "unknown",
            "failed_terminal",
        }:
            # Already handed off, unclear, or exhausted — never blind-retry external.
            if existing.get("status") == "partial" and include_protocol_copy:
                return self._retry_internal_protocol_only(
                    overflight,
                    origin=origin,
                    rules=rules,
                    flight_id=flight_id,
                    origin_key=origin_key,
                    feedback_count=feedback_count,
                    callsign=callsign,
                )
            self.log(
                f"{origin}: Job {job_id} bereits {existing.get('status')} — kein erneuter Extern-Versand"
            )
            if existing.get("status") == "failed_terminal":
                self.engine.mark_email_processed(
                    overflight,
                    status="failed_terminal",
                    sent=True,
                )
                overflight["email_error_code"] = str(
                    existing.get("result_code") or "retry_exhausted"
                )
                overflight.pop("email_next_retry_at", None)
                return False
            return existing.get("status") in {"submitted", "partial"}

        attempt = int((existing or {}).get("attempt") or 0) + 1
        notify_path = ""
        status = "error"
        detail = ""
        message: dict[str, Any] = {}
        msg_hash = None
        external_submitted = False
        protocol_ok = None

        try:
            build_channel = "external" if channel == "internal" else channel
            message = self.engine.build_email_message(
                self.runner.config,
                overflight,
                rules,
                channel=build_channel,  # type: ignore[arg-type]
            )
            subject = str(message.get("subject") or "").strip()
            body = str(message.get("body") or "").strip()
            msg_hash = audit_mod.message_sha256(subject, body)
            to_addrs = self.engine._normalize_email_addresses(message.get("to"))
            bcc_addrs = self.engine._normalize_email_addresses(message.get("bcc"))

            try:
                audit.append_event(
                    mail_job_id=job_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel=audit_channel,  # type: ignore[arg-type]
                    from_status=(existing or {}).get("status"),
                    to_status="prepared",
                    result_code="message_prepared",
                    attempt=attempt,
                    feedback_count=int(feedback_count) if feedback_count else None,
                    message_sha256_value=msg_hash,
                    template_id=message.get("template_id"),
                    slot_id=message.get("slot_id"),
                    tone=message.get("tone"),
                    recipient_roles=recipient_roles,
                    extra={"callsign": callsign},
                )
            except Exception as audit_exc:  # noqa: BLE001
                self.log(
                    f"{origin}: Audit prepared fehlgeschlagen — fail-closed: {audit_exc}",
                    level="ERROR",
                )
                try:
                    audit.set_problem("audit_write_failed")
                except Exception:  # noqa: BLE001
                    pass
                self._publish_email_ops()
                return False

            if channel == "internal":
                if not subject and not body:
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel=audit_channel,  # type: ignore[arg-type]
                        from_status="prepared",
                        to_status="failed_terminal",
                        result_code="template_invalid",
                        attempt=attempt,
                        message_sha256_value=msg_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("template_invalid")
                    self.engine.mark_email_processed(
                        overflight, status="failed_terminal", sent=True
                    )
                    overflight["email_error_code"] = "template_invalid"
                    return False
            elif channel == "external":
                if not to_addrs:
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel=audit_channel,  # type: ignore[arg-type]
                        from_status="prepared",
                        to_status="failed_terminal",
                        result_code="recipient_missing",
                        attempt=attempt,
                        message_sha256_value=msg_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("recipient_missing")
                    self.engine.mark_email_processed(
                        overflight, status="failed_terminal", sent=True
                    )
                    overflight["email_error_code"] = "recipient_missing"
                    return False
                ext_ref = self.email_external_notify_service or "notify.overflight_monitor_external"
                smtp_ready = bool((getattr(self, "smtp_cfg", None) or {}).get("enabled"))
                if not smtp_ready and len(ext_ref.split(".", 1)) != 2:
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel=audit_channel,  # type: ignore[arg-type]
                        from_status="prepared",
                        to_status="failed_terminal",
                        result_code="notify_unavailable",
                        attempt=attempt,
                        message_sha256_value=msg_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("notify_unavailable")
                    self.engine.mark_email_processed(
                        overflight, status="failed_terminal", sent=True
                    )
                    overflight["email_error_code"] = "notify_unavailable"
                    return False
            else:
                audit.append_event(
                    mail_job_id=job_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel=audit_channel,  # type: ignore[arg-type]
                    from_status="prepared",
                    to_status="failed_terminal",
                    result_code="notify_unavailable",
                    attempt=attempt,
                    message_sha256_value=msg_hash,
                    extra={"callsign": callsign},
                )
                self.engine.mark_email_processed(
                    overflight, status="failed_terminal", sent=True
                )
                return False

            try:
                audit.append_event(
                    mail_job_id=job_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel=audit_channel,  # type: ignore[arg-type]
                    from_status="prepared",
                    to_status="submitting",
                    result_code="notify_call_started",
                    attempt=attempt,
                    message_sha256_value=msg_hash,
                    template_id=message.get("template_id"),
                    slot_id=message.get("slot_id"),
                    tone=message.get("tone"),
                    recipient_roles=recipient_roles,
                    extra={"callsign": callsign},
                )
            except Exception as audit_exc:  # noqa: BLE001
                self.log(
                    f"{origin}: Audit submitting fehlgeschlagen — fail-closed: {audit_exc}",
                    level="ERROR",
                )
                audit.set_problem("audit_write_failed")
                self._publish_email_ops()
                return False

            if channel == "internal":
                notify_path = self._send_internal_only_copy(
                    origin=origin,
                    subject=subject,
                    body=body,
                    to_addrs=to_addrs,
                    bcc_addrs=bcc_addrs,
                )
                detail = "internal_only=ok"
                status = "ok"
            else:
                # Outbox must exist BEFORE HA notify when a protocol copy will
                # follow — otherwise a later outbox I/O failure leaves partial
                # without a reproducible payload (endless outbox_missing polls).
                need_outbox = bool(include_protocol_copy and bcc_addrs)
                if need_outbox:
                    try:
                        audit.save_outbox(
                            job_id,
                            subject=subject,
                            body=body,
                            to_addrs=to_addrs,
                            bcc_addrs=bcc_addrs,
                            message_sha256_value=str(msg_hash or ""),
                            template_id=message.get("template_id"),
                            slot_id=message.get("slot_id"),
                            tone=message.get("tone"),
                        )
                    except Exception as outbox_exc:  # noqa: BLE001
                        self.log(
                            f"{origin}: Outbox-Schreiben vor Extern fehlgeschlagen "
                            f"— fail-closed: {outbox_exc}",
                            level="ERROR",
                        )
                        # Same retry contract as notify_failed: never call external
                        # notify without a durable outbox; backoff on the flight.
                        try:
                            if attempt >= audit_mod.MAX_RETRY_ATTEMPTS:
                                audit.append_event(
                                    mail_job_id=job_id,
                                    flight_id=flight_id,
                                    origin=origin_key,  # type: ignore[arg-type]
                                    channel=audit_channel,  # type: ignore[arg-type]
                                    from_status="submitting",
                                    to_status="failed_terminal",
                                    result_code="outbox_write_retry_exhausted",
                                    attempt=attempt,
                                    message_sha256_value=msg_hash,
                                    extra={"callsign": callsign},
                                )
                                audit.set_problem("outbox_write_retry_exhausted")
                                overflight.pop("email_next_retry_at", None)
                                self.engine.mark_email_processed(
                                    overflight, status="failed_terminal", sent=True
                                )
                                overflight["email_error_code"] = (
                                    "outbox_write_retry_exhausted"
                                )
                            else:
                                retry_at = audit_mod.next_retry_iso(attempt)
                                audit.append_event(
                                    mail_job_id=job_id,
                                    flight_id=flight_id,
                                    origin=origin_key,  # type: ignore[arg-type]
                                    channel=audit_channel,  # type: ignore[arg-type]
                                    from_status="submitting",
                                    to_status="failed_retryable",
                                    result_code="outbox_write_failed",
                                    attempt=attempt,
                                    next_retry_at=retry_at,
                                    message_sha256_value=msg_hash,
                                    extra={"callsign": callsign},
                                )
                                audit.set_problem(
                                    "outbox_write_failed", retry_at=retry_at
                                )
                                overflight["email_next_retry_at"] = retry_at
                                overflight["email_attempt"] = attempt
                                overflight["email_last_attempt_at"] = (
                                    self.engine.utc_now_iso()
                                )
                        except Exception:  # noqa: BLE001
                            try:
                                audit.set_problem("outbox_write_failed")
                            except Exception:  # noqa: BLE001
                                pass
                        self._publish_email_ops()
                        return False

                ext_ref = self.email_external_notify_service or "notify.overflight_monitor_external"
                smtp_cfg = getattr(self, "smtp_cfg", None) or {}
                if smtp_cfg.get("enabled"):
                    # Prefer direct SMTP: HA notify.entity schemas type `target` as
                    # an entity dict and reject address lists (websocket validation).
                    engine_dir = _find_engine_dir(self.install_dir)
                    smtp_mod = getattr(self, "_smtp_send_mod", None)
                    if smtp_mod is None:
                        smtp_mod = _load_smtp_send_module(engine_dir)
                        self._smtp_send_mod = smtp_mod
                    notify_path = smtp_mod.send_email_smtp(
                        smtp_cfg=smtp_cfg,
                        from_header=str(message.get("from") or ""),
                        to_addrs=list(to_addrs),
                        subject=subject,
                        body=body,
                        reply_to=str(message.get("reply_to") or "") or None,
                    )
                else:
                    # Legacy fallback: AppDaemon kwargs become HA service data.
                    # `target` must be top-level — nesting under data= is ignored.
                    ext_parts = ext_ref.split(".", 1)
                    self.call_service(
                        f"{ext_parts[0]}/{ext_parts[1]}",
                        title=subject,
                        message=body,
                        target=list(to_addrs),
                    )
                    notify_path = f"{ext_ref}:target={len(to_addrs)}"
                external_submitted = True
                sent_append_detail = self._append_external_mail_to_sent(
                    message=message,
                    to_addrs=to_addrs,
                    subject=subject,
                    body=body,
                )
                # Keep/refresh outbox after successful handoff (also when no BCC).
                if not need_outbox:
                    try:
                        audit.save_outbox(
                            job_id,
                            subject=subject,
                            body=body,
                            to_addrs=to_addrs,
                            bcc_addrs=bcc_addrs,
                            message_sha256_value=str(msg_hash or ""),
                            template_id=message.get("template_id"),
                            slot_id=message.get("slot_id"),
                            tone=message.get("tone"),
                        )
                    except Exception:  # noqa: BLE001
                        # Protocol not required — do not fail the external handoff.
                        pass
                if include_protocol_copy and bcc_addrs:
                    protocol_ok = self._dispatch_protocol_copy_job(
                        overflight,
                        origin=origin,
                        origin_key=origin_key,
                        flight_id=flight_id,
                        feedback_count=feedback_count,
                        callsign=callsign,
                        subject=subject,
                        body=body,
                        to_addrs=to_addrs,
                        bcc_addrs=bcc_addrs,
                        parent_hash=msg_hash,
                        template_id=message.get("template_id"),
                        slot_id=message.get("slot_id"),
                        tone=message.get("tone"),
                    )
                    detail = (
                        "protocol_copy=ok" if protocol_ok else "protocol_copy_failed"
                    )
                    if protocol_ok:
                        notify_path = f"{notify_path}+protocol"
                        try:
                            audit.clear_outbox(job_id)
                        except Exception:  # noqa: BLE001
                            pass
                elif include_protocol_copy and not bcc_addrs:
                    detail = "protocol_copy_skipped:no_bcc"
                    protocol_ok = None
                    try:
                        audit.clear_outbox(job_id)
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    detail = "protocol_copy_skipped:internal_off"
                    protocol_ok = None
                    try:
                        audit.clear_outbox(job_id)
                    except Exception:  # noqa: BLE001
                        pass
                if sent_append_detail:
                    detail = f"{detail};{sent_append_detail}"
                status = "ok"
        except Exception as exc:  # noqa: BLE001
            detail = f"{type(exc).__name__}:{exc}"
            # Before HA accepted the notify: template/config → terminal;
            # after submitting started: transport → retryable.
            if external_submitted:
                status = "notify_failed"
            else:
                current = audit.get_job(job_id) or {}
                if current.get("status") == "submitting":
                    status = "notify_failed"
                else:
                    status = "template_failed"
            self.log(
                f"{origin}: {channel} Notify fehlgeschlagen: {exc}",
                level="ERROR",
            )
            try:
                self.runner.error_log.write(f"mail_notify_failed:{channel}:{exc}")
            except Exception:  # noqa: BLE001
                pass

        # Persist outcome in audit (and legacy emails.log append-only).
        try:
            if status == "ok":
                to_status = "partial" if external_submitted and protocol_ok is False else "submitted"
                result_code = (
                    "protocol_copy_failed"
                    if to_status == "partial"
                    else "notify_submitted"
                )
                audit.append_event(
                    mail_job_id=job_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel=audit_channel,  # type: ignore[arg-type]
                    from_status="submitting",
                    to_status=to_status,
                    result_code=result_code,
                    attempt=attempt,
                    message_sha256_value=msg_hash,
                    template_id=message.get("template_id"),
                    slot_id=message.get("slot_id"),
                    tone=message.get("tone"),
                    recipient_roles=recipient_roles,
                    extra={"callsign": callsign},
                )
                if to_status == "partial":
                    audit.set_problem("protocol_copy_failed")
                    protocol_job_id = audit_mod.mail_job_id(
                        flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel="internal_protocol",
                        feedback_count=int(feedback_count) if feedback_count else None,
                    )
                    protocol_job = audit.get_job(protocol_job_id) or {}
                    retry_at = protocol_job.get("next_retry_at") or audit_mod.next_retry_iso(
                        int(protocol_job.get("attempt") or 1)
                    )
                    overflight["email_next_retry_at"] = retry_at
                    overflight["email_attempt"] = attempt
                else:
                    audit.clear_problem_if_codes(
                        {"notify_unavailable", "recipient_missing", "template_invalid"}
                    )
                    overflight.pop("email_next_retry_at", None)
                    overflight["email_attempt"] = attempt
            elif status == "template_failed":
                from_status = (existing or {}).get("status") or "prepared"
                audit.append_event(
                    mail_job_id=job_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel=audit_channel,  # type: ignore[arg-type]
                    from_status=from_status,
                    to_status="failed_terminal",
                    result_code="template_invalid",
                    attempt=attempt,
                    message_sha256_value=msg_hash,
                    extra={"callsign": callsign},
                )
                audit.set_problem("template_invalid")
                self.engine.mark_email_processed(
                    overflight, status="failed_terminal", sent=True
                )
                overflight["email_error_code"] = "template_invalid"
                overflight.pop("email_next_retry_at", None)
            elif status == "notify_failed":
                if attempt >= audit_mod.MAX_RETRY_ATTEMPTS:
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel=audit_channel,  # type: ignore[arg-type]
                        from_status="submitting",
                        to_status="failed_terminal",
                        result_code="retry_exhausted",
                        attempt=attempt,
                        message_sha256_value=msg_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("retry_exhausted")
                    overflight.pop("email_next_retry_at", None)
                    self.engine.mark_email_processed(
                        overflight, status="failed_terminal", sent=True
                    )
                    overflight["email_error_code"] = "retry_exhausted"
                else:
                    retry_at = audit_mod.next_retry_iso(attempt)
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel=audit_channel,  # type: ignore[arg-type]
                        from_status="submitting",
                        to_status="failed_retryable",
                        result_code="notify_unavailable",
                        attempt=attempt,
                        next_retry_at=retry_at,
                        message_sha256_value=msg_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("notify_unavailable", retry_at=retry_at)
                    overflight["email_next_retry_at"] = retry_at
                    overflight["email_attempt"] = attempt
                    overflight["email_last_attempt_at"] = self.engine.utc_now_iso()
            else:
                # Terminal config / message errors already audited above.
                pass
        except Exception as audit_exc:  # noqa: BLE001
            # External already accepted by HA → unknown, never blind-retry.
            self.log(
                f"{origin}: Audit nach Notify fehlgeschlagen: {audit_exc}",
                level="ERROR",
            )
            try:
                if external_submitted or status == "ok":
                    audit.set_problem("submit_outcome_unknown")
                else:
                    audit.set_problem("audit_write_failed")
            except Exception:  # noqa: BLE001
                pass
            if external_submitted or status == "ok":
                # Treat as unknown acceptance — do not report failure that would retry.
                status = "ok"

        try:
            self.engine.append_email_log(
                self.runner.email_log,
                origin=origin,
                channel=channel,
                status=status,
                overflight=overflight,
                message=message or {"subject": "", "to": [], "bcc": []},
                notify_path=notify_path,
                detail=detail,
            )
        except Exception as log_exc:  # noqa: BLE001
            self.log(f"{origin}: emails.log Schreibfehler: {log_exc}", level="WARNING")
            if status == "ok":
                try:
                    audit.set_problem("audit_write_failed")
                except Exception:  # noqa: BLE001
                    pass

        self._publish_email_ops()

        if status != "ok":
            return False

        slot_meta = (
            f"slot={message.get('slot_id') or '-'} "
            f"tone={message.get('tone') or '-'} "
            f"template={message.get('template_id') or '-'}"
        )
        log_subject = (
            f"Nur Intern: {message.get('subject')}"
            if channel == "internal"
            else message.get("subject")
        )
        self.log(
            f"{origin}: E-Mail ({channel}) für {callsign} "
            f"({', '.join(rules) if rules else 'ohne Regel'}, "
            f"{slot_meta}, subject={log_subject!r}, notify={notify_path})"
        )
        return True

    def _require_email_audit(self) -> Any | None:
        audit = getattr(self, "email_audit", None)
        if audit is not None:
            return audit
        # Unit tests construct the app via ``__new__`` — provide ephemeral audit.
        try:
            engine_dir = Path(self.engine.__file__).resolve().parent  # type: ignore[attr-defined]
        except Exception:  # noqa: BLE001
            return None
        try:
            audit_mod = _load_email_audit_module(engine_dir)
            root = Path(tempfile.mkdtemp(prefix="overflight-email-audit-"))
            self.email_audit = audit_mod.EmailAuditStore(root)
            self._email_audit_mod = audit_mod
            if not hasattr(self, "_published_states"):
                self._published_states = {}
            return self.email_audit
        except Exception as exc:  # noqa: BLE001
            self.log(f"Mail-Audit ephemeral init failed: {exc}", level="ERROR")
            return None

    def _dispatch_protocol_copy_job(
        self,
        overflight: dict[str, Any],
        *,
        origin: str,
        origin_key: str,
        flight_id: str,
        feedback_count: Any,
        callsign: str,
        subject: str,
        body: str,
        to_addrs: list[str],
        bcc_addrs: list[str],
        parent_hash: str | None,
        template_id: Any,
        slot_id: Any,
        tone: Any,
    ) -> bool:
        """Separate internal_protocol attempt; never triggers a second external send."""
        audit = self._require_email_audit()
        audit_mod = getattr(self, "_email_audit_mod", None)
        if audit is None or audit_mod is None:
            return False
        job_id = audit_mod.mail_job_id(
            flight_id,
            origin=origin_key,  # type: ignore[arg-type]
            channel="internal_protocol",
            feedback_count=int(feedback_count) if feedback_count else None,
        )
        existing = audit.get_job(job_id)
        if existing and existing.get("status") == "submitted":
            return True
        if existing and existing.get("status") == "failed_terminal":
            return False
        retry_at = (existing or {}).get("next_retry_at")
        if retry_at:
            try:
                if time.time() < self.engine.parse_iso(str(retry_at)).timestamp():
                    overflight["email_next_retry_at"] = retry_at
                    return False
            except Exception:  # noqa: BLE001
                pass
        attempt = int((existing or {}).get("attempt") or 0) + 1
        try:
            audit.append_event(
                mail_job_id=job_id,
                flight_id=flight_id,
                origin=origin_key,  # type: ignore[arg-type]
                channel="internal_protocol",
                from_status=(existing or {}).get("status"),
                to_status="prepared",
                result_code="protocol_prepared",
                attempt=attempt,
                message_sha256_value=parent_hash,
                template_id=template_id,
                slot_id=slot_id,
                tone=tone,
                recipient_roles=[audit_mod.RECIPIENT_ROLE_INTERNAL_ARCHIVE],
                extra={"callsign": callsign},
            )
            audit.append_event(
                mail_job_id=job_id,
                flight_id=flight_id,
                origin=origin_key,  # type: ignore[arg-type]
                channel="internal_protocol",
                from_status="prepared",
                to_status="submitting",
                result_code="notify_call_started",
                attempt=attempt,
                message_sha256_value=parent_hash,
                extra={"callsign": callsign},
            )
            self._send_external_protocol_copy(
                origin=origin,
                subject=subject,
                body=body,
                to_addrs=to_addrs,
                bcc_addrs=bcc_addrs,
            )
            audit.append_event(
                mail_job_id=job_id,
                flight_id=flight_id,
                origin=origin_key,  # type: ignore[arg-type]
                channel="internal_protocol",
                from_status="submitting",
                to_status="submitted",
                result_code="notify_submitted",
                attempt=attempt,
                message_sha256_value=parent_hash,
                extra={"callsign": callsign},
            )
            # Promote parent external partial → submitted once protocol succeeds.
            parent_id = audit_mod.mail_job_id(
                flight_id,
                origin=origin_key,  # type: ignore[arg-type]
                channel="external",
                feedback_count=int(feedback_count) if feedback_count else None,
            )
            parent = audit.get_job(parent_id)
            if parent and parent.get("status") == "partial":
                audit.append_event(
                    mail_job_id=parent_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel="external",
                    from_status="partial",
                    to_status="submitted",
                    result_code="notify_submitted",
                    attempt=int(parent.get("attempt") or attempt),
                    message_sha256_value=parent.get("message_sha256") or parent_hash,
                    extra={"callsign": callsign, "protocol_recovered": True},
                )
                audit.clear_problem_if_codes({"protocol_copy_failed"})
            overflight.pop("email_next_retry_at", None)
            try:
                parent_id = audit_mod.mail_job_id(
                    flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel="external",
                    feedback_count=int(feedback_count) if feedback_count else None,
                )
                audit.clear_outbox(parent_id)
            except Exception:  # noqa: BLE001
                pass
            return True
        except Exception as exc:  # noqa: BLE001
            self.log(f"{origin}: Protokollkopie fehlgeschlagen: {exc}", level="ERROR")
            try:
                if attempt >= audit_mod.MAX_RETRY_ATTEMPTS:
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel="internal_protocol",
                        from_status="submitting",
                        to_status="failed_terminal",
                        result_code="retry_exhausted",
                        attempt=attempt,
                        message_sha256_value=parent_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("protocol_copy_failed")
                    overflight.pop("email_next_retry_at", None)
                    try:
                        parent_id = audit_mod.mail_job_id(
                            flight_id,
                            origin=origin_key,  # type: ignore[arg-type]
                            channel="external",
                            feedback_count=int(feedback_count) if feedback_count else None,
                        )
                        audit.clear_outbox(parent_id)
                    except Exception:  # noqa: BLE001
                        pass
                else:
                    next_at = audit_mod.next_retry_iso(attempt)
                    audit.append_event(
                        mail_job_id=job_id,
                        flight_id=flight_id,
                        origin=origin_key,  # type: ignore[arg-type]
                        channel="internal_protocol",
                        from_status="submitting",
                        to_status="failed_retryable",
                        result_code="notify_unavailable",
                        attempt=attempt,
                        next_retry_at=next_at,
                        message_sha256_value=parent_hash,
                        extra={"callsign": callsign},
                    )
                    audit.set_problem("protocol_copy_failed", retry_at=next_at)
                    overflight["email_next_retry_at"] = next_at
            except Exception:  # noqa: BLE001
                pass
            return False

    def _retry_internal_protocol_only(
        self,
        overflight: dict[str, Any],
        *,
        origin: str,
        rules: list[str],
        flight_id: str,
        origin_key: str,
        feedback_count: Any,
        callsign: str,
    ) -> bool:
        """Retry only the protocol channel after an external ``partial`` outcome.

        Uses the protected outbox payload from the original external handoff so
        the protocol copy cannot drift to a different subject/body.
        """
        audit = self._require_email_audit()
        audit_mod = getattr(self, "_email_audit_mod", None)
        if audit is None or audit_mod is None:
            return False
        parent_id = audit_mod.mail_job_id(
            flight_id,
            origin=origin_key,  # type: ignore[arg-type]
            channel="external",
            feedback_count=int(feedback_count) if feedback_count else None,
        )
        outbox = audit.load_outbox(parent_id)
        if not outbox:
            self.log(
                f"{origin}: Protokoll-Retry fail-closed (Outbox fehlt für {parent_id})",
                level="ERROR",
            )
            # Without a reproducible payload the protocol job cannot continue —
            # mark it terminal so deliver closes the flight instead of looping.
            protocol_id = audit_mod.mail_job_id(
                flight_id,
                origin=origin_key,  # type: ignore[arg-type]
                channel="internal_protocol",
                feedback_count=int(feedback_count) if feedback_count else None,
            )
            existing_proto = audit.get_job(protocol_id) or {}
            try:
                audit.append_event(
                    mail_job_id=protocol_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel="internal_protocol",
                    from_status=existing_proto.get("status"),
                    to_status="failed_terminal",
                    result_code="outbox_missing",
                    attempt=int(existing_proto.get("attempt") or 1),
                    message_sha256_value=existing_proto.get("message_sha256"),
                    extra={"callsign": callsign},
                )
                audit.set_problem("outbox_missing")
            except Exception:  # noqa: BLE001
                try:
                    audit.set_problem("outbox_missing")
                except Exception:  # noqa: BLE001
                    pass
            self._publish_email_ops()
            return False
        subject = str(outbox.get("subject") or "").strip()
        body = str(outbox.get("body") or "").strip()
        to_addrs = self.engine._normalize_email_addresses(outbox.get("to"))
        bcc_addrs = self.engine._normalize_email_addresses(outbox.get("bcc"))
        parent_hash = str(outbox.get("message_sha256") or "")
        expected = audit_mod.message_sha256(subject, body)
        if not parent_hash or parent_hash != expected:
            self.log(
                f"{origin}: Protokoll-Retry fail-closed (Outbox-Hash mismatch)",
                level="ERROR",
            )
            protocol_id = audit_mod.mail_job_id(
                flight_id,
                origin=origin_key,  # type: ignore[arg-type]
                channel="internal_protocol",
                feedback_count=int(feedback_count) if feedback_count else None,
            )
            existing_proto = audit.get_job(protocol_id) or {}
            try:
                audit.append_event(
                    mail_job_id=protocol_id,
                    flight_id=flight_id,
                    origin=origin_key,  # type: ignore[arg-type]
                    channel="internal_protocol",
                    from_status=existing_proto.get("status"),
                    to_status="failed_terminal",
                    result_code="outbox_hash_mismatch",
                    attempt=int(existing_proto.get("attempt") or 1),
                    message_sha256_value=parent_hash or None,
                    extra={"callsign": callsign},
                )
                audit.set_problem("outbox_hash_mismatch")
            except Exception:  # noqa: BLE001
                try:
                    audit.set_problem("outbox_hash_mismatch")
                except Exception:  # noqa: BLE001
                    pass
            self._publish_email_ops()
            return False
        if not bcc_addrs:
            audit.clear_outbox(parent_id)
            return True
        ok = self._dispatch_protocol_copy_job(
            overflight,
            origin=origin,
            origin_key=origin_key,
            flight_id=flight_id,
            feedback_count=feedback_count,
            callsign=callsign,
            subject=subject,
            body=body,
            to_addrs=to_addrs,
            bcc_addrs=bcc_addrs,
            parent_hash=parent_hash,
            template_id=outbox.get("template_id"),
            slot_id=outbox.get("slot_id"),
            tone=outbox.get("tone"),
        )
        self._publish_email_ops()
        return ok

    def _protocol_job_for_flight(self, overflight: dict[str, Any]) -> dict[str, Any] | None:
        audit = self._require_email_audit()
        audit_mod = getattr(self, "_email_audit_mod", None)
        if audit is None or audit_mod is None:
            return None
        flight_id = str(overflight.get("id") or overflight.get("icao24") or "unknown")
        feedback_count = overflight.get("manual_feedback_count")
        job_id = audit_mod.mail_job_id(
            flight_id,
            origin="auto",
            channel="internal_protocol",
            feedback_count=int(feedback_count) if feedback_count else None,
        )
        return audit.get_job(job_id)

    def _external_job_for_flight(self, overflight: dict[str, Any]) -> dict[str, Any] | None:
        audit = self._require_email_audit()
        audit_mod = getattr(self, "_email_audit_mod", None)
        if audit is None or audit_mod is None:
            return None
        flight_id = str(overflight.get("id") or overflight.get("icao24") or "unknown")
        feedback_count = overflight.get("manual_feedback_count")
        job_id = audit_mod.mail_job_id(
            flight_id,
            origin="auto",
            channel="external",
            feedback_count=int(feedback_count) if feedback_count else None,
        )
        return audit.get_job(job_id)

    def _protocol_copy_still_pending(self, overflight: dict[str, Any]) -> bool:
        external = self._external_job_for_flight(overflight) or {}
        protocol = self._protocol_job_for_flight(overflight) or {}
        if external.get("status") == "partial":
            return protocol.get("status") != "failed_terminal"
        return protocol.get("status") in {
            "failed_retryable",
            "prepared",
            "submitting",
        }

    def _audit_mail_decision(
        self,
        overflight: dict[str, Any],
        *,
        status: str,
        result_code: str | None = None,
    ) -> None:
        """Persist terminal selection/suppression outcomes in the structured audit."""
        audit = self._require_email_audit()
        audit_mod = getattr(self, "_email_audit_mod", None)
        if audit is None or audit_mod is None:
            return
        flight_id = str(overflight.get("id") or overflight.get("icao24") or "unknown")
        feedback_count = overflight.get("manual_feedback_count")
        callsign = (overflight.get("callsign") or overflight.get("icao24") or "?").strip()
        code = str(result_code or status)
        if status.startswith("suppressed"):
            to_status = "suppressed"
        elif status in {"not_selected", "expired", "failed_terminal"}:
            to_status = status
        else:
            return
        job_id = audit_mod.mail_job_id(
            flight_id,
            origin="auto",
            channel="external",
            feedback_count=int(feedback_count) if feedback_count else None,
        )
        existing = audit.get_job(job_id)
        if existing and existing.get("status") in {
            "submitted",
            "partial",
            "unknown",
            "submitting",
            "failed_terminal",
        }:
            return
        try:
            audit.append_event(
                mail_job_id=job_id,
                flight_id=flight_id,
                origin="auto",
                channel="external",
                from_status=(existing or {}).get("status"),
                to_status=to_status,
                result_code=code,
                attempt=int((existing or {}).get("attempt") or 1),
                feedback_count=int(feedback_count) if feedback_count else None,
                extra={"callsign": callsign},
            )
        except Exception as exc:  # noqa: BLE001
            self.log(f"Mail-Audit decision fehlgeschlagen: {exc}", level="WARNING")
            try:
                audit.set_problem("audit_write_failed")
            except Exception:  # noqa: BLE001
                pass
        self._publish_email_ops()

    def _deliver_auto_email(self, overflight: dict[str, Any], rules: list[str]) -> bool:
        """HA notify delivery for the delayed auto-mail path.

        When Master or both channels are intentionally off, consume the debt
        immediately (no retry backlog). Intern alone sends a local test/
        protocol copy. Transient notify failures still retry.
        Partial (external ok, protocol pending) leaves the flight due so later
        polls retry only ``internal_protocol``.
        """
        master = self.engine.evaluate_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        if not master.allowed:
            if master.code == "switch_off":
                self.engine.mark_email_processed(
                    overflight,
                    status="suppressed_mail_off",
                    sent=True,
                )
                self._audit_mail_decision(
                    overflight,
                    status="suppressed_mail_off",
                    result_code="suppressed_mail_off",
                )
                return True
            return False

        internal = self.engine.evaluate_internal_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        external_policy = self.engine.evaluate_external_email_policy(
            self.runner.config,
            state_getter=self.get_state,
        )
        if not internal.internal_allowed and not external_policy.external_allowed:
            self.engine.mark_email_processed(
                overflight,
                status="suppressed_channel_off",
                sent=True,
            )
            self._audit_mail_decision(
                overflight,
                status="suppressed_channel_off",
                result_code="suppressed_channel_off",
            )
            return True

        ok = self._send_email_for_overflight(overflight, origin="Auto-Mail")
        protocol_job = self._protocol_job_for_flight(overflight) or {}
        external_job = self._external_job_for_flight(overflight) or {}

        # External already handed off + protocol exhausted: close as lasting partial.
        # Must run before the early ``not ok`` return — dispatch returns False when
        # the terminal protocol retry fails, which previously left an endless poll.
        if (
            external_job.get("status") in {"partial", "submitted"}
            and protocol_job.get("status") == "failed_terminal"
        ):
            self.engine.mark_email_processed(overflight, status="partial", sent=True)
            overflight["email_error_code"] = "protocol_copy_failed"
            overflight.pop("email_next_retry_at", None)
            return True

        if not ok:
            # Terminal external failures are already marked processed inside dispatch.
            return bool(overflight.get("email_sent"))

        if self._protocol_copy_still_pending(overflight):
            # Keep due for protocol-only retries; external idempotency blocks resend.
            return False

        if internal.internal_allowed and external_policy.external_allowed:
            delivery = "submitted_both"
        elif external_policy.external_allowed:
            delivery = "submitted"
        else:
            delivery = "internal"
        self.engine.mark_email_processed(overflight, status=delivery, sent=True)
        return True

    def _process_due_emails(self) -> None:
        """Send delayed complaint mails via HA notify (per-channel switches)."""
        processed = self.engine.process_emails(
            self.runner.config,
            self.runner.store,
            self.runner.email_log,
            deliver=self._deliver_auto_email,
            on_decision=self._audit_mail_decision,
        )
        if processed:
            self._persist_archive()
            self.log(f"Auto-Mail: {processed} Überflug/Überflüge verarbeitet")

    def _on_email_trigger_state(self, entity, attribute, old, new, **kwargs) -> None:
        if old == new:
            return
        self._handle_manual_feedback_press(source=str(entity or self.email_trigger_entity))

    def _on_email_trigger_event(self, event_name, data, kwargs) -> None:
        if not isinstance(data, dict):
            return
        if data.get("domain") not in {"input_button", "button"}:
            return
        if data.get("service") != "press":
            return
        service_data = data.get("service_data") or {}
        if not self._entity_id_matches_trigger(service_data.get("entity_id")):
            return
        self._handle_manual_feedback_press(source=self.email_trigger_entity)

    def _manual_trigger_flight_key(self, overflight: dict[str, Any]) -> str:
        return str(overflight.get("id") or overflight.get("icao24") or "unknown")

    def _manual_trigger_memory_locked(self, flight_key: str, *, now: Any) -> bool:
        until_ts = self._manual_trigger_lock_until
        locked_id = self._manual_trigger_lock_flight_id
        if until_ts is None or locked_id is None:
            return False
        if now.timestamp() >= float(until_ts):
            self._manual_trigger_lock_flight_id = None
            self._manual_trigger_lock_until = None
            return False
        return locked_id == flight_key

    def _reserve_manual_trigger(self, flight_key: str, *, now: Any) -> None:
        cooldown = float(self.engine.MANUAL_TRIGGER_COOLDOWN_SECONDS)
        self._manual_trigger_lock_flight_id = flight_key
        self._manual_trigger_lock_until = now.timestamp() + cooldown

    def _handle_manual_feedback_press(self, *, source: str) -> None:
        """Record subjective feedback first; mail is optional and independent."""
        overflight = self._manual_email_overflight()
        if overflight is None:
            self.log(
                "Feedback-Button gedrückt, aber kein Flug innerhalb der letzten "
                f"{int(self.engine.MANUAL_TRIGGER_MAX_AGE_MINUTES)} Minuten gefunden "
                "(kein Feedback, keine Mail)"
            )
            return

        now = self.engine.utc_now()
        flight_key = self._manual_trigger_flight_key(overflight)
        cooldown = int(self.engine.MANUAL_TRIGGER_COOLDOWN_SECONDS)
        if self._manual_trigger_memory_locked(flight_key, now=now):
            self.log(
                f"Feedback-Button ignoriert (Doppelklick/Cooldown {cooldown}s, "
                f"Flug {flight_key}, in-memory)"
            )
            return
        if self.engine.manual_trigger_in_cooldown(overflight, now=now):
            self.log(
                f"Feedback-Button ignoriert (Doppelklick/Cooldown {cooldown}s, "
                f"Flug {flight_key}, bereits Feedback)"
            )
            return
        # Reserve before side effects so a second event in the same tick is dropped.
        self._reserve_manual_trigger(flight_key, now=now)

        rules = self.engine.evaluate_rules(self.runner.config, overflight)
        self._publish_alert_from_overflight(overflight, rules=rules)
        feedback = self.engine.record_manual_feedback(
            overflight,
            feedback_type="disturbed",
            source=source,
        )
        try:
            self._persist_archive()
        except Exception as exc:  # noqa: BLE001
            self.log(
                f"Feedback gespeichert im Speicher, Archivwrite fehlgeschlagen: {exc}",
                level="ERROR",
            )
        self._publish_last_feedback(overflight, feedback)
        self.log(
            f"Feedback recorded for "
            f"{feedback.get('callsign') or feedback.get('flight_id') or 'unbekannt'} "
            f"(type={feedback.get('type')}, count={feedback.get('count')}, "
            f"source={feedback.get('source')})"
        )

        # Mail may fail or be blocked; feedback must remain.
        self._send_email_for_overflight(overflight, origin="Mail-Button")

    def _publish_last_feedback(
        self,
        overflight: dict[str, Any],
        feedback: dict[str, Any],
    ) -> None:
        self.set_state(
            f"{self.entity_prefix}_last_feedback",
            state=str(feedback.get("type") or "recorded"),
            attributes={
                "friendly_name": f"{self.display_name} Letztes Feedback",
                "icon": "mdi:account-voice",
                "status": feedback.get("status"),
                "type": feedback.get("type"),
                "at": feedback.get("at"),
                "source": feedback.get("source"),
                "count": feedback.get("count"),
                "flight_id": feedback.get("flight_id") or overflight.get("id"),
                "callsign": feedback.get("callsign")
                or overflight.get("callsign")
                or overflight.get("icao24"),
                "closest_at": overflight.get("closest_at"),
                "closest_distance_km": overflight.get("closest_distance_km"),
                "closest_altitude_ft": overflight.get("closest_altitude_ft"),
            },
        )

    def _latest_feedback_overflight(self) -> dict[str, Any] | None:
        latest: dict[str, Any] | None = None
        latest_at = ""
        for item in self.runner.store.get("completed", []):
            if item.get("manual_feedback_status") != "recorded":
                continue
            at = str(item.get("manual_feedback_at") or item.get("updated_at") or "")
            if at >= latest_at:
                latest_at = at
                latest = item
        return latest

    def _ensure_last_feedback(self) -> None:
        """Recreate feedback sensor after AppDaemon restarts."""
        entity_id = f"{self.entity_prefix}_last_feedback"
        item = self._latest_feedback_overflight()
        if item is None:
            if not self.entity_exists(entity_id):
                self.set_state(
                    entity_id,
                    state="none",
                    attributes={
                        "friendly_name": f"{self.display_name} Letztes Feedback",
                        "icon": "mdi:account-voice",
                        "status": "none",
                    },
                )
            return
        self._publish_last_feedback(
            item,
            {
                "status": item.get("manual_feedback_status") or "recorded",
                "type": item.get("manual_feedback_type") or "disturbed",
                "at": item.get("manual_feedback_at"),
                "source": item.get("manual_feedback_source"),
                "count": item.get("manual_feedback_count") or 1,
                "flight_id": item.get("id"),
                "callsign": item.get("callsign") or item.get("icao24"),
            },
        )

    def _ensure_map_slots(self) -> None:
        """Register device_tracker slots so the map card always has entities."""
        for slot in range(1, self.map_slots + 1):
            dev_id = self._tracker_dev_id(slot)
            entity_id = f"device_tracker.{dev_id}"
            self._clear_map_slot(slot)
            if not self.entity_exists(entity_id):
                self.log(f"Warnung: {entity_id} nach Anlegen nicht vorhanden")

    def _resolve_archive_path(self) -> Path:
        configured = (self.args.get("ha_storage_path") or "").strip()
        if configured:
            return Path(configured)
        basename = self.storage_basename
        candidates = [
            Path(f"/homeassistant/.storage/{basename}"),
            Path(f"/config/.storage/{basename}"),
            self.install_dir / "data" / f"{basename}.storage",
        ]
        for path in candidates[:-1]:
            if path.parent.is_dir():
                return path
        return candidates[-1]

    def _legacy_txt_path(self) -> Path:
        return Path(self.runner.db_path)

    def _long_term_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        if not path.is_absolute():
            path = self.project_dir / path
        return path

    def _initialize_long_term_archive(
        self,
        engine_dir: Path,
        completed: list[dict[str, Any]],
    ) -> None:
        config = self.runner.config.get("long_term_storage", {})
        if not isinstance(config, dict) or config.get("enabled") is not True:
            self.log("SQLite-Langzeitarchiv: deaktiviert")
            return
        database_path = self._long_term_path(
            str(config.get("database_path") or "data/overflights.sqlite")
        )
        snapshot_path = self._long_term_path(
            str(
                config.get("snapshot_path")
                or "data/backup/overflights-snapshot.sqlite"
            )
        )
        if database_path.resolve() == snapshot_path.resolve():
            raise ValueError(
                "SQLite-Datenbank und Snapshot müssen unterschiedliche Pfade haben"
            )
        interval_hours = float(config.get("snapshot_interval_hours", 24))
        if interval_hours <= 0:
            raise ValueError("snapshot_interval_hours muss größer als 0 sein")
        storage_module = _load_long_term_storage_module(engine_dir)
        archive = storage_module.LongTermArchive(database_path, snapshot_path)
        report = archive.initialize_from_records(completed)
        archive.create_snapshot()
        self.long_term_archive = archive
        self._long_term_snapshot_interval_seconds = interval_hours * 60 * 60
        self._last_long_term_snapshot_monotonic = time.monotonic()
        self.log(
            "SQLite-Langzeitarchiv bereit: "
            f"{report.database_count} Datensätze, "
            f"{report.inserted_count} neu, Snapshot={snapshot_path}"
        )

    def _sync_long_term_archive(self, completed: list[dict[str, Any]]) -> bool:
        if getattr(self, "long_term_archive", None) is None:
            return True
        try:
            report = self.long_term_archive.import_records(completed)
            now = time.monotonic()
            if (
                now - self._last_long_term_snapshot_monotonic
                >= self._long_term_snapshot_interval_seconds
            ):
                self.long_term_archive.create_snapshot()
                self._last_long_term_snapshot_monotonic = now
            if report.inserted_count:
                self.log(
                    "SQLite-Langzeitarchiv synchronisiert: "
                    f"{report.inserted_count} neu, "
                    f"{report.database_count} gesamt"
                )
            return True
        except Exception as exc:  # noqa: BLE001
            self.log(
                f"SQLite-Langzeitarchiv synchronisieren fehlgeschlagen: {exc}",
                level="ERROR",
            )
            return False

    def _bootstrap_archive(self) -> list[dict[str, Any]]:
        archive_exists = self.archive_path.exists()
        completed = self.engine.load_ha_storage(self.archive_path)
        if archive_exists:
            self.log(f"HA-Archiv geladen: {len(completed)} Überflüge aus {self.archive_path}")
            return completed

        legacy = self._legacy_txt_path()
        if legacy.is_file():
            store = self.engine.load_store(legacy)
            completed = list(store.get("completed", []))
            if completed:
                self.engine.save_ha_storage(self.archive_path, completed)
                # Avoid flooding the recorder with hundreds of historical state writes.
                # New completions are written to the recorder going forward.
                self.log(
                    f"Migration: {len(completed)} Überflüge aus {legacy.name} "
                    "nach HA-Storage kopiert; Quelldatei unverändert erhalten"
                )
                return completed

        self.engine.save_ha_storage(self.archive_path, [])
        self.log(f"Neues HA-Archiv angelegt: {self.archive_path}")
        return []

    def _persist_archive(self) -> bool:
        completed = list(self.runner.store.get("completed", []))
        fingerprint = self.engine.archive_fingerprint(completed)
        if fingerprint == self._archive_fingerprint:
            return False
        try:
            self.engine.save_ha_storage(self.archive_path, completed)
        except Exception as exc:  # noqa: BLE001
            # Keep the old fingerprint so the next poll retries the dirty state.
            self.log(f"Archiv speichern fehlgeschlagen: {exc}", level="ERROR")
            return False
        self._archive_fingerprint = fingerprint
        self._sync_long_term_archive(completed)
        return True

    def _flight_attributes(self, overflight: dict[str, Any]) -> dict[str, Any]:
        return {
            "friendly_name": f"{self.display_name} Flug-Archiv",
            "icon": "mdi:airplane-check",
            "source": self.app_slug,
            "flight_id": overflight.get("id"),
            "icao24": overflight.get("icao24"),
            "callsign": overflight.get("callsign"),
            "aircraft_type": overflight.get("aircraft_type"),
            "aircraft_classification": overflight.get("aircraft_classification"),
            "aircraft_classification_reason": overflight.get("aircraft_classification_reason"),
            "automatic_email_eligible": overflight.get("automatic_email_eligible"),
            "corridor": overflight.get("corridor"),
            "registration": overflight.get("registration"),
            "overflight_start": overflight.get("overflight_start"),
            "overflight_end": overflight.get("overflight_end"),
            "closest_distance_km": overflight.get("closest_distance_km"),
            "closest_altitude_ft": overflight.get("closest_altitude_ft"),
            "closest_speed_kts": overflight.get("closest_speed_kts"),
            "closest_latitude": overflight.get("closest_latitude"),
            "closest_longitude": overflight.get("closest_longitude"),
            "closest_at": overflight.get("closest_at"),
            "departure_icao": overflight.get("departure_icao"),
            "arrival_icao": overflight.get("arrival_icao"),
            "muc_related": overflight.get("muc_related"),
            "triggered_rules": overflight.get("triggered_rules", []),
            "trace": self.engine.format_trace(overflight),
            "route": self.engine.format_route(overflight),
            "local_day": (
                self.engine.overflight_local_date(overflight).isoformat()
                if self.engine.overflight_local_date(overflight)
                else None
            ),
        }

    def _publish_flight_to_recorder(
        self, overflight: dict[str, Any], *, migrating: bool = False
    ) -> None:
        flight_id = str(overflight.get("id") or "")
        if not flight_id:
            return
        attrs = self._flight_attributes(overflight)
        self.set_state(
            f"{self.entity_prefix}_flight",
            state=flight_id,
            attributes=attrs,
        )
        event_payload = {
            "flight_id": flight_id,
            "callsign": overflight.get("callsign"),
            "icao24": overflight.get("icao24"),
            "closest_distance_km": overflight.get("closest_distance_km"),
            "closest_altitude_ft": overflight.get("closest_altitude_ft"),
            "aircraft_type": overflight.get("aircraft_type"),
            "departure_icao": overflight.get("departure_icao"),
            "arrival_icao": overflight.get("arrival_icao"),
            "overflight_end": overflight.get("overflight_end"),
            "local_day": attrs.get("local_day"),
            "migrating": migrating,
        }
        self.fire_event(self._event_name("overflight"), **event_payload)

    def _archive_new_completed(self, items: list[dict[str, Any]]) -> None:
        if not items:
            return
        for item in items:
            flight_id = str(item.get("id") or "")
            if not flight_id or flight_id in self._archived_ids:
                continue
            self._publish_flight_to_recorder(item)
            self._archived_ids.add(flight_id)
        self._persist_archive()

    def _log_engine(self, msg: str) -> None:
        self.log(msg)

    @staticmethod
    def _altitude_color(altitude_ft: int | float | None) -> str:
        """Map altitude bands to marker colors (low=warm, high=cool)."""
        if not isinstance(altitude_ft, (int, float)):
            return "#78909c"
        if altitude_ft < 5000:
            return "#e53935"  # low / approach
        if altitude_ft < 12000:
            return "#fb8c00"  # mid-low
        if altitude_ft < 25000:
            return "#1e88e5"  # mid-high
        return "#8e24aa"  # cruise / high

    @staticmethod
    def _plane_marker_picture(color: str) -> str:
        """Colored SVG plane badge for map markers (entity_picture)."""
        from urllib.parse import quote

        svg = (
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48">'
            f'<circle cx="24" cy="24" r="22" fill="{color}"/>'
            '<path fill="#ffffff" d="M24 8c1.2 0 2 0.8 2 2v8.2l12 5.2c0.7 0.3 '
            "1 0.9 1 1.6 0 0.8-0.6 1.4-1.4 1.4h-11.6v5.8l4.8 3.2c0.5 0.3 0.8 "
            "0.8 0.8 1.4 0 0.9-0.7 1.6-1.6 1.6h-10.2c-0.9 0-1.6-0.7-1.6-1.6 "
            "0-0.6 0.3-1.1 0.8-1.4l4.8-3.2v-5.8H8.4C7.6 26.4 7 25.8 7 25 "
            "c0-0.7 0.3-1.3 1-1.6l12-5.2V10c0-1.2 0.8-2 2-2z\"/>"
            "</svg>"
        )
        return "data:image/svg+xml," + quote(svg)

    def _map_max_altitude_ft(self) -> int:
        override = self.args.get("map_max_altitude_ft")
        if override is not None:
            return int(override)
        # Show more than the low corridor so the map is not empty most of the time.
        return int(
            self.engine.calibration_settings(self.runner.config)["audible_altitude_ft_lt"]
        )

    def _map_positions(self, active_sorted: list[dict[str, Any]]) -> list[dict[str, Any]]:
        max_alt = self._map_max_altitude_ft()
        positions: list[dict[str, Any]] = []
        for item in active_sorted:
            lat = item.get("last_latitude", item.get("closest_latitude"))
            lon = item.get("last_longitude", item.get("closest_longitude"))
            if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
                continue
            altitude_ft = item.get("last_altitude_ft", item.get("closest_altitude_ft"))
            if not isinstance(altitude_ft, (int, float)) or altitude_ft >= max_alt:
                continue
            positions.append(
                {
                    "icao24": item.get("icao24") or "unknown",
                    "callsign": (item.get("callsign") or "").strip() or None,
                    "aircraft_type": item.get("aircraft_type"),
                    "latitude": float(lat),
                    "longitude": float(lon),
                    "altitude_ft": altitude_ft,
                    "distance_km": item.get("last_distance_km", item.get("closest_distance_km")),
                    "speed_kts": item.get("last_speed_kts", item.get("closest_speed_kts")),
                    "route": self.engine.format_route(item),
                    "departure_icao": item.get("departure_icao"),
                    "arrival_icao": item.get("arrival_icao"),
                }
            )
        return positions

    def _clear_map_slot(self, slot: int) -> None:
        """Hide an unused slot from the map (no coordinates, not unavailable)."""
        dev_id = self._tracker_dev_id(slot)
        entity_id = f"device_tracker.{dev_id}"
        self.set_state(
            entity_id,
            state="home",
            attributes={
                "friendly_name": f"{self.display_name} {slot:02d}",
                "icon": "mdi:airplane-off",
                "source": self.app_slug,
                "source_type": "gps",
                "entity_picture": None,
                "latitude": None,
                "longitude": None,
                "gps_accuracy": None,
                "icao24": None,
                "callsign": None,
                "aircraft_type": None,
                "altitude_ft": None,
                "distance_km": None,
                "speed_kts": None,
                "route": None,
                "departure_icao": None,
                "arrival_icao": None,
                self._tracker_active_attr(): False,
            },
        )

    def _update_map_slot(self, slot: int, ac: dict[str, Any]) -> None:
        dev_id = self._tracker_dev_id(slot)
        entity_id = f"device_tracker.{dev_id}"
        label = ac["callsign"] or ac["icao24"].upper()
        color = self._altitude_color(ac.get("altitude_ft"))
        picture = self._plane_marker_picture(color)
        self.set_state(
            entity_id,
            state="not_home",
            attributes={
                "friendly_name": label,
                "icon": "mdi:airplane",
                "entity_picture": picture,
                "latitude": ac["latitude"],
                "longitude": ac["longitude"],
                "gps_accuracy": 75,
                "source": self.app_slug,
                "source_type": "gps",
                "icao24": ac["icao24"],
                "callsign": ac["callsign"],
                "aircraft_type": ac.get("aircraft_type"),
                "altitude_ft": ac.get("altitude_ft"),
                "altitude_color": color,
                "distance_km": ac.get("distance_km"),
                "speed_kts": ac.get("speed_kts"),
                "route": ac.get("route"),
                "departure_icao": ac.get("departure_icao"),
                "arrival_icao": ac.get("arrival_icao"),
                self._tracker_active_attr(): True,
            },
        )

    def _sync_map_trackers(self, positions: list[dict[str, Any]]) -> None:
        """Publish only currently active aircraft to device_tracker.<slug>_01..N."""
        current_icaos = {ac["icao24"] for ac in positions}

        for icao in list(self._map_slot_for_icao):
            if icao not in current_icaos:
                slot = self._map_slot_for_icao.pop(icao)
                self._icao_for_slot.pop(slot, None)
                self._clear_map_slot(slot)

        for ac in positions:
            icao = ac["icao24"]
            if icao not in self._map_slot_for_icao:
                free_slot = next(
                    (slot for slot in range(1, self.map_slots + 1) if slot not in self._icao_for_slot),
                    None,
                )
                if free_slot is None:
                    continue
                self._map_slot_for_icao[icao] = free_slot
                self._icao_for_slot[free_slot] = icao
            self._update_map_slot(self._map_slot_for_icao[icao], ac)

        for slot in range(1, self.map_slots + 1):
            if slot not in self._icao_for_slot:
                self._clear_map_slot(slot)

    def poll(self, kwargs: dict[str, Any]) -> None:
        self._publish_site_status()
        self._publish_email_ops()
        self._maybe_run_imap_receipt_cleanup()
        stats = self.runner.poll()
        coverage = self.runner.poll_coverage_today()
        new_completed = self.runner.consume_new_completed()
        self._archive_new_completed(new_completed)
        self._process_due_emails()

        store = self.runner.store
        active = self.runner.active_overflights()
        for item in active:
            self.engine.ensure_muc_classification(item, self.runner.config)
            self.engine.ensure_aircraft_classification(item, self.runner.config)
        for item in store.get("completed", []):
            self.engine.ensure_muc_classification(item, self.runner.config)
            self.engine.ensure_aircraft_classification(item, self.runner.config)
        active_sorted = sorted(
            active,
            key=lambda item: self.engine.altitude_sort_key(
                item.get("last_altitude_ft", item.get("closest_altitude_ft"))
            ),
        )
        active_traces = [self.engine.format_trace(item) for item in active_sorted]
        candidate_traces = [
            self.engine.format_trace(item) for item in store.get("candidates", {}).values()
        ]
        pending_traces = [
            self.engine.format_trace(item) for item in store.get("pending_verification", [])
        ]
        today = self.engine.local_today()
        completed_today = [
            item
            for item in store.get("completed", [])
            if self.engine.overflight_local_date(item) == today
        ]
        recent = list(completed_today[-5:])
        recent.reverse()
        recent_traces = [self.engine.format_recent_trace(item) for item in recent]
        last = self.runner.last_completed()
        period = stats.get("period") or self.engine.period_label_today()
        status_line = (
            f"aktiv={stats['active']}, prüfung={stats['candidates']}, "
            f"geloggt_heute={stats['completed_today']}, wartend={stats['pending']}"
        )

        map_positions = self._map_positions(active_sorted)
        self._sync_map_trackers(map_positions)
        last_run_at = self.engine.local_now()
        last_run_text = last_run_at.strftime("%Y-%m-%d %H:%M:%S")

        attrs: dict[str, Any] = {
            "friendly_name": f"{self.display_name} Aktive Überflüge",
            "unit_of_measurement": "Flugzeuge",
            "state_class": "measurement",
            "icon": "mdi:airplane",
            "candidates": int(stats["candidates"]),
            "completed": int(stats["completed"]),
            "completed_today": int(stats["completed_today"]),
            "pending": int(stats["pending"]),
            "active_traces": active_traces,
            "candidate_traces": candidate_traces,
            "pending_traces": pending_traces,
            "recent_traces": recent_traces,
            "status_line": status_line,
            "period": period,
            "day": stats.get("day"),
            "last_run": last_run_text,
            "map_markers": len(map_positions),
            "location": self.runner.config["location"]["name"],
            "radius_km": self.runner.config["detection"]["radius_km"],
            "archive_path": str(self.archive_path),
            "archive_count": len(store.get("completed", [])),
        }
        self.set_state(
            f"{self.entity_prefix}_active",
            state=str(stats["active"]),
            attributes=attrs,
        )

        self.set_state(
            self._last_run_entity(),
            state=last_run_at.isoformat(timespec="seconds"),
            attributes={
                "friendly_name": f"{self.display_name} Letzter Poll",
                "icon": "mdi:clock-outline",
                "device_class": "timestamp",
                "state_class": "measurement",
                "poll_interval_seconds": int(self.runner.config["detection"]["poll_interval_seconds"]),
                "status_line": status_line,
                "active_overflights": int(stats["active"]),
                "candidates": int(stats["candidates"]),
                "pending": int(stats["pending"]),
                "completed_today": int(stats["completed_today"]),
                "last_run": last_run_text,
                "adsb_status": (
                    None
                    if getattr(self.runner, "last_adsb_fetch", None) is None
                    else self.runner.last_adsb_fetch.status
                ),
                "adsb_error_code": (
                    None
                    if getattr(self.runner, "last_adsb_fetch", None) is None
                    else self.runner.last_adsb_fetch.error_code
                ),
                "adsb_aircraft_count": (
                    None
                    if getattr(self.runner, "last_adsb_fetch", None) is None
                    else len(self.runner.last_adsb_fetch.aircraft)
                ),
                "adsb_checked_at": getattr(self.runner, "last_adsb_fetch_at", None),
                "adsb_source": coverage.get("source"),
                "adsb_coverage_percent": coverage.get("coverage_percent"),
                "adsb_expected_polls": int(coverage.get("expected_polls", 0)),
                "adsb_observed_polls": int(coverage.get("observed_polls", 0)),
                "adsb_successful_polls": int(coverage.get("successful_polls", 0)),
                "adsb_failed_polls": int(coverage.get("failed_polls", 0)),
                "adsb_longest_gap_seconds": int(coverage.get("longest_gap_seconds", 0)),
                "adsb_error_codes": coverage.get("error_codes", {}),
                "archive_path": str(self.archive_path),
                "archive_count": len(store.get("completed", [])),
                "long_term_storage_enabled": bool(
                    (self.runner.config.get("long_term_storage") or {}).get("enabled")
                ),
                "long_term_storage_active": self.long_term_archive is not None,
            },
        )

        self.set_state(
            f"{self.entity_prefix}_completed",
            state=str(stats["completed_today"]),
            attributes={
                "friendly_name": f"{self.display_name} Geloggt heute",
                "icon": "mdi:clipboard-text-clock",
                "unit_of_measurement": "Flugzeuge",
                "state_class": "measurement",
                "recent_traces": recent_traces,
                "pending": int(stats["pending"]),
                "candidates": int(stats["candidates"]),
                "completed_total": int(stats["completed"]),
                "period": period,
                "day": stats.get("day"),
            },
        )

        if last:
            self.set_state(
                f"{self.entity_prefix}_last_overflight",
                state=self.engine.format_callsign_with_time(last),
                attributes={
                    "friendly_name": f"{self.display_name} Letzter Überflug",
                    "icon": "mdi:airplane-landing",
                    "time": self.engine.format_local_hhmm(last),
                    "callsign": last.get("callsign") or last.get("icao24"),
                    "trace": self.engine.format_recent_trace(last),
                    "route": self.engine.format_route(last),
                    "closest_distance_km": last.get("closest_distance_km"),
                    "closest_altitude_ft": last.get("closest_altitude_ft"),
                    "aircraft_type": last.get("aircraft_type"),
                    "overflight_end": last.get("overflight_end"),
                    "triggered_rules": last.get("triggered_rules", []),
                },
            )

        self._ensure_last_alert()
        # Refresh last_alert time/trace each poll when we know the latest alert overflight.
        self._refresh_last_alert_from_archive()

        corridor = self.runner.corridor_statistics(day="today")
        thresholds = corridor["thresholds"]
        ref_icao = self.engine.muc_icao(self.runner.config)
        self.set_state(
            f"{self.entity_prefix}_corridor",
            state=str(corridor["corridor_total"]),
            attributes={
                "friendly_name": f"{self.display_name} Korridor heute",
                "icon": "mdi:airplane-marker",
                "unit_of_measurement": "Flugzeuge",
                "state_class": "measurement",
                "period": corridor["period"],
                "day": corridor["day"],
                "thresholds_line": (
                    f"Korridor ≤{thresholds['corridor_distance_km_lt']} km / "
                    f"<{self.engine.format_altitude_ft_label(thresholds['corridor_altitude_ft_lt'])} ft · "
                    f"Laut ≤{thresholds['loud_distance_km_lt']} km / "
                    f"<{self.engine.format_altitude_ft_label(thresholds['loud_altitude_ft_lt'])} ft"
                ),
                "stats_line": (
                    f"gesamt={corridor['airborne_total']}, "
                    f"korridor={corridor['corridor_total']}, "
                    f"{ref_icao.lower()}={corridor['corridor_muc']}, "
                    f"laut={corridor['loud_total']}, "
                    f"hoerbar={corridor['audible_total']}"
                ),
                "airborne_total": int(corridor["airborne_total"]),
                "corridor_total": int(corridor["corridor_total"]),
                "corridor_eligible_total": int(corridor["corridor_eligible_total"]),
                "corridor_excluded_total": int(corridor["corridor_excluded_total"]),
                "corridor_unknown_total": int(corridor["corridor_unknown_total"]),
                "outer_low_total": int(corridor["outer_low_total"]),
                "outer_low_eligible_total": int(corridor["outer_low_eligible_total"]),
                "observation_distance_km_lt": float(thresholds["observation_distance_km_lt"]),
                "observation_altitude_ft_lt": int(thresholds["observation_altitude_ft_lt"]),
                # Keep as string so HA/AppDaemon does not drop the attribute when 0.
                "reference_airport_icao": ref_icao,
                "muc_total": str(int(corridor["corridor_muc"])),
                "loud_total": int(corridor["loud_total"]),
                "audible_total": int(corridor["audible_total"]),
                "audible_altitude_ft_lt": int(thresholds["audible_altitude_ft_lt"]),
                "corridor_alt_min_ft": corridor["corridor_alt_min_ft"],
                "corridor_alt_median_ft": corridor["corridor_alt_median_ft"],
                "corridor_alt_max_ft": corridor["corridor_alt_max_ft"],
                "corridor_dist_min_km": corridor["corridor_dist_min_km"],
                "corridor_dist_median_km": corridor["corridor_dist_median_km"],
                "corridor_dist_max_km": corridor["corridor_dist_max_km"],
                "altitude_bands": [
                    f"{b['label']}: {b['count']}" for b in corridor["altitude_bands"]
                ],
                "sectors": [f"{s['label']}: {s['count']}" for s in corridor["sectors"]],
                "alert_rules": [
                    f"{r['name']}: {r['hits']}" for r in corridor["alert_rules"]
                ],
                "aircraft_classifications": [
                    f"{row['name']}: {row['count']}"
                    for row in corridor["aircraft_classifications"]
                ],
                "low_corridor_rows": corridor["low_corridor_rows"],
                "low_corridor_traces": corridor["low_corridor_traces"],
                "low_corridor_more": int(corridor["low_corridor_more"]),
            },
        )

        trend = self.runner.daily_trend(days=30)
        self.set_state(
            f"{self.entity_prefix}_trend",
            state=str(trend["sum_7"]["corridor"]),
            attributes={
                "friendly_name": f"{self.display_name} Trend",
                "icon": "mdi:chart-timeline-variant",
                "unit_of_measurement": "Korridor/7d",
                "state_class": "measurement",
                "sum_7_completed": trend["sum_7"]["completed"],
                "sum_7_corridor": trend["sum_7"]["corridor"],
                "sum_7_loud": trend["sum_7"]["loud"],
                "sum_7_audible": trend["sum_7"]["audible"],
                "sum_30_completed": trend["sum_30"]["completed"],
                "sum_30_corridor": trend["sum_30"]["corridor"],
                "sum_30_loud": trend["sum_30"]["loud"],
                "sum_30_audible": trend["sum_30"]["audible"],
                "lines_7": trend["lines_7"],
                "lines_30": trend["lines_30"],
                "period": "letzte 7 / 30 Kalendertage (Europe/Berlin)",
            },
        )

        breakdown = self.runner.corridor_breakdown()
        self.set_state(
            f"{self.entity_prefix}_statistics",
            state=str(breakdown["corridor_total"]),
            attributes={
                "friendly_name": f"{self.display_name} Statistics",
                "icon": "mdi:chart-box-outline",
                "unit_of_measurement": "Korridor",
                "state_class": "measurement",
                "period": breakdown["period"],
                "period_start": breakdown["period_start"],
                "period_end": breakdown["period_end"],
                "lookback_days": breakdown["lookback_days"],
                "week_count": breakdown["week_count"],
                "hour_baseline_start": breakdown["hour_baseline_start"],
                "hour_baseline_end": breakdown["hour_baseline_end"],
                "hour_baseline_days": breakdown["hour_baseline_days"],
                "alt_min_ft": breakdown["alt_min_ft"],
                "alt_avg_ft": breakdown["alt_avg_ft"],
                "alt_max_ft": breakdown["alt_max_ft"],
                "by_hour": breakdown["by_hour"],
                "by_weekday": breakdown["by_weekday"],
                "by_week": breakdown["by_week"],
                "by_weekday_hour": breakdown["by_weekday_hour"],
                "altitude_bands": breakdown["altitude_bands"],
                "by_hour_count": breakdown["by_hour_count"],
                "by_hour_avg_per_day": breakdown["by_hour_avg_per_day"],
                "by_hour_today_count": breakdown["by_hour_today_count"],
                "by_hour_alt_avg": breakdown["by_hour_alt_avg"],
                "by_hour_labels": breakdown["by_hour_labels"],
                "by_weekday_count": breakdown["by_weekday_count"],
                "by_weekday_avg_per_day": breakdown["by_weekday_avg_per_day"],
                "by_weekday_alt_avg": breakdown["by_weekday_alt_avg"],
                "by_weekday_labels": breakdown["by_weekday_labels"],
                "by_week_count": breakdown["by_week_count"],
                "by_week_alt_min": breakdown["by_week_alt_min"],
                "by_week_alt_avg": breakdown["by_week_alt_avg"],
                "by_week_alt_max": breakdown["by_week_alt_max"],
                "by_week_labels": breakdown["by_week_labels"],
                "altitude_band_labels": breakdown["altitude_band_labels"],
                "altitude_band_counts": breakdown["altitude_band_counts"],
                "checked_at": self.engine.utc_now_iso(),
            },
        )
        # Persist heuristic MUC tags applied during this poll.
        self._persist_archive()

    def _publish_last_alert(
        self,
        *,
        state: str,
        trace: str | None = None,
        rules: list[str] | None = None,
        overflight_end: str | None = None,
        time: str | None = None,
        callsign: str | None = None,
        aircraft_type: str | None = None,
        closest_distance_km: float | None = None,
        closest_altitude_ft: int | None = None,
        flight_id: str | None = None,
        reported: bool = False,
        report_label: str = "nicht gemeldet",
        email_status: str | None = None,
        recent_rows: list[dict[str, Any]] | None = None,
        recent_traces: list[str] | None = None,
    ) -> None:
        self.set_state(
            f"{self.entity_prefix}_last_alert",
            state=state,
            attributes={
                "friendly_name": f"{self.display_name} Letzter Alarm",
                "icon": "mdi:bell-ring",
                "time": time,
                "callsign": callsign,
                "aircraft_type": aircraft_type,
                "closest_distance_km": closest_distance_km,
                "closest_altitude_ft": closest_altitude_ft,
                "flight_id": flight_id,
                "reported": reported,
                "report_label": report_label,
                "email_status": email_status,
                "trace": trace,
                "rules": rules or [],
                "overflight_end": overflight_end,
                "recent_rows": recent_rows or [],
                "recent_traces": recent_traces or [],
            },
        )

    def _recent_alert_overflights(self, *, limit: int = 12) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for item in reversed(list(self.runner.store.get("completed", []))):
            if not item.get("triggered_rules"):
                continue
            rows.append(item)
            if len(rows) >= limit:
                break
        return rows

    def _publish_alert_from_overflight(
        self,
        overflight: dict[str, Any],
        *,
        rules: list[str] | None = None,
        ac: dict[str, Any] | None = None,
    ) -> None:
        matched = list(rules if rules is not None else (overflight.get("triggered_rules") or []))
        callsign = overflight.get("callsign") or overflight.get("icao24") or "unknown"
        dist = overflight.get("closest_distance_km")
        alt = overflight.get("closest_altitude_ft")
        recent = self._recent_alert_overflights(limit=12)
        # Keep the tip overflight first even if the list window somehow drifts.
        if overflight.get("id") and all(r.get("id") != overflight.get("id") for r in recent):
            recent = [overflight, *recent][:12]
        recent_rows = [self.engine.recent_alert_row(item) for item in recent]
        recent_traces = [self.engine.format_recent_alert_trace(row) for row in recent_rows]
        self._publish_last_alert(
            state=self.engine.format_callsign_with_time(overflight),
            time=self.engine.format_local_hhmm(overflight),
            callsign=callsign,
            aircraft_type=overflight.get("aircraft_type") or (ac or {}).get("aircraft_type"),
            closest_distance_km=(
                round(float(dist), 1) if isinstance(dist, (int, float)) else None
            ),
            closest_altitude_ft=int(alt) if isinstance(alt, (int, float)) else None,
            flight_id=overflight.get("id"),
            reported=overflight.get("manual_feedback_status") == "recorded",
            report_label=self.engine.alert_report_label(overflight),
            email_status=overflight.get("email_status"),
            trace=(
                self.engine.format_recent_trace(overflight)
                if ac is None
                else f"{self.engine.format_local_hhmm(overflight)}  {self.engine.format_trace(overflight, ac)}"
            ),
            rules=matched,
            overflight_end=overflight.get("overflight_end") or self.engine.utc_now_iso(),
            recent_rows=recent_rows,
            recent_traces=recent_traces,
        )

    def _latest_alert_overflight(self) -> dict[str, Any] | None:
        for item in reversed(list(self.runner.store.get("completed", []))):
            if item.get("triggered_rules"):
                return item
        return None

    def _ensure_last_alert(self) -> None:
        """Recreate sensor after AppDaemon restarts (entity only lived in HA memory)."""
        entity_id = f"{self.entity_prefix}_last_alert"
        if self.entity_exists(entity_id):
            return
        item = self._latest_alert_overflight()
        if item is not None:
            self._publish_alert_from_overflight(item)
            return
        self._publish_last_alert(state="none", trace=None, rules=[], overflight_end=None)

    def _refresh_last_alert_from_archive(self) -> None:
        """Keep tip + recent alert list + report flags in sync each poll."""
        item = self._latest_alert_overflight()
        if item is None:
            return
        self._publish_alert_from_overflight(item)

    def _on_alert(
        self,
        overflight: dict[str, Any],
        ac: dict[str, Any] | None,
        rules: list[str],
    ) -> None:
        trace = self.engine.format_trace(overflight, ac)

        self._publish_alert_from_overflight(overflight, rules=rules, ac=ac)

        self.fire_event(
            self._event_name("alert"),
            trace=trace,
            rules=rules,
            callsign=overflight.get("callsign"),
            icao24=overflight.get("icao24"),
            closest_distance_km=overflight.get("closest_distance_km"),
            closest_altitude_ft=overflight.get("closest_altitude_ft"),
            aircraft_type=overflight.get("aircraft_type"),
        )

        # No push notifications. Complaint mail is delayed
        # (`delay_after_overflight_minutes`) via `_process_due_emails()`.
        # Manual feedback + optional mail use the button path.
