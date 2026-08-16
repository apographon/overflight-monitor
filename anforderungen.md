# Overflight Monitor – Anforderungen

**Stand:** 16.08.2026 (`260816.01`, lokal; Extern bis Verifikation aus; live Deploy folgt)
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
| F-07 | Optionale E-Mail-Versandlogik | ✅ `email_action` + Slots/Stichprobe/Kanäle; Textkorpus live in Version 5 mit 204 geprüften Varianten; siehe [email-texte.md](./email-texte.md) |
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
| F-18 | Ausgewählte Laufzeitparameter über verständliche HA-Regler entwerfen, validieren, vorschauen, atomar übernehmen und zurücksetzen | ⏳ P1-TODO; [parameter-ui-todo.md](./parameter-ui-todo.md) |
| F-19 | Historische Korridorüberflüge für genau einen lokalen Kalendertag räumlich darstellen, mit Flugrichtung, konfigurationsbasierten Höhenfarben, Vollständigkeitskennzeichnung und ohne Live-Tracking | ⏳ P2-TODO; Datenvertrag und stufenweises Kartenkonzept in [implementation-audit-todo.md](./implementation-audit-todo.md#6-neues-produkt-todo-tages-korridorkarte) |

## Nicht-funktionale Anforderungen

| ID | Anforderung | Status |
|----|-------------|--------|
| NF-01 | Betrieb ohne lokale Hardware | ✅ |
| NF-02 | Dauerbetrieb im Hintergrund | ✅ |
| NF-03 | Keine harten Orts-/Personendaten im Repo | ✅ Site-Dateien gitignored |
| NF-04 | Secrets nicht committen | ✅ |
| NF-05 | Releases/Doku bei jeder Änderung | ✅ `YYMMDD.NN` + README-Tabelle |
| NF-06 | Laufende Erkennungszustände über AppDaemon-Restarts ohne Verlust oder Doppelarchivierung erhalten | ⚠️ P1-TODO IA-003 |
| NF-07 | Produktivrelease aus Git, Installer und dokumentiertem Konfigurationsvertrag reproduzierbar herstellen | ⚠️ P1-TODO IA-001/IA-002 |
| NF-08 | 15-s-Erkennungspfad von langsamer Archiv-/Statistikarbeit entkoppeln | ⚠️ P1-TODO IA-004 |

## Aktueller Fokus

- AppDaemon stabil; Doku und Releases-Tabelle aktuell halten
- Mailbetrieb und ADS-B-Miss-Toleranz produktiv aktiv und verifiziert
- P1-Konzept für zentrale UI-Parameter offen; keine Implementierung oder
  produktive Helper angelegt
- Konsolidierter Implementierungs-Backlog mit Priorität, Aufwand, Gefahr und
  Rollout in [implementation-audit-todo.md](./implementation-audit-todo.md)
- P2-Konzept für eine historische Tages-Korridorkarte; Start-/End-Geometrie
  wird noch nicht persistiert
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
- Aktiven `apps/apps.yaml`-Pfad mit Installer-/Testvertrag vereinheitlichen
- Poll-/Statistikpfad skalieren und Mail-Problemsensor reconciliieren
- Staging-SMTP / Backup-Restore für Mail-Audit-Daten
- ADS-B `seen`/`seen_pos`-Bewertung (Folgepaket)
- Zentrale Parameter-UI gemäß [parameter-ui-todo.md](./parameter-ui-todo.md)
- Tages-Korridorkarte gemäß
  [implementation-audit-todo.md](./implementation-audit-todo.md#6-neues-produkt-todo-tages-korridorkarte)
- Langfristig: native HA-Integration prüfen
