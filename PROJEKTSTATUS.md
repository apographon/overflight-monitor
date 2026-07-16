# Overflight Monitor – Projektstatus

**Stand:** 16.07.2026  
**Produktname:** Overflight Monitor (früher *PoingAir*)  
**Live-Referenzinstallation:** Home Assistant mit AppDaemon, Entities `sensor.poingair_*` (Legacy-Shim)

---

## 1. Idee & Ziel (in einem Satz)

Flugzeuge in hörbarem Abstand über einem **konfigurierbaren Standort** erkennen, speichern und in **Home Assistant** anzeigen – bei Schwellenwerten alarmieren und später per Feedback („zu laut“) kalibrieren.

| Baustein | Inhalt |
|----------|--------|
| Live-Erkennung | adsb.lol (Poll ~15 s) |
| Routen-Anreicherung | OpenSky (lazy, Korridor-Flüge) |
| Betrieb | AppDaemon auf Home Assistant |
| Ort / Flughafen | `location` + `reference_airport` in `config.json` (nicht hardcoded) |

---

## 2. Projektphase (aktuell)

| Phase | Status | Beschreibung |
|-------|--------|--------------|
| Anforderungen | ✅ | [anforderungen.md](./anforderungen.md) |
| Datenquellen / Technikkonzept | ✅ | Analyse + Konzept |
| Engine + AppDaemon auf HA | ✅ **live** | 24/7 Poll, Sensoren, Archiv, Dashboard `poing-air` |
| Generik / Rename | ✅ | Kein hart codierter Ort; Secrets gitignored |
| Lokaler Mac-PoC | 🗑️ entfernt | Kein separates Mac-Skript mehr; Engine nur unter `appdaemon/` |
| Echter E-Mail-Versand | ❌ offen | Nur Simulation / Flag-Logik vorbereitet |
| HA Companion Push | ❌ offen | `notify_service` derzeit leer |
| Feedback „Zu laut“ / Kalibrierung | ❌ offen | Konzept vorhanden, nicht gebaut |
| Native Custom Integration | ⏸ optional | AppDaemon ist der aktuelle Weg |

---

## 3. Was bereits läuft (HA)

- Erkennung, Closest Approach, Archiv in HA-Storage
- Sensoren: aktiv, geloggt, Korridor, Trend, letzter Flug, letzter Alarm (`last_run`)
- Live-Karte (`device_tracker` + Zone)
- Alert-Regeln → Event + `sensor.*_last_alert` (ohne Push, solange kein Notify)
- Lazy OpenSky-Anreicherung (Korridor, Rate-Limit-bewusst)
- Dashboard: Status inkl. **Last Run**, Karte, Korridor-Liste, Verlauf

---

## 4. Offene ToDos (priorisiert)

### A – Home Assistant Notification (nächster sinnvoller Schritt)

| # | ToDo | Details |
|---|------|---------|
| T-01 | `notify_service` setzen | z. B. `notify.mobile_app_…` in `apps.yaml` |
| T-02 | Push bei ALERT testen | App feuert bereits `*_alert` + optional `notify` |
| T-03 | Actionable Notification | Buttons **„Zu laut“** / **„OK“** (F-21…F-25) |
| T-04 | Feedback speichern | Rückmeldung → Archiv / Helper zur Kalibrierung |

### B – E-Mail-Versand

| # | ToDo | Details |
|---|------|---------|
| T-05 | HA SMTP / `notify.smtp` | Empfänger, Absender |
| T-06 | Echten Versand anbinden | Statt Simulation; `email.enabled: true` |
| T-07 | 10-min-Nachgang nutzen | Anreicherung vor Mail (F-11) |
| T-08 | `email_sent`-Flag | Pro Überflug höchstens eine Mail (F-10/F-13) |

### C – Produkt / Betrieb

| # | ToDo | Details |
|---|------|---------|
| T-09 | Schwellen kalibrieren | Aus Hör-Feedback / Korridor-Statistik |
| T-10 | Git Remote + erster Push | Repo lokal initiiert; Secrets nicht committen |
| T-11 | Optional: Native Integration | Nur wenn AppDaemon langfristig nicht reicht |

---

## 5. Getroffene Entscheidungen

| # | Entscheidung | Details |
|---|--------------|---------|
| D-01 | Standort konfigurierbar | `config.json` → `location` (Referenzinstanz: Poing) |
| D-02 | Keine Hardware | Kein RTL-SDR |
| D-03 | Datenquellen | adsb.lol + OpenSky |
| D-04 | Poll 15 s | Ausreichend für Überflug-Erkennung |
| D-05 | HA-Betrieb | **AppDaemon** |
| D-06 | Persistenz | HA `.storage` + Recorder-Sensoren |
| D-07 | E-Mails später | `email.enabled: false`; Push zuerst |
| D-08 | Kein Pflicht-MUC-Filter | Alle Überflüge im Radius; Referenzflughafen optional |
| D-09 | Generisches Repo | Overflight Monitor; PoingAir = Legacy-Shim |
| D-10 | Kein Mac-PoC mehr | Engine nur im AppDaemon-Baum |

---

## 6. Kurz-Roadmap

```
✅ Engine + AppDaemon live (Erkennung, Dashboard, Alerts ohne Push)
   ↓
→  T-01/T-02  Companion-Push bei ALERT
→  T-03/T-04  „Zu laut“ / „OK“ + Speicherung
→  T-09       Schwellen aus Feedback anpassen
→  T-05…T-08  optional echter E-Mail-Versand
→  T-11       optional native Integration
```

---

## 7. Dokumenten-Index

| Datei | Rolle |
|-------|--------|
| [readme.md](./readme.md) | Einstieg, Struktur |
| **projektstatus.md** | **Dieses Dokument – Stand & ToDos** |
| [anforderungen.md](./anforderungen.md) | Was das System können soll (F-xx) |
| [technikkonzept.md](./technikkonzept.md) | Architektur |
| [installation-appdaemon.md](./installation-appdaemon.md) | HA installieren |
| [appdaemon/readme.md](./appdaemon/readme.md) | AppDaemon-Kurzübersicht |

---

## 8. Kurzfassung

> **Ziel:** Hörbare Überflüge erkennen, in HA zeigen, bei Bedarf melden und kalibrieren.  
> **Jetzt:** AppDaemon live, generische Config, Dashboard mit Last Run.  
> **Offen:** Companion-Push, Feedback „Zu laut“, echter E-Mail-Versand.
