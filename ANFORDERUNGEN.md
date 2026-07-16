# Overflight Monitor – Anforderungsdokument

**Stand:** 16.07.2026  
**Projekt:** Überflug-Erkennung in hörbarem Abstand über einem konfigurierbaren Standort  
**Zielplattform:** Home Assistant  
**Umsetzungsstand:** siehe [projektstatus.md](./projektstatus.md)

> Historischer Referenzfall: Poing / EDDM. Der Code ist standortunabhängig (`location`, `reference_airport` in der Config).

---

## 1. Ziel

Automatische Erkennung und Protokollierung von Flugzeugen, die in **hörbarer Entfernung** über dem Beobachterstandort fliegen. Das System läuft als Teil der **Home-Assistant**-Installation (aktuell: AppDaemon).

---

## 2. Funktionale Anforderungen

### 2.1 Flugzeug-Erkennung

| ID | Anforderung | Status |
|----|-------------|--------|
| F-01 | Erkennung in hörbarer Entfernung über dem Standort | ✅ umgesetzt |
| F-02 | Standort konfigurierbar (Referenzinstallation: Poing) | ✅ `location` in Config |
| F-03 | „Hörbarer Abstand“ konkretisieren (Radius / Korridor) | ✅ Radius + Kalibrierungs-Schwellen |

### 2.2 Fokus: kommerzieller / Referenzflughafen-Verkehr

| ID | Anforderung | Status |
|----|-------------|--------|
| F-04 | Schwerpunkt kommerzielle Flugzeuge | ✅ Filter Kleinflugzeuge optional |
| F-05 | Optional Bezug zum Referenzflughafen (z. B. EDDM) | ✅ Heuristik + Statistik; kein Pflichtfilter |
| F-06 | Andere Typen nicht primär | ✅ konfigurierbar |

### 2.3 Datenspeicherung

| ID | Anforderung | Status |
|----|-------------|--------|
| F-07 | Persistenz der Überflugdaten | ✅ HA-Storage + Attribute |
| F-08…F-09 | Dedup / Closest Approach | ✅ |
| F-10 | E-Mail-Flag nach Versand | ⚠️ vorbereitet / ❌ echter Versand offen |

Mindestfelder u. a.: Zeit, Route, Geschwindigkeit, Höhe, Typ, optional E-Mail-Flag.

### 2.4 E-Mail-Benachrichtigungen bei Schwellenwerten

| ID | Anforderung | Status |
|----|-------------|--------|
| F-11 | E-Mail bei Schwellenwerten, frühestens ~10 min nach Überflug-Ende | ❌ ToDo |
| F-12 | Konfigurierbare Regeln | ✅ `alert_rules` (Alerts live; Mail noch nicht) |
| F-13 | Höchstens eine E-Mail pro Überflug/Regelwerk | ❌ ToDo (mit Flag) |
| F-14…F-16 | Inhalt, SMTP über HA `notify` | ❌ ToDo |

**Aktuell:** Alerts erzeugen HA-Events und `last_alert`-Sensor; E-Mail ist deaktiviert (`email.enabled: false`).

### 2.5 Home Assistant / Dashboard

| ID | Anforderung | Status |
|----|-------------|--------|
| F-17…F-20 | Anzeige / Betrieb in HA | ✅ AppDaemon + Dashboard |

### 2.6 Mobile Rückmeldung & Schwellenwert-Kalibrierung

| ID | Anforderung | Status |
|----|-------------|--------|
| F-21 | Push auf Smartphone (optional Watch) | ❌ ToDo (`notify_service`) |
| F-22 | Aktions-Buttons „Zu laut“ / „OK“ | ❌ ToDo |
| F-23…F-25 | Feedback speichern & Kalibrierung | ❌ ToDo |

---

## 3. Nicht-funktionale Anforderungen

| ID | Anforderung | Status |
|----|-------------|--------|
| NF-01 | Betrieb mit Home Assistant | ✅ AppDaemon |
| NF-02 | Dauerhaft im Hintergrund | ✅ |
| NF-03 | Ressourcenschonend | ✅ Poll 15 s, lazy OpenSky |

---

## 4. Offene Punkte

Aktuelle ToDo-Liste: **[projektstatus.md §4](./projektstatus.md)**.

Kurz:
- Companion-Push + „Zu laut“/„OK“
- Echter E-Mail-Versand (SMTP)
- Feinkalibrierung der Schwellen aus Feedback
- Optional später: native Custom Integration

---

## 5. Kurzfassung

> Überflüge erkennen und in HA führen. **Live:** Erkennung, Archiv, Dashboard, Alert-Logik. **Offen:** Push-Notifications, Feedback-Kalibrierung, echter E-Mail-Versand. Details: [projektstatus.md](./projektstatus.md).
