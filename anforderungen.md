# Overflight Monitor – Anforderungen

**Stand:** 14.08.2026 (`260814.01`)
**Projekt:** Überflug-Erkennung über einem konfigurierbaren Beobachtungsstandort
**Zielplattform:** Home Assistant

## Ziel

Das System erkennt und protokolliert Flugzeuge in hörbarer Nähe, speichert die
Ereignisse dauerhaft und stellt sie in Home Assistant bereit. Optional:
kontrollierte E-Mails und ein „zu laut“-Feedback-Button.

## Funktionale Anforderungen

| ID | Anforderung | Status |
|----|-------------|--------|
| F-01 | Flugzeuge im konfigurierbaren Radius erkennen | ✅ |
| F-02 | Standort und Referenzflughafen per Config setzen | ✅ |
| F-03 | Erkennung von Nähe, Höhe und Korridor | ✅ |
| F-04 | Überflüge persistent speichern | ⚠️ HA-`.storage` live; SQLite lokal ok, Host-Backup/Restore offen |
| F-05 | Schwellenwert-basierte Alerts | ✅ |
| F-06 | Optionale Push-Benachrichtigungen | ❌ gestrichen — E-Mail reicht |
| F-07 | Optionale E-Mail-Versandlogik | ✅ `email_action` + Slots/Stichprobe/Kanäle; siehe [email-texte.md](./email-texte.md) |
| F-08 | Versandeinschränkung über Freigabe + Kanäle (+ optional Präsenz) | ✅ Master + Extern/Intern; Intern allein = `Nur Intern:`-Test; Extern+Intern = BCC; kein Backlog bei Re-Enable |
| F-09 | Home-Assistant-Dashboard zur Übersicht | ✅ produktiv (Overflight Monitor); Versionssensor live |
| F-10 | Feedback für spätere Kalibrierung | ✅ `manual_feedback_*` am Flug |
| F-11 | Statistik-Auswertung (Stunde/WD/KW/Höhe) aus Archiv | ✅ Reiter Statistics + `sensor.overflight_monitor_statistics` |
| F-12 | Robuster Mailbetrieb (Audit, Idempotenz, Retry) | ✅ JSONL-Audit + Outbox; Zielbild [email-betrieb-zielbild.md](./email-betrieb-zielbild.md) (`260810.01`) |
| F-13 | ADS-B-Miss-Toleranz vor Überflug-Abschluss | ✅ `detection.exit_miss_polls` (Default 3); Providerfehler zählen nicht; Initial-Poll aktualisiert Legacy-Datensätze (`260810.02`/`.03`) |
| F-14 | Sichere Flugzeugklassifizierung für Mail | ✅ Nur bekannte zivile Airliner/Business-Flugzeuge; Kleinflugzeug/Heli/Segler/Militär/Unbekannt fail-closed (`260814.01`) |
| F-15 | Reproduzierbarer Entscheidungs-Replay ohne Seiteneffekt | ✅ Engine-Funktion + CLI, keine Notify-/Audit-/Archivschreibpfade (`260814.01`) |
| F-16 | ADS-B-Datenabdeckung und Lücken ausweisen | ✅ Tagesledger + Last-Run-/Dashboard-Attribute (`260814.01`) |
| F-17 | Äußeren Niedrigflugbereich beobachten | ✅ 12 km / 5.000 ft separat gezählt, ohne eigene Mailregel (`260814.01`) |

## Nicht-funktionale Anforderungen

| ID | Anforderung | Status |
|----|-------------|--------|
| NF-01 | Betrieb ohne lokale Hardware | ✅ |
| NF-02 | Dauerbetrieb im Hintergrund | ✅ |
| NF-03 | Keine harten Orts-/Personendaten im Repo | ✅ Site-Dateien gitignored |
| NF-04 | Secrets nicht committen | ✅ |
| NF-05 | Releases/Doku bei jeder Änderung | ✅ `YYMMDD.NN` + README-Tabelle |

## Aktueller Fokus

- AppDaemon stabil; Doku und Releases-Tabelle aktuell halten
- Mailbetrieb (`260810.01`) und ADS-B-Miss-Toleranz (`260810.02`/`.03`) lokal
  abgeschlossen; Prod-Deploy offen
- SQLite erst nach Backup-Nachweis

## Dashboard- / E-Mail-Details

- Distanz max. 1 Nachkommastelle; Höhen mit deutschem Tausenderpunkt
- Bodies: Fließtext `{callsign}` / `{date}` / `{time}` / `{altitude_ft}`
- Betreff ohne Rufzeichen; Footer nur Kontakt
- Entities: `sensor.overflight_monitor_*`,
  `input_button.overflight_monitor_hat_gestort`
- Reiter **Statistics** (`/overflight-monitor/statistics`): ApexCharts aus
  Archiv-Aggregation (Stunde, Wochentag, Heatmap, KW, Höhenbänder)
- Kalibrierungs-Schwellen (`calibration.*`) = lokale Heuristik, dokumentiert in
  [technikkonzept.md](./technikkonzept.md)
- Mail-Audit: lokale JSONL-Dateien unter App-`data/email-audit/`; HA erhält
  nur kompakte Ops-Projektion (kein Subject/Body)
- Detection: `detection.exit_miss_polls` (Default 3) — siehe
  [technikkonzept.md](./technikkonzept.md)
- Mail-Geometrie: Core 4 km / 10.000 ft; unter 7.000 ft höhere
  Auswahlwahrscheinlichkeit; sechs Slot-Ziele und gejitterter Mindestabstand
- Poll-Qualität: `paths.poll_coverage` und Diagnoseattribute am Last-Run-Sensor

## Offene Punkte

- Enrichment-Fairness, Archiv-Migration, CI, Neustart-Persistenz (Findings)
- Staging-SMTP / Backup-Restore für Mail-Audit-Daten
- ADS-B `seen`/`seen_pos`-Bewertung (Folgepaket)
- Langfristig: native HA-Integration prüfen
