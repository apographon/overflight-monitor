# Overflight Monitor – Analyse öffentlicher Datenquellen

**Stand:** 15.07.2026 (Hintergrundanalyse) · **Betrieb:** [projektstatus.md](./projektstatus.md)  
**Bezug:** [anforderungen.md](./anforderungen.md)  
**Referenzstandort der Analyse:** Poing (Code ist generisch)

> Aktueller Betriebsweg: **AppDaemon** + adsb.lol + OpenSky (lazy).

---

## 1. Zusammenfassung

| Bewertung | Ergebnis |
|-----------|----------|
| **Grundsätzlich machbar?** | Ja – mit **Kombination mehrerer Quellen** |
| **Eine Quelle reicht?** | Nein |
| **Beste Basis** | **adsb.lol** (Live-Position) + **Routen-Anreicherung** (Callsign/Flug-ID) |
| **Größte Lücke** | Abflug/Zielflughafen in Echtzeit – oft unvollständig oder verzögert |
| **München-Filter** | Nur bedingt zuverlässig über öffentliche APIs |

**Kernempfehlung:** Live-Erkennung über **adsb.lol** (Radius-Abfrage um Poing), Anreicherung von Flugzeugtyp und Route über **Callsign-Lookup**, Speicherung und E-Mail-Logik in **Home Assistant** (REST-Sensor + Automationen oder AppDaemon/Python).

---

## 2. Benötigte Daten vs. Quellen

| Anforderung | adsb.lol | OpenSky (Live) | OpenSky (Flights) | adsbdb | Lokaler ADS-B-Empfänger |
|-------------|:--------:|:--------------:|:-----------------:|:------:|:-----------------------:|
| Datum & Uhrzeit Überflug | ✅ | ✅ | ⚠️ | ❌ | ✅ |
| Entfernung zum Standort | ✅ | ✅ (berechnen) | ❌ | ❌ | ✅ |
| Höhe | ✅ | ✅ | ❌ | ❌ | ✅ |
| Geschwindigkeit | ✅ | ✅ | ❌ | ❌ | ✅ |
| Flugzeugtyp (z. B. A320) | ✅ | ⚠️ nur Kategorie | ❌ | ✅ | ✅ (mit DB) |
| Abflugsflughafen | ❌ | ❌ | ⚠️ | ⚠️ | ❌ |
| Zielflughafen | ❌ | ❌ | ⚠️ | ⚠️ | ❌ |
| München-Bezug (EDDM) | ⚠️ | ❌ | ⚠️ | ⚠️ | ⚠️ |
| Echtzeit (< 30 s) | ✅ | ⚠️ | ❌ | – | ✅ |
| Home Assistant | ⚠️ custom | ✅ Integration | ⚠️ custom | ⚠️ custom | ✅ Add-ons |

Legende: ✅ gut · ⚠️ eingeschränkt · ❌ nicht verfügbar

---

## 3. Live-Test (15.07.2026, ~11:23 MESZ)

### 3.1 adsb.lol – Flugzeuge im Umkreis von 15–20 km

**Endpoint:** `GET https://api.adsb.lol/v2/lat/48.17/lon/11.71/dist/15`

| Ergebnis | Wert |
|----------|------|
| Flugzeuge gefunden | 16–23 |
| Felder verfügbar | `hex`, `flight`, `lat`, `lon`, `alt_baro`, `gs`, `t` (Typ), `dst` (km), `r` (Reg.), `category` |
| Route/Abflug/Ziel | `route: null` (nicht in Live-API) |

**Beispiel (Auszug):**

| Callsign | Typ | Höhe (ft) | GS (kn) | Entfernung |
|----------|-----|-----------|---------|------------|
| LHX6UW | A20N | 6.475 | 275 | 4,9 km |
| TAR893 | A320 | 3.250 | 166 | 9,9 km |
| LOT3YM | B38M | 37.000 | 490 | 6,1 km |
| EXS76T | A21N | 35.025 | 510 | 3,7 km |

→ **Position, Höhe, Geschwindigkeit, Entfernung und Flugzeugtyp** sind in Echtzeit verfügbar.

