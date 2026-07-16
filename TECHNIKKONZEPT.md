# Overflight Monitor – Technikkonzept

**Stand:** 16.07.2026 (Inhalt teils historisch, Kernidee unverändert)  
**Bezug:** [anforderungen.md](./anforderungen.md) · [datenquellen-analyse.md](./datenquellen-analyse.md) · **aktueller Status:** [projektstatus.md](./projektstatus.md)  
**Hardware:** keine (rein cloudbasiert)  
**Zielplattform:** Home Assistant (**aktuell: AppDaemon**, nicht native Integration)

> **Umsetzungsstand:** Live-Erkennung, Persistenz und Dashboard laufen.  
> E-Mail-Versand und Companion-Push mit Aktions-Buttons sind **noch nicht** produktiv – siehe ToDos in PROJEKTSTATUS.

---

## 1. Überblick

Der Overflight Monitor erkennt Flugzeug-Überflüge über einem **konfigurierbaren Beobachterstandort** anhand öffentlicher ADS-B-Daten, speichert sie und kann bei Schwellenwerten benachrichtigen. Routen-Anreicherung erfolgt über OpenSky (lazy). Historische Texte nennen oft Poing/EDDM als Referenzinstallation.

### Architektur (ohne Hardware)

```
┌─────────────────────────────────────────────────────────────────┐
│              Overflight Monitor (AppDaemon auf HA)               │
│                                                                  │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────────┐  │
│  │  Scheduler   │───▶│  Erkennung   │───▶│  HA Storage      │  │
│  │  (15 s Poll) │    │  + Dedup     │    │  + Sensoren      │  │
│  └──────────────┘    └──────────────┘    └────────┬─────────┘  │
│                                                     │            │
│  ┌──────────────┐    ┌──────────────┐              │            │
│  │  Anreicherung│◀───│  Exit-Event  │◀─────────────┘            │
│  │  (OpenSky)   │    │  (Flug weg)  │                           │
│  └──────────────┘    └──────────────┘                           │
│         │                                                        │
│         ▼                                                        │
│  ┌──────────────┐    ┌──────────────┐    ┌──────────────────┐  │
│  │ Alert-Regeln │───▶│ Event /      │───▶│ notify (Push)    │  │
│  │              │    │ last_alert   │    │ SMTP (E-Mail)    │  │
│  └──────────────┘    └──────────────┘    │  ← ToDo Push/Mail│  │
└─────────────────────────────────────────────────────────────────┘
         ▲                              ▲
         │                              │
   adsb.lol API                   OpenSky Flights API
   (Primär, Live)                (Sekundär, Route, lazy)
```

---

## 2. Datenquellen

### 2.1 Primärquelle: adsb.lol

| | |
|---|---|
| **Zweck** | Live-Erkennung von Flugzeugen im Überwachungsradius |
| **Endpoint** | `GET https://api.adsb.lol/v2/lat/{lat}/lon/{lon}/dist/{radius}` |
| **Intervall** | **15 Sekunden** |
| **Standort** | 48,170°N, 11,713°E (Eponaweg 3, Poing) |
| **Radius** | Konfigurierbar, Vorschlag: **12 km** („hörbarer Abstand“) |

**Gelieferte Felder (direkt nutzbar):**

| API-Feld | DB-Feld | Anmerkung |
|----------|---------|-----------|
| `hex` | `icao24` | Eindeutige Flugzeug-ID |
| `flight` | `callsign` | Callsign (ggf. leer) |
| `lat`, `lon` | `latitude`, `longitude` | Position beim Poll |
| `dst` | `distance_km` | Entfernung zum Standort (km) |
| `alt_baro` | `altitude_ft` | Höhe in Fuß |
| `gs` | `speed_kts` | Geschwindigkeit in Knoten |
| `t` | `aircraft_type` | ICAO-Typ (z. B. A320, B38M) |
| `r` | `registration` | Kennzeichen (optional) |
| `category` | `category` | ADS-B-Kategorie (A3 = groß, …) |

