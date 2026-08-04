# Overflight Monitor – Anforderungen

**Stand:** 04.08.2026 (`260804.07`)  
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
| F-08 | Versandeinschränkung über Freigabe + Kanäle (+ optional Präsenz) | ✅ Master/Intern/Extern fail-closed; Präsenz `always` oder `home_only` |
| F-09 | Home-Assistant-Dashboard zur Übersicht | ✅ produktiv (Poing-Air); Versionssensor live |
| F-10 | Feedback für spätere Kalibrierung | ✅ `manual_feedback_*` am Flug |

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
- E-Mail-Policy (`email_action`, Sample-Quote, Kanäle) konfigurierbar halten
- SQLite erst nach Backup-Nachweis

## Dashboard- / E-Mail-Details

- Distanz max. 1 Nachkommastelle; Höhen mit deutschem Tausenderpunkt
- Bodies: Fließtext `{callsign}` / `{date}` / `{time}` / `{altitude_ft}`
- Betreff ohne Rufzeichen; Footer nur Kontakt
- Entities: `sensor.overflight_monitor_*`,
  `input_button.overflight_monitor_hat_gestort`
- Kalibrierungs-Schwellen (`calibration.*`) = lokale Heuristik, dokumentiert in
  [technikkonzept.md](./technikkonzept.md)

## Offene Punkte

- Miss-Toleranz, Enrichment-Fairness, Archiv-Migration, CI (Findings-Audit)
- Langfristig: native HA-Integration prüfen
