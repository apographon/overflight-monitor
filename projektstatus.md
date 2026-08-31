# Overflight Monitor – Projektstatus

**Stand:** 31.08.2026 (`260831.03`)
**Produkt:** Overflight Monitor
**Ziel:** Generischer Überflug-Monitor für Home Assistant

## Aktueller Stand

- **Quellpfad:** nur `appdaemon/` (Root-`apps/`-Spiegel entfernt, `260804.05`)
- **Live-Release:** `260831.03` (Mail-Betreffzeilen neutral; vorher `260831.01`
  6600-ft-`always`-Regel, `260817.03` DFS-Receipt-Cleanup am Poll-Loop,
  `260816.05` Sample-Mindestabstand 10 min)
- **Produktivpfad (`260815.01`):** Host
  `/Volumes/addon_configs/a0d7b954_appdaemon`, im AppDaemon-Container
  `/config/apps/overflight_monitor`; alte `/Volumes/config/...`-Spiegel sind
  keine Deploy-Ziele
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
- **Korridorregeln:** zivile Flüge unter 6.600 ft im 4-km-Core mit
  `email_action: always` (`260831.01`); unter 7.000 ft weiterhin Sample mit
  `email_probability: 1.0`; restlicher Core bis 10.000 ft Stichprobe; keine
  Referenzflughafen-Pflicht
- **Mail-Streuung:** sechs echte Slot-Ziele (täglich stabil zufällig),
  10 Minuten Mindestabstand, Sampling-Wahrscheinlichkeit 0,8
  und Stunden-Sicherheitsgrenze 4; Slot-Spannen ergeben seit `260815.02`
  durchschnittlich 14 Meldungen pro vollständigem Tag;
  siehe [email-texte.md](./email-texte.md)
- **Mailtexte (`260831.03`, live):** Korpus-Version 5 mit 204 Varianten;
  Betreffzeilen sachlich/neutral (Ton nur im Body); sechs sparsame
  Flüchtigkeitsfehler ausschließlich im Body, durch Tests begrenzt
- **DFS-Eingangsbestätigungen (`260817.01`–`.03`):** INBOX-Cleanup alle 5 min
  am Poll-Loop, Papierkorb mit Umlaut-Unterstützung, JSONL-Log
  (`imap_inbox_receipts.py`)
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
- **Implementierungs-Backlog (`260815.07`, nur lokal dokumentiert):** aktueller
  Backlog mit Priorität, Aufwand, Gefahr, Tests, Rollback und
  Umsetzungsreihenfolge plus historische Review-Evidenz in
  [implementation-audit-todo.md](./implementation-audit-todo.md)
- **Tages-Korridorkarte (`IA-014`, P2-TODO):** kein Live-Radar; geplante
  historische Ein-Tages-Ansicht mit Start–Closest–Ende, Höhenfarben,
  Legacy-Vollständigkeitscode und geschützter Bereitstellung
- Arbeitsregeln: local-first + Releases/Doku bei jeder Änderung
  (`.cursor/rules/`)

## Bewusst generisch

- Keine persönlichen Namen / echten Behörden-Adressen im Repo
- Sensible Werte nur in Site-Config / Secrets

## Nächste Schritte

1. **P1: aktiven `apps/apps.yaml`-Pfad korrigieren** – Installer, Tests,
   Backup und Rollback müssen dieselbe tatsächlich geladene App-Definition
   verwenden (`IA-001`).
2. **P1: dokumentierten Release aus Git reproduzierbar machen** – erst nach
   IA-001 vollständigen Stand committen und pushen (`IA-002`).
3. **P1: zentrale Laufzeitparameter mit HA-Reglern umsetzen** – getrennte
   Default-/Entwurfs-/Aktivwerte, ausführliche Wirkungsbeschreibung,
   read-only Vorschau, atomare Übernahme, Reset, Persistenz und Rollback;
   vollständiges Konzept und Abnahmekriterien:
   [parameter-ui-todo.md](./parameter-ui-todo.md)
4. **P1:** Restart-Persistenz und Poll-/Statistikentkopplung als getrennte
   größere Pakete umsetzen (`IA-003`, `IA-004`).
5. **Quick Wins:** Mail-Problemsensor reconciliieren, Dashboard-YAML wirklich
   validieren und Fake-Hass-/CI-Grundlage ergänzen (`IA-005`, `IA-009`,
   `IA-011`).
6. SQLite erst nach Synology-Backup-/Restore-Nachweis aktivieren (`IA-012`).
7. Staging-SMTP / Backup-Restore für Mail-Audit-Daten betrieblich absichern
   (`IA-008`).
8. Tages-Korridorkarte phasenweise beginnen: zunächst Geometriedaten
   Start–Closest–Ende erfassen, sieben Tage prüfen, erst danach die geschützte
   Dashboard-Darstellung bauen (`IA-014`).
9. Folgepaket: ADS-B `seen` / `seen_pos`.
10. Poll-Callback-Latenz: im Smoke regelmäßig 13–19 s bei
   konfiguriertem 15-s-Intervall; funktional stabil, aber Performance-Restpunkt

## Erledigt (Auszug, lokal)

| Release | Thema |
| --- | --- |
| `260816.02` | IMAP-APPEND externer Mails nach `INBOX.Sent`; Append-Fehler fail-open |
| `260816.01` | Fix: Extern-Notify `target` top-level; Behördenempfänger waren wegen verschachteltem `data` nicht erreicht |
| `260815.07` | Dokumentationsrelease: Findings und Implementierungs-Backlog in einer Datei zusammengeführt; nicht deployed |
| `260815.06` | Dokumentationsrelease: Gesamt-Audit priorisiert und Tages-Korridorkarten-Konzept als P2-TODO ausgearbeitet; nicht deployed |
| `260815.05` | Live: Mailtextkorpus auf 204 Varianten erweitert und Qualitätsregeln getestet |
| `260815.03` | Fachparameter in JSON zentralisiert, Referenz ergänzt, Mailbetrieb freigegeben |
| `260815.02` | Slot-Tagesziele auf durchschnittlich 14 verdoppelt; Höhe/Radius unverändert |
| `260815.01` | Live: Sampling 0,8 / Stundenlimit 4; Notify-Payload- und App-Pfad-Fix + Regressionstests |
| `260814.01` | Replay, Klassifizierung, Korridor-/Slot-Policy, Poll-Abdeckung |
| `260810.03` | Miss-Toleranz Bootstrap/Legacy Initial-Poll |
| `260810.02` | ADS-B-Miss-Toleranz (`exit_miss_polls`) |
| `260810.01` | Robuster Mailbetrieb (JSONL-Audit / Outbox / Retry) |
| `260805.xx` | Statistics-Reiter / Charts |
| `260804.xx` | Disposition, Kanäle, Releases-Schema, Repo-Hygiene |
