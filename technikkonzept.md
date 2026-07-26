# Overflight Monitor – Technikkonzept

**Stand:** 26.07.2026  
**Zielplattform:** Home Assistant mit AppDaemon

## Architektur

Der Overflight Monitor ist eine AppDaemon-App, die in regelmäßigen Abständen ADS-B-Daten abruft, Überflüge identifiziert, die Ereignisse speichert und sie in Home Assistant verfügbar macht. OpenSky wird zur späteren Anreicherung genutzt, wenn zusätzliche Flugrouten-Informationen verfügbar sind.

## Kernbausteine

- Polling im konfigurierbaren Intervall
- Deduplication über ICAO24 und Zeitfenster
- Persistente Speicherung der Überflüge
- Optionaler Alert- und E-Mail-Versand
- Dashboard- und Helper-Integration in Home Assistant

## Konfigurationsprinzip

Alle standort- und personenspezifischen Werte liegen in der lokalen `config.json` oder in Home-Assistant-Secrets. Im Repository bleiben nur generische Beispielwerte.

## Datenfluss

1. ADS-B liefert Live-Positionen.
2. Die App prüft Radius, Höhe und weitere Schwellen.
3. Relevante Überflüge werden gespeichert.
4. Optional werden Notifications oder E-Mails ausgelöst.
5. Das Dashboard zeigt Zustand und Verlauf an.

## Betriebsregeln

- Keine harten Ortswerte im Code
- Keine privaten Absender- oder Empfängerdaten in der Doku
- Legacy-Kompatibilität nur über separate Shim-Dateien
