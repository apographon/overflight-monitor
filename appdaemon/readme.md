# Overflight Monitor – AppDaemon

`appdaemon/` ist der primäre Quell- und Deploypfad für den Overflight Monitor.

**Stand `260815.07`:** Der beabsichtigte Wiring-Vertrag ist in
`../apps.yaml.example` dokumentiert. Produktiv liest AppDaemon aufgrund von
`app_dir=/config/apps` jedoch `apps/apps.yaml`; dort bestehen noch alte
Fach-Overrides. Diese P1-Abweichung `IA-001` ist vor dem nächsten Deployment
nach
[implementation-audit-todo.md](../implementation-audit-todo.md)
zu beheben. Root-`apps.yaml` und aktive `apps/apps.yaml` dürfen bis dahin nicht
verwechselt werden.

## Inhalt

- `overflight_monitor/overflight_monitor.py` ist der AppDaemon-Wrapper
- `overflight_monitor/engine/overflight_monitor.py` enthält die eigentliche Logik
- `overflight_monitor/engine/email_audit.py` – JSONL-Mail-Audit + Outbox (`260810.01`)
- `overflight_monitor/engine/long_term_storage.py` enthält das optionale,
  standardmäßig deaktivierte SQLite-Langzeitarchiv
- `overflight_monitor/engine/config.base.json` – generische Basis (Git)
- `overflight_monitor/engine/config.site.json.example` – Vorlage für Standort/Identität
- `overflight_monitor/engine/config.site.json` – Live-Site (gitignored)
- `overflight_monitor/engine/email_texts.json.example` – generische Slot-Texte
- `overflight_monitor/engine/email_texts.site.json` – ortsspezifische Texte (gitignored)
- `../apps.yaml.example` – beabsichtigtes AppDaemon-Wiring/Notify/Secrets ohne
  Fachparameter; aktiver Zielpfad ist Gegenstand von IA-001
- `overflight_monitor/engine/config.json.example` – Alias der Basis (Kompatibilität)

## E-Mail (Kurz)

- Freigabe: UI „E-Mail aktiv“ (`kill_switch_entity`) muss **`on`** sein
- Präsenz: `email.presence` in der lokalen `config.site.json`
- Alle veränderbaren Parameter: [config-reference.md](../config-reference.md)
- Slots, Quota, Fließtext-Platzhalter: [email-texte.md](../email-texte.md)
- Extern = Behördenmail; Intern = BCC dazu bzw. allein Test (`Nur Intern:`)
- Mail-Button: Feedback zuerst am Flug, dann optional Mail (frisch, ohne Quota);
  siehe [email-texte.md](../email-texte.md)
- Audit/Retry/Outbox: [email-betrieb-zielbild.md](../email-betrieb-zielbild.md);
  Laufzeitdaten unter App-`data/email-audit/` (nicht in HA speichern)
- Push nicht vorgesehen
- Automatische Mails sind fail-closed nach Flugzeugklasse: zivile Airliner und
  Business-Flugzeuge erlaubt; Kleinflugzeug, Hubschrauber, Segler, Militär und
  unbekannte Klassifikation nur im Archiv.

## Detection (Kurz)

- Radius / Poll: `detection.radius_km`, `poll_interval_seconds`
- Dedup nach Abschluss: `detection.dedup_window_minutes`
- Miss-Toleranz (`260810.02`/`.03`): `detection.exit_miss_polls` (Default **3**) —
  erfolgreiche leere Snapshots zählen Misses; Providerfehler nicht.
  Initial-Poll aktualisiert vorhandene Legacy-Datensätze, registriert aber
  keine neuen Überflüge.
  Details: [technikkonzept.md](../technikkonzept.md),
  [adsb-miss-toleranz-handover.md](../adsb-miss-toleranz-handover.md)

## Installation

Die einzige operative Anleitung ist
[`../installation-appdaemon.md`](../installation-appdaemon.md).

## Hinweise

- Keine privaten Werte im Repo einchecken (`config.site.json`, `email_texts.site.json`).
- Beispieltexte und Kontakte bleiben generisch (`*.example`).
- Der Installer seedet niemals Example → Produktiv-Site.
- Runtime-Guard: Placeholder-Standort (48.0/11.0) sperrt ADS-B;
  Dashboard: `sensor.overflight_monitor_site`.
- Einziger Repo-Pfad für die App: `appdaemon/apps/overflight_monitor/`
- Map-Slots werden ausschließlich per `set_state` gepflegt; die alte
  `device_tracker.see`-Abhängigkeit ist entfernt.
- Release-ID: `YYMMDD.NN` (`DEPLOYED_VERSION`); siehe README „Releases“.
- `calibration.*` = lokale Heuristik (Standort nachkalibrieren).
- Statistics: `statistics.lookback_days` / `week_count` → Sensor
  `sensor.overflight_monitor_statistics` und Dashboard-Reiter Statistics.
- Read-only Replay ohne Mail/Audit/Persistenz:
  `python3 appdaemon/replay_decisions.py ARCHIV --config .../config.site.json`;
  gesamtes Archiv kompakt mit `--limit 0 --summary-only`.
- Poll-Abdeckung liegt separat unter `paths.poll_coverage`; das Dashboard zeigt
  erfolgreiche/erwartete Polls, Fehler und längste Datenlücke.