### 2.2 Sekundärquelle: OpenSky Network

| | |
|---|---|
| **Zweck** | Anreicherung mit Abflug- und Zielflughafen |
| **Endpoint** | `GET /api/flights/aircraft?icao24={hex}&begin={t0}&end={t1}` |
| **Zeitpunkt** | Nach Ende des Überflugs (+ optional erneut kurz vor E-Mail) |
| **Auth** | OAuth2 Client Credentials (kostenloses Konto empfohlen) |

**Gelieferte Felder:**

| API-Feld | DB-Feld | Anmerkung |
|----------|---------|-----------|
| `estDepartureAirport` | `departure_icao` | Kann `null` sein |
| `estArrivalAirport` | `arrival_icao` | Kann `null` sein |
| `firstSeen` | – | Hilft bei Zeitfenster-Abfrage |
| `lastSeen` | – | Hilft bei Zeitfenster-Abfrage |

**München-Filter:** `departure_icao == EDDM` oder `arrival_icao == EDDM` → `muc_related = true`

### 2.3 Warum zwei Quellen?

| Anforderung | adsb.lol | OpenSky |
|-------------|:--------:|:-------:|
| Live-Position & Entfernung | ✅ | ❌ |
| Höhe, Geschwindigkeit, Typ | ✅ | ❌ |
| Abflug/Zielflughafen | ❌ | ⚠️ |
| Echtzeit-Erkennung | ✅ | ❌ (Flights verzögert) |

→ adsb.lol **erkennt**, OpenSky **ergänzt**.

---

## 3. Ablauf pro Überflug

### Phase 1 – Erkennung (laufend, alle 15 s)

```
POLL adsb.lol
  │
  ├─ Flugzeug im Radius UND neu (ICAO24 nicht aktiv)?
  │     → Datensatz anlegen (status: active)
  │     → closest_approach aktualisieren (min. Entfernung, niedrigste Höhe, …)
  │
  ├─ Flugzeug im Radius UND bekannt (ICAO24 aktiv)?
  │     → closest_approach aktualisieren falls näher/tiefer
  │
  └─ Flugzeug NICHT mehr im Radius, war aber aktiv?
        → status: completed
        → overflight_end = jetzt
        → Anreicherung anstoßen (Phase 2)
```

### Phase 2 – Anreicherung (nach Überflug-Ende)

```
OpenSky /flights/aircraft?icao24=…&begin=(overflight_start - 30min)&end=(overflight_end + 30min)
  │
  ├─ Treffer mit estDepartureAirport / estArrivalAirport?
  │     → departure_icao, arrival_icao speichern
  │     → muc_related berechnen
  │     → enrichment_status: complete
  │
  └─ Kein Treffer / null-Werte?
        → enrichment_status: partial
        → Optional: einmaliger Retry nach 5 min
```

### Phase 3 – E-Mail (10 min Nachgang)

```
Wenn overflight_end + 10 min ≤ jetzt
  UND email_sent = false
  UND Schwellenwerte erfüllt (anhand closest_approach-Werte)
    │
    ├─ Letzter OpenSky-Retry falls enrichment_status = partial
    │
    ├─ E-Mail mit allen verfügbaren Daten versenden
    │
    └─ email_sent = true, email_sent_at = jetzt
```

**Warum 10 Minuten?**

| Zeitpunkt | Was passiert |
|-----------|--------------|
| T+0 s | Flug verlässt Radius (adsb.lol meldet nicht mehr) |
| T+0–60 s | OpenSky-Anreicherung (1. Versuch) |
| T+5 min | Optionaler Retry falls Route noch unbekannt |
| T+10 min | Schwellenwert-Prüfung + E-Mail mit bestmöglichen Daten |