### 3.2 OpenSky – Live-State-Vektoren

**Endpoint:** `GET /api/states/all?lamin=…&lamax=…&lomin=…&lomax=…`

| Ergebnis | Wert |
|----------|------|
| Flugzeuge in Bounding Box | 4–6 |
| Felder | Position, Höhe, Geschwindigkeit, Callsign, ICAO24, grobe Kategorie (0–20) |
| Flugzeugtyp (A320 etc.) | ❌ nicht enthalten |
| Abflug/Ziel | ❌ nicht in State-Vektoren |

### 3.3 OpenSky – Flug-Endpoint (Abflug/Ziel)

**Endpoint:** `GET /api/flights/all?begin=…&end=…` (letzte 2 h)

| Ergebnis | Wert |
|----------|------|
| Flüge gesamt | ~233 |
| Davon EDDM-bezogen | 2 |
| Felder | `estDepartureAirport`, `estArrivalAirport`, `callsign`, `icao24`, `firstSeen`, `lastSeen` |

**Problem:** Flugzeuge, die zum Testzeitpunkt direkt über Poing flogen (z. B. LHX6UW, TAR893), waren **nicht** in den Flugdatensätzen enthalten. Abflug/Ziel werden bei OpenSky aus ADS-B-Tracks **abgeleitet** und sind oft erst später verfügbar – ungeeignet für sofortige Echtzeit-Zuordnung.

### 3.4 adsbdb – Routen & Flugzeugdatenbank

**Endpoint:** `GET https://api.adsbdb.com/v1/callsign/{CALLSIGN}`

| Ergebnis | Wert |
|----------|------|
| Status beim Test | ❌ API liefert 301-Redirect auf Website (keine JSON-Daten) |
| Dokumentiert | Abflug/Ziel per Callsign, Flugzeugtyp per Mode-S |

→ Theoretisch ideal zur Anreicherung, **aktuell aber nicht zuverlässig nutzbar**. Vor Implementierung erneut prüfen.

---

## 4. Detaillierte Quellenbewertung

### 4.1 adsb.lol ⭐ Empfohlen als Primärquelle

