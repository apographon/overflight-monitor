# Overflight Monitor – Projektstatus

**Stand:** 26.07.2026  
**Produkt:** Overflight Monitor  
**Ziel:** Generischer Überflug-Monitor für Home Assistant

## Aktueller Stand

- Erkennung, Persistenz und Dashboard sind umgesetzt
- Die App läuft als AppDaemon-Integration
- Push-Benachrichtigungen sind über `notify_service` angebunden
- Feedback über den "zu laut"-Button wird über Dashboard/Helper gespeichert und im Verlauf angezeigt
- Die E-Mail-Logik ist konfigurierbar, inkl. Präsenzlogik und Kill-Switch
- Die Doku ist auf generische Beispiele umgestellt

## Bewusst generisch

- Keine persönlichen Namen im Repo
- Keine echten E-Mail-Adressen im Beispielcode
- Keine ortsgebundenen Fachtexte in der Hauptdoku
- Sensible Werte nur in lokaler Konfiguration oder in Secrets

## Nächste Schritte

1. Legacy-Pfade nur dort behalten, wo sie wirklich gebraucht werden
2. Optional: native Home-Assistant-Integration prüfen
3. Optional: weitere HA-Helpers für Komfortfunktionen ergänzen
