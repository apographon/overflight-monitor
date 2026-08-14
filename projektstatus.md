# Overflight Monitor – Projektstatus

**Stand:** 14.08.2026 (`260814.01`)
**Produkt:** Overflight Monitor
**Ziel:** Generischer Überflug-Monitor für Home Assistant

## Aktueller Stand

- **Quellpfad:** nur `appdaemon/` (Root-`apps/`-Spiegel entfernt, `260804.05`)
- **Release-ID:** `YYMMDD.NN` in `DEPLOYED_VERSION` /
  `sensor.overflight_monitor_version` (Tabelle in [README.md](./README.md))
- Erkennung und AppDaemon-Integration live; Auto-Mail, Intern/Extern-Kanäle,
  Mail-Button verifiziert
- **ADS-B-Miss-Toleranz (`260810.02` / `.03`):** Abschluss erst nach
  `detection.exit_miss_polls` erfolgreichen Snapshots ohne Flug (Default 3);
  Providerfehler erhöhen Miss-Zähler nicht; Initial-Poll aktualisiert Legacy-
  Active/Candidate mit `last_seen_at` ohne Neueinträge/Misses
- JSON-/HA-`.storage`-Archiv ist verbindliche Quelle ohne Default-Retention
- SQLite-Langzeitarchiv lokal umgesetzt, **produktiv deaktiviert** bis
  Snapshot-Pfad + Synology-Backup + Restore nachgewiesen sind
- Push bewusst nicht vorgesehen; Beschwerden nur per E-Mail
- Feedback „Hat gestört“ am Flug persistiert (`manual_feedback_*`), unabhängig
  vom Mailversand; Entity `input_button.overflight_monitor_hat_gestort`
- **Auto-Mail-Klassifizierung (`260814.01`)** fail-closed: Airliner und
  Business-Flugzeuge erlaubt; Kleinflugzeug, Hubschrauber, Segler, Militär und
  unbekannte Typen werden archiviert, aber nicht automatisch versendet
- **Korridorregeln:** zivile Flüge unter 7.000 ft im 4-km-Core stark gewichtet,
  restlicher Core bis 10.000 ft Stichprobe; keine Referenzflughafen-Pflicht
- **Mail-Streuung:** sechs echte Slot-Ziele (täglich stabil zufällig),
  20–45 Minuten gejitterter Mindestabstand und Stunden-Sicherheitsgrenze;
  siehe [email-texte.md](./email-texte.md)
- Live-Präsenz: `email_presence_mode: always` (kein Home-Only-Block)
- Master „E-Mail aktiv“ + Extern/Intern fail-closed; Intern allein =
  Test/Protokoll (`Nur Intern:`); bei Extern zusätzlich BCC; bei Kanal aus
  kein Mail-Backlog beim Wiedereinschalten (`260804.01`)
- **Mailbetrieb (`260810.01`):** dauerhaftes JSONL-Audit
  (`engine/email_audit.py`), Outbox vor Extern-Notify, Retry/Terminal wie
  Notify-Fehler, Schema-/Typ-Validierung fail-closed; HA nur kompakte
  Ops-Projektion — Zielbild
  [email-betrieb-zielbild.md](./email-betrieb-zielbild.md)
- Alarmliste: Gate-Unterdrückungen nur „nicht gemeldet“ (`260804.02`)
- Mail-Button: 15‑Min-Fenster, 30‑s-Cooldown, frische Texte, bypassed Disposition
- Calibration-/Korridor-Schwellen in `config` sind **lokale Heuristik**
  (Standort nachkalibrieren), keine universelle Physik
- **Statistics** (`260805.03`): Reiter mit ApexCharts; Sensor
  `sensor.overflight_monitor_statistics` aggregiert Korridor-Flüge aus dem
  Archiv (Stunde, Wochentag, Heatmap, KW, Höhenbänder; Config
  `statistics.lookback_days` / `week_count`)
- **Datenqualität (`260814.01`):** persistente ADS-B-Poll-Abdeckung mit
  Erfolgen, Fehlern, erwarteten Polls und längster Datenlücke im Dashboard
- **Beobachtungskorridor:** 12 km / 5.000 ft wird getrennt archiviert und
  gezählt, löst aber keine eigene automatische Mail aus
- Read-only Archiv-Replay für reproduzierbare Entscheidungen ohne
  Versand, Audit oder Archivänderung
- Arbeitsregeln: local-first + Releases/Doku bei jeder Änderung
  (`.cursor/rules/`)

## Bewusst generisch

- Keine persönlichen Namen / echten Behörden-Adressen im Repo
- Sensible Werte nur in Site-Config / Secrets

## Nächste Schritte

1. SQLite erst nach Synology-Backup-/Restore-Nachweis aktivieren
2. Staging-SMTP / Backup-Restore für Mail-Audit-Daten betrieblich absichern
3. Offen laut Findings: Enrichment-Queue, Archiv-Pfad-Migration, CI,
   Neustart-Persistenz, Wrapper-Integrationstests
   (siehe `code_review_findings.md`)
4. Folgepaket: ADS-B `seen` / `seen_pos`
5. Prod-Deploy von `260814.01` (lokal abgeschlossen, noch nicht deployed)

## Erledigt (Auszug, lokal)

| Release | Thema |
| --- | --- |
| `260814.01` | Replay, Klassifizierung, Korridor-/Slot-Policy, Poll-Abdeckung |
| `260810.03` | Miss-Toleranz Bootstrap/Legacy Initial-Poll |
| `260810.02` | ADS-B-Miss-Toleranz (`exit_miss_polls`) |
| `260810.01` | Robuster Mailbetrieb (JSONL-Audit / Outbox / Retry) |
| `260805.xx` | Statistics-Reiter / Charts |
| `260804.xx` | Disposition, Kanäle, Releases-Schema, Repo-Hygiene |