10 Minuten geben OpenSky genug Zeit, den Flug in die Flugdatenbank aufzunehmen, ohne die Benachrichtigung unangemessen zu verzögern.

---

## 4. Datenmodell (SQLite)

### Tabelle `overflights`

| Spalte | Typ | Beschreibung |
|--------|-----|--------------|
| `id` | INTEGER PK | Auto-Increment |
| `icao24` | TEXT | ICAO-24-Adresse (hex) |
| `callsign` | TEXT | Callsign |
| `registration` | TEXT | Kennzeichen |
| `status` | TEXT | `active` · `completed` |
| `overflight_start` | DATETIME | Erster Poll im Radius |
| `overflight_end` | DATETIME | Letzter Poll im Radius (NULL solange aktiv) |
| `closest_distance_km` | REAL | Minimale Entfernung während Überflug |
| `closest_altitude_ft` | INTEGER | Höhe bei closest approach |
| `closest_speed_kts` | REAL | Geschwindigkeit bei closest approach |
| `aircraft_type` | TEXT | z. B. A320 |
| `latitude` | REAL | Position bei closest approach |
| `longitude` | REAL | Position bei closest approach |
| `departure_icao` | TEXT | Abflug (OpenSky), NULL = unbekannt |
| `arrival_icao` | TEXT | Ziel (OpenSky), NULL = unbekannt |
| `muc_related` | INTEGER | 0/1/NULL (false/true/unknown) |
| `enrichment_status` | TEXT | `pending` · `partial` · `complete` |
| `email_sent` | INTEGER | 0/1 (Flag) |
| `email_sent_at` | DATETIME | Zeitpunkt E-Mail-Versand |
| `created_at` | DATETIME | Datensatz erstellt |
| `updated_at` | DATETIME | Letzte Änderung |

### Deduplizierung

- Gleiche `icao24` innerhalb von **30 Minuten** nach `overflight_end` → kein neuer Datensatz, sondern Update des bestehenden.
- Verhindert Doppel-Einträge bei Rundenflügen oder erneutem Eintreten in den Radius.

---

## 5. Schwellenwert-Logik & E-Mail

### Prüfzeitpunkt

Schwellenwerte werden **nicht** beim Live-Poll geprüft, sondern **einmalig** bei der E-Mail-Auswertung (10 min nach `overflight_end`).

**Bewertungsgrundlage:** Werte bei **closest approach** (nächster Punkt, tiefste relevante Höhe).

### Konfigurierbare Regeln (Beispiel)

```yaml
alert_rules:
  - name: "Sehr nah und tief"
    conditions:
      distance_km_lt: 5
      altitude_ft_lt: 8000
    send_email: true

  - name: "Großes Flugzeug nah"
    conditions:
      distance_km_lt: 8
      aircraft_type_in: ["A388", "B748", "A359"]
    send_email: true

  - name: "MUC-Anflug tief"
    conditions:
      muc_related: true
      altitude_ft_lt: 6000
    send_email: true
```

### E-Mail-Inhalt

```
Betreff: PoingAir – Überflug LHX6UW (A20N) in 4,9 km

Überflug erkannt:  15.07.2026 14:32 MESZ
Nächster Punkt:    4,9 km · 6.475 ft · 275 kn
Flugzeugtyp:       A20N (D-AIIC)
Callsign:          LHX6UW
Abflug:            EDDM (München)
Ziel:              EGLL (London Heathrow)
MUC-bezogen:       Ja

Schwellenwert ausgelöst: "Sehr nah und tief"
```

### E-Mail-Versand

- Über Home Assistant `notify` + SMTP-Integration
- PoingAir-Service ruft HA-Webhook oder REST-API auf, oder nutzt SMTP direkt
- Nach Versand: `email_sent = 1` in DB

---

## 6. Home-Assistant-Integration

### Variante A: AppDaemon / Python-Skript (empfohlen)