| | |
|---|---|
| **Typ** | Community-ADS-B-Aggregator (Open Data, ODbL) |
| **API** | [api.adsb.lol/docs](https://api.adsb.lol/docs) |
| **Kosten** | Kostenlos (Rate Limits dynamisch; künftig API-Key für Feeder) |
| **Abdeckung Poing** | Gut – beim Test 16+ Flugzeuge im 15-km-Radius |
| **Stärken** | Echtzeit, Entfernung (`dst`), Flugzeugtyp (`t`), Geschwindigkeit, Höhe, Registration |
| **Schwächen** | Keine Abflug/Ziel-Route in Live-Response; Rate Limits können zunehmen |
| **HA-Eignung** | REST-Sensor oder Python/AppDaemon mit 5–10 s Intervall |

**Relevante Endpoints:**

- `/v2/lat/{lat}/lon/{lon}/dist/{radius}` – Flugzeuge im Radius (km)
- `/v2/hex/{icao24}` – Detaildaten zu einem Flugzeug

---

### 4.2 OpenSky Network ⭐ Ergänzend / HA-Integration vorhanden

| | |
|---|---|
| **Typ** | Forschungsnetzwerk, REST-API |
| **API** | [openskynetwork.github.io/opensky-api](https://openskynetwork.github.io/opensky-api/) |
| **Kosten** | Kostenlos für nicht-kommerzielle Nutzung; OAuth2-Client ab 2026 |
| **HA-Integration** | ✅ [OpenSky Integration](https://www.home-assistant.io/integrations/opensky/) – Events `opensky_entry` / `opensky_exit` |
| **Stärken** | Offizielle HA-Integration; Bounding-Box-Abfragen; Flug-Endpoint mit geschätzten Airports |
| **Schwächen** | Standard-Polling **15 Minuten** (zu langsam für „hörbarer Überflug“); kein Flugzeugtyp; Live-Flugdatensätze unvollständig |
| **Rate Limits** | 400 Credits/Tag (anonym), mehr mit Account/Feeder |

**Fazit:** Für E-Mail-Schwellenwerte und Datenbank **allein ungeeignet** (Polling zu langsam, Typ fehlt). Als Ergänzung für historische Auswertung oder nachträgliche Airport-Zuordnung sinnvoll.

---

### 4.3 adsbdb – Routen & Metadaten ⚠️ Derzeit problematisch

| | |
|---|---|
| **Typ** | Öffentliche Aircraft-/Route-Datenbank |
| **API** | `api.adsbdb.com/v1/…` |
| **Kosten** | Kostenlos |
| **Stärken** | Liefert laut Doku `origin`/`destination` (ICAO/IATA) und `icao_type` |
| **Schwächen** | Beim Live-Test nicht erreichbar (Redirect); Routen basieren auf statischen Flugplan-Daten – Callsign muss bekannt sein; Abdeckung lückenhaft |
| **München-Filter** | Möglich, wenn Route bekannt: `origin.icao_code == EDDM` oder `destination.icao_code == EDDM` |

**Fazit:** Wichtige Ergänzungsquelle für Abflug/Ziel – **Verfügbarkeit vor Projektstart verifizieren**, Fallback einplanen.

---

### 4.4 Lokaler ADS-B-Empfänger (RTL-SDR + dump1090/readsb) ⭐ Optional, beste Qualität

| | |
|---|---|
| **Typ** | Eigener Empfänger vor Ort (~30–50 € Hardware) |
| **Software** | dump1090-fa, readsb, tar1090 |
| **HA-Anbindung** | Add-on [ADS-B Multi Portal Feeder](https://github.com/MaxWinterstein/homeassistant-addons), [ha-airspace](https://github.com/ifnull/ha-airspace) (MQTT) |
| **Stärken** | Niedrigste Latenz, unabhängig von Cloud-Rate-Limits, beste Entfernungsgenauigkeit |
| **Schwächen** | Hardware nötig; Antenne mit freiem Himmel; Abflug/Ziel weiterhin extern anreichern; RTL-SDR V4 hat Probleme auf Home Assistant Green (externer Decoder empfohlen) |
| **Reichweite** | Typisch 50–250 km je nach Antenne – für Poing/MUC-Anflüge sehr gut |

**Fazit:** Langfristig **beste Lösung** für zuverlässige Überflug-Erkennung; kann parallel zu adsb.lol als Fallback dienen.

---

### 4.5 Kommerzielle APIs (Kurzüberblick)

| Quelle | Abflug/Ziel | Live-Position | Kosten | Eignung |
|--------|:-----------:|:-------------:|--------|---------|
| **Aviationstack** | ✅ | ✅ | Free: 100 Req/Monat | ❌ viel zu wenig für Polling |
| **FlightAware AeroAPI** | ✅ | ✅ | Kostenpflichtig | ✅ gut, aber nicht „öffentlich/kostenlos“ |
| **FlightRadar24** | ✅ | ✅ | Kein freier API-Zugang | ❌ |
| **ADSBexchange (rapidapi)** | ⚠️ | ✅ | Eingeschränkt | ⚠️ ähnlich adsb.lol |

→ Für ein privates HA-Projekt ohne Budget sind **kostenlose Community-Quellen** der richtige Weg.

---

## 5. München-Filter (EDDM/MUC) – Realistische Einschätzung

Der Fokus auf **kommerzielle Flüge zum/vom Flughafen München** ist über öffentliche APIs **nur näherungsweise** umsetzbar:

| Methode | Zuverlässigkeit | Anmerkung |
|---------|:---------------:|-----------|
| `estDepartureAirport` / `estArrivalAirport == EDDM` (OpenSky) | ⚠️ mittel | Oft `null` oder erst später verfügbar |
| Callsign-Route via adsbdb | ⚠️ mittel | Abhängig von API-Verfügbarkeit und Flugplan-DB |
| Flughöhe + Entfernung zu EDDM + Sinkflug | ⚠️ mittel | Heuristik für Anflüge (z. B. `< 10.000 ft`, Richtung MUC) |
| Kategorie A3 (große Verkehrsmaschine) | ⚠️ grob | Filtert grob kommerziell, nicht MUC-spezifisch |
| Alle Überflüge speichern, MUC nachträglich anreichern | ✅ hoch | Pragmatischster Ansatz |

**Empfehlung:** Alle Überflüge im hörnbaren Radius erfassen; MUC-Bezug als **angereichertes Feld** (`muc_related: true/false/unknown`) speichern und nachträglich aktualisieren.

---

## 6. Eignung für Home Assistant

| Komponente | Umsetzung |
|------------|-----------|
| **Datenerfassung** | REST-Sensor oder AppDaemon/Python-Skript (Polling adsb.lol alle 5–10 s) |
| **Entfernungsberechnung** | adsb.lol liefert `dst`; alternativ Haversine in Template |
| **Datenbank** | SQLite (AppDaemon / Python Script) oder MariaDB/PostgreSQL (Recorder) oder InfluxDB |
| **Schwellenwert-Logik** | HA-Automation oder Python (Entfernung, Höhe, GS, Typ) |
| **E-Mail** | HA `notify` + SMTP-Integration |
| **E-Mail-Flag** | In eigener DB-Tabelle (`email_sent BOOLEAN`) |
| **Bestehende Integration** | OpenSky-Integration allein **nicht ausreichend** |

---

## 7. Empfohlene Architektur

```
┌─────────────────┐     ┌──────────────────┐     ┌─────────────────┐
│  adsb.lol API   │────▶│  PoingAir        │────▶│  SQLite / DB    │
│  (Live-Position)│     │  Service (HA)    │     │  (Überflüge)    │
└─────────────────┘     │                  │     └─────────────────┘
                        │  - Deduplizierung│
┌─────────────────┐     │  - Schwellwerte  │     ┌─────────────────┐
│  adsbdb /       │────▶│  - MUC-Filter    │────▶│  HA notify      │
│  OpenSky Flights│     │  - E-Mail-Flag   │     │  (SMTP/E-Mail)  │
│  (Route-Anreich.)│    └──────────────────┘     └─────────────────┘
└─────────────────┘
        optional
┌─────────────────┐
│  Lokaler RTL-SDR│
│  (dump1090)     │
└─────────────────┘
```

---

## 8. Fazit & nächste Schritte

### Was funktioniert gut
- **Live-Erkennung** von Flugzeugen in hörbarem Abstand über Poing (adsb.lol: 3–10 km typisch)
- **Höhe, Geschwindigkeit, Flugzeugtyp, Entfernung** – vollständig über adsb.lol
- **E-Mail bei Schwellenwerten** – technisch in HA gut umsetzbar
- **Datenbank mit E-Mail-Flag** – eigenes Schema, unabhängig von Quellen

### Was eingeschränkt ist
- **Abflug/Zielflughafen** – nicht direkt in Live-ADS-B; Anreicherung nötig, oft verzögert oder unvollständig
- **München-Filter** – nur heuristisch oder mit Verzögerung zuverlässig
- **adsbdb** – beim Test nicht erreichbar; vor Produktivbetrieb prüfen

### Empfohlene Reihenfolge
1. PoingAir-Service mit **adsb.lol** als Primärquelle prototypen
2. **adsbdb** / OpenSky Flights für Routen-Anreicherung integrieren (mit Fallback)
3. SQLite-Datenbank + E-Mail-Automation in HA
4. Optional: **RTL-SDR-Empfänger** für höhere Zuverlässigkeit
5. Schwellenwerte und MUC-Heuristik kalibrieren (z. B. „hörbar“ = < 8 km und < 8.000 ft)

---

## 9. Referenzen

- [adsb.lol API Docs](https://api.adsb.lol/docs)
- [OpenSky REST API](https://openskynetwork.github.io/opensky-api/rest.html)
- [OpenSky FAQ (Airport-Inferenz)](https://opensky-network.org/about/faq)
- [adsbdb GitHub](https://github.com/mrjackwills/adsbdb)
- [Home Assistant OpenSky Integration](https://www.home-assistant.io/integrations/opensky/)
- [ha-airspace (lokaler ADS-B → MQTT)](https://github.com/ifnull/ha-airspace)
