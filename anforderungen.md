# Overflight Monitor – Anforderungen

**Stand:** 26.07.2026  
**Projekt:** Überflug-Erkennung über einem konfigurierbaren Beobachtungsstandort  
**Zielplattform:** Home Assistant

## Ziel

Das System erkennt und protokolliert Flugzeuge in hörbarer Nähe, speichert die Ereignisse dauerhaft und stellt sie in Home Assistant bereit. Optional können Benachrichtigungen, E-Mails und Feedback-Mechanismen ergänzt werden.

## Funktionale Anforderungen

| ID | Anforderung | Status |
|----|-------------|--------|
| F-01 | Flugzeuge im konfigurierbaren Radius erkennen | ✅ |
| F-02 | Standort und Referenzflughafen per Config setzen | ✅ |
| F-03 | Erkennung von Nähe, Höhe und Korridor | ✅ |
| F-04 | Überflüge persistent speichern | ✅ |
| F-05 | Schwellenwert-basierte Alerts | ✅ |
| F-06 | Optionale Push-Benachrichtigungen | ⏳ |
| F-07 | Optionale E-Mail-Versandlogik | ✅ |
| F-08 | Versandeinschränkung über Präsenz/Kill-Switch | ✅ |
| F-09 | Home-Assistant-Dashboard zur Übersicht | ✅ |
| F-10 | Feedback für spätere Kalibrierung | ⏳ |

## Nicht-funktionale Anforderungen

| ID | Anforderung | Status |
|----|-------------|--------|
| NF-01 | Betrieb ohne lokale Hardware | ✅ |
| NF-02 | Dauerbetrieb im Hintergrund | ✅ |
| NF-03 | Konfiguration ohne harte Orts- oder Personendaten im Repo | ✅ |
| NF-04 | Secrets nicht im Code oder in Doku committen | ✅ |

## Aktueller Fokus

- AppDaemon-Betrieb stabil halten
- Dashboard und Kill-Switch sauber nutzbar machen
- E-Mail-Logik konfigurierbar halten
- Doku und Beispiele generisch halten

## Offene Punkte

- Push-Interaktionen mit Rückmeldung
- Feinkalibrierung der Schwellen auf Basis von Nutzungsdaten
- Langfristig prüfen, ob eine native Home-Assistant-Integration sinnvoll ist