| Komponente | Beschreibung |
|------------|--------------|
| **AppDaemon-App** oder **Python Script** | Pollt adsb.lol, verwaltet SQLite, stößt Anreicherung an |
| **SQLite-Datei** | `/config/poingair/overflights.db` |
| **Konfiguration** | `configuration.yaml` oder AppDaemon-`apps.yaml` |
| **HA-Sensoren** | Optional per MQTT oder REST: `sensor.poingair_last_overflight` |
| **E-Mail** | `notify.smtp` oder `notify.email` per `service.call` |

### Variante B: Reine HA-Automationen (eingeschränkt)

- REST-Sensor für adsb.lol alle 15 s möglich
- SQLite, Deduplizierung und verzögerte E-Mail (**10 min**) in reinen Automationen **unpraktisch**
- → **Python/AppDaemon empfohlen**

### Benötigte HA-Integrationen

| Integration | Zweck |
|-------------|-------|
| SMTP / Notify | E-Mail-Versand |
| Optional: File-Sensor | DB-Statistiken |
| Optional: MQTT | Live-Status |

---

## 7. Konfigurationsparameter

```yaml
poingair:
  location:
    latitude: 48.170
    longitude: 11.713
    name: "Eponaweg 3, Poing"

  detection:
    radius_km: 12
    poll_interval_seconds: 15
    dedup_window_minutes: 30

  enrichment:
    primary_source: adsb_lol
    secondary_source: opensky
    opensky_client_id: "!secret opensky_client_id"
    opensky_client_secret: "!secret opensky_client_secret"
    retry_after_minutes: 5

  email:
    delay_after_overflight_minutes: 10
    notify_service: notify.smtp_poingair
    recipient: "oliver@example.com"

  filters:
    muc_airport_icao: EDDM
    # Optional: nur MUC-Flüge in DB speichern
    store_only_muc_related: false
```

---

## 8. Zeitplan (Beispiel)

```
14:30:00  adsb.lol: LHX6UW in 8,2 km → Datensatz angelegt (active)
14:30:15  Update: 6,1 km
14:30:30  Update: 4,9 km  ← closest approach
14:30:45  Update: 6,3 km
14:31:00  Nicht mehr im Radius → completed, overflight_end = 14:31:00
14:31:05  OpenSky-Anreicherung: EDDM → EGLL, muc_related = true
14:36:05  Optionaler Retry (falls nötig)
14:41:00  10 min abgelaufen → Schwellenwert geprüft → E-Mail gesendet
14:41:01  email_sent = 1
```

---

## 9. Fehlerbehandlung

| Situation | Verhalten |
|-----------|-----------|
| adsb.lol nicht erreichbar | Log + Retry beim nächsten Poll (15 s); kein Datenverlust für aktive Flüge |
| OpenSky nicht erreichbar | `enrichment_status = partial`; E-Mail trotzdem nach 10 min (ohne Route) |
| Kein Callsign | OpenSky-Lookup nur per `icao24` |
| Route bleibt unbekannt | E-Mail mit „Abflug: unbekannt / Ziel: unbekannt“ |
| API Rate Limit | OpenSky-Account nutzen; Polling-Intervall nicht unter 15 s |

---

## 10. Offene Implementierungspunkte

- [ ] Exakte Koordinaten Eponaweg 3 per Geocoding ermitteln
- [ ] OpenSky OAuth2-Credentials anlegen
- [ ] Schwellenwerte mit realem Fluglärm abstimmen (Radius, Höhe)
- [ ] HA-Dashboard für Überflug-Historie
- [ ] `store_only_muc_related`: ja/nein entscheiden

---

## 11. Nächster Schritt

Implementierung des **PoingAir-Service** als AppDaemon-App oder Python-Skript mit:

1. adsb.lol-Poller (15 s)
2. SQLite-Schema
3. OpenSky-Anreicherung
4. 10-min-E-Mail-Warteschlange
5. HA-`notify`-Anbindung
