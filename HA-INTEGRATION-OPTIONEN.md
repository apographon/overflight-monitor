# Overflight Monitor – Home Assistant Integrationsoptionen

**Stand:** 16.07.2026  
**Bezug:** [ANFORDERUNGEN.md](./ANFORDERUNGEN.md) · [TECHNIKKONZEPT.md](./TECHNIKKONZEPT.md) · [AppDaemon](./appdaemon/)

Historischer Vergleich der HA-Wege. **Aktuell umgesetzt und empfohlen für den Betrieb: AppDaemon.**  
Native Custom Integration bleibt optional langfristig – siehe [PROJEKTSTATUS.md](./PROJEKTSTATUS.md).

> **Hinweis (früher):** Native Integration war der bevorzugte Vorschlag. **Entscheidung praktisiert:** AppDaemon live; Native = optional später.

---

## 1. Bewertungskriterien

Skala **1–5** (5 = sehr gut):

| Kürzel | Kriterium | Bedeutung |
|--------|-----------|-----------|
| **AF** | Anforderungs-Fit | Wie vollständig werden F-01 bis F-17 abgedeckt? |
| **AU** | Aufwand | Wie aufwendig ist Setup + Implementierung? (5 = wenig Aufwand) |
| **WA** | Wartbarkeit | Wie leicht ist die Lösung langfristig zu pflegen? |
| **RB** | Ressourcen | Wie schonend für HA-Hardware? (5 = sehr schonend) |
| **DB** | Debugging | Wie gut nachvollziehbar bei Fehlern? |
| **EX** | Erweiterbarkeit | E-Mail, Dashboard, neue Regeln, OpenSky, … |
| **ZB** | Zuverlässigkeit | Stabilität im 24/7-Dauerbetrieb |
| **PO** | Code-Übernahme | Wie gut lässt sich die bestehende Engine wiederverwenden? |

**Gesamt** = ungewichteter Durchschnitt (Orientierungswert, keine absolute Wahrheit).

---

## 2. Kurz-Ranking

| Rang | Option | Gesamt | Kurzurteil |
|:----:|--------|:------:|------------|
| 1 | **AppDaemon** | **4,4** | Beste Balance: PoC portierbar, volle Logik in HA |
| 2 | **Eigenes HA-Add-on (Docker)** | **4,1** | PoC fast unverändert, sauber getrennt |
| 3 | **Custom Integration (HACS)** | **4,0** | Professionellste HA-Lösung, höchster Initialaufwand |
| 4 | **Externer Dienst + MQTT** | **3,9** | PoC auf Mac/Pi, HA nur Anzeige/Automation |
| 5 | **Pyscript (HACS)** | **3,6** | Leichtgewichtige Python-Alternative |
| 6 | **Node-RED Add-on** | **3,2** | Visuell, aber unübersichtlich für PoingAir-Logik |
| 7 | **Shell/Cron + REST in HA** | **3,0** | Quick & dirty, funktioniert, aber hacky |
| 8 | **File-Watcher (PoC schreibt, HA liest)** | **2,9** | Minimal-HA-Anbindung, Logik extern |
| 9 | **REST + Template + Automation** | **2,4** | Nur Teillösung / Demo-Dashboard |
| 10 | **OpenSky-Integration allein** | **1,8** | Offiziell, aber für PoingAir ungeeignet |
| 11 | **ha-airspace (nur lokal ADS-B)** | **1,5** | Anderes Projekt; ohne Hardware irrelevant |
| — | **ESPHome / ESP32** | **—** | Nicht geeignet (kein ADS-B/API-Polling) |

---

## 3. Alle Optionen im Detail

---

### Option A: Reine HA-Automation + Template + REST-Sensor

**Was ist das?**  
YAML-only: REST-Sensor pollt adsb.lol, Template-Sensoren formatieren Daten, Automationen reagieren auf Änderungen.

**Architektur:**
```
adsb.lol → REST-Sensor → Template → Automation → notify
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 2 | 3 | 2 | 5 | 2 | 2 | 3 | 1 | **2,4** |

**Stärken**
- Kein Add-on, kein Python
- Schnell eine Live-Anzeige („X Flugzeuge in der Nähe“)
- Geringer Ressourcenverbrauch

**Schwächen**
- Kein **closest approach** über mehrere Polls
- Keine **Deduplizierung** / kein Überflug-Tracking
- Keine **OpenSky-Anreicherung** sinnvoll umsetzbar
- Keine **DB** mit E-Mail-Flag
- Kein **10-min-Nachgang** zuverlässig
- YAML wird sehr schnell unleserlich

**PoingAir-Fit:** Nur für **Live-Dashboard**, nicht für das Gesamtprojekt.

**Fazit:** ❌ Nicht als Hauptlösung empfohlen.

---

### Option B: OpenSky-Integration (eingebaut) + Automationen

**Was ist das?**  
Offizielle HA-Integration; feuert `opensky_entry` / `opensky_exit` Events.

**Architektur:**
```
OpenSky API → HA Integration → Events → Automation
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 2 | 5 | 4 | 5 | 4 | 2 | 3 | 1 | **1,8** |

**Stärken**
- Offiziell, wenig Setup
- Events mit Callsign, Höhe, Position
- Gute Basis für einfache Push-Meldungen

**Schwächen**
- Standard-Polling **15 Minuten** (nicht 15 Sekunden)
- **Kein Flugzeugtyp** (nur grobe Kategorie)
- **Keine Route** in Events
- adsb.lol nicht integriert
- DLH99H-Szenario würde oft **verpasst**

**PoingAir-Fit:** Ergänzung möglich, allein **unzureichend**.

**Fazit:** ❌ Nicht als PoingAir-Kern.

---

### Option C: AppDaemon

**Was ist das?**  
Add-on für HA; Python-Apps laufen dauerhaft, rufen HA-API auf (Sensoren, Services, Events).

**Architektur:**
```
adsb.lol ─┐
          ├→ AppDaemon (PoingAir-App) → SQLite/Text → HA Sensoren/Events
OpenSky ──┘                              ↓
                                    Automation / notify
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 5 | 4 | 4 | 4 | 5 | 5 | 4 | 5 | **4,4** |

**Stärken**
- PoC **fast 1:1 portierbar**
- 15-s-Polling, Tracking, DB, OpenSky, Schwellenwerte
- E-Mail später via `self.call_service("notify/...")`
- Logs und Debugging in Python
- Bewährt in der HA-Community

**Schwächen**
- Zusätzliches Add-on nötig
- Zwei Systeme (HA + AppDaemon) zu pflegen
- Python-Kenntnisse hilfreich

**PoingAir-Fit:** ✅ Sehr gut.

**Fazit:** ⭐ **Top-Empfehlung** für schnellen, pragmatischen HA-Umstieg.

---

### Option D: Pyscript (HACS)

**Was ist das?**  
Python in HA via HACS; Skripte und dekorative Automations-Logik in Python statt YAML.

**Architektur:**
```
adsb.lol → Pyscript (periodisch) → HA states → Automation
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 4 | 4 | 3 | 4 | 4 | 4 | 3 | 4 | **3,6** |

**Stärken**
- Python ohne separates AppDaemon
- Direkter Zugriff auf HA-States/Services
- PoC größtenteils übertragbar

**Schwächen**
- Dauerhaftes 15-s-Polling weniger „natürlich“ als AppDaemon
- State über Neustarts / Reloads aufwendiger
- Weniger etabliert für long-running Services
- HACS-Abhängigkeit

**PoingAir-Fit:** ✅ Gut, wenn AppDaemon unerwünscht.

**Fazit:** ⚠️ Solide Alternative zu AppDaemon, etwas weniger ideal für 24/7-Polling.

---

### Option E: Node-RED Add-on

**Was ist das?**  
Visueller Flow-Editor; HTTP-Requests, JSON, Delays, HA-Nodes.

**Architektur:**
```
adsb.lol → [HTTP] → [Function] → [HA sensor] → [Delay 10min] → [notify]
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 3 | 3 | 2 | 3 | 3 | 3 | 3 | 2 | **3,2** |

**Stärken**
- Visuell, kein klassisches Python-Deployment
- HTTP + HA gut unterstützt
- Delays und Verzweigungen einfach

**Schwächen**
- **Closest approach** + Dedup in JSON-Flows unübersichtlich
- DB / E-Mail-Flag umständlich
- Flows schwer versionierbar (vs. Git + Python)
- PoC nicht direkt übernehmbar

**PoingAir-Fit:** ⚠️ Machbar, aber unproportional komplex.

**Fazit:** Nur sinnvoll, wenn Node-RED ohnehin im Einsatz ist.

---

### Option F: Shell Command / Cron + Command Line Sensor

**Was ist das?**  
PoC-Skript per Cron/systemd alle 15 s; HA liest Ergebnis per `command_line` oder Datei.

**Architektur:**
```
cron → poingair.py --once → overflights.txt → HA liest Datei/Sensor
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 4 | 4 | 2 | 4 | 3 | 3 | 3 | 5 | **3,0** |

**Stärken**
- PoC **unverändert** nutzbar
- Kein AppDaemon
- Schnell prototypisch an HA angebunden

**Schwächen**
- Zwei Welten (OS-Cron + HA)
- `--once` pro Lauf = kein In-Memory-State (nur Datei)
- Fehlerbehandlung / Neustarts manuell
- „Fühlt sich hacky an“

**PoingAir-Fit:** ✅ Funktional, ⚠️ architektonisch schwach.

**Fazit:** OK für Übergang, nicht für Dauerbetrieb auf HA empfohlen.

---

### Option G: Externer Dienst (Mac/Pi) + MQTT

**Was ist das?**  
PoC läuft extern; publiziert per MQTT (Mosquitto Add-on) Sensoren nach HA (Discovery).

**Architektur:**
```
Mac/Pi: poingair.py → MQTT → Mosquitto (HA) → Sensoren → Dashboard/Automation
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 5 | 3 | 4 | 5 | 4 | 4 | 4 | 5 | **3,9** |

**Stärken**
- HA entlastet (Logik extern)
- PoC bleibt eigenständig
- Mac-Tests direkt nutzbar
- MQTT Discovery = saubere HA-Entitäten

**Schwächen**
- Externer Rechner muss **immer laufen**
- MQTT-Broker nötig
- Zusätzliche Infrastruktur
- Netzwerk-Abhängigkeit

**PoingAir-Fit:** ✅ Sehr gut, wenn Mac/Pi dauerhaft verfügbar.

**Fazit:** ⭐ Sehr gut, wenn HA-Hardware schwach ist oder PoC auf Mac bleiben soll.

---

### Option H: Externer Dienst + REST/Webhook zu HA

**Was ist das?**  
PoC ruft bei Events HA-Webhook oder REST-API auf.

**Architektur:**
```
poingair.py → POST /api/webhook/poingair_overflight → HA Automation
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 4 | 4 | 3 | 5 | 3 | 3 | 3 | 5 | **3,6** |

**Stärken**
- Einfache Kopplung
- PoC fast unverändert
- HA nur für Reaktion (notify, Log)

**Schwächen**
- Keine persistenten HA-Sensoren ohne Extraarbeit
- Historie nur in externer DB
- Webhook-Sicherheit beachten
- Weniger elegant als MQTT für Live-Status

**PoingAir-Fit:** ✅ Gut für **Benachrichtigungen**, schwächer für **Dashboard**.

**Fazit:** ⚠️ Ergänzung zu G, nicht allein ideal.

---

### Option I: File-Watcher (HA reagiert auf `overflights.txt`)

**Was ist das?**  
PoC schreibt Datei; HA Automation bei Dateiänderung (z. B. `folder_watcher`, Event, oder periodisches Einlesen).

**Architektur:**
```
poingair.py → overflights.txt → HA liest/parsed → Automation
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 3 | 4 | 2 | 5 | 2 | 2 | 3 | 5 | **2,9** |

**Stärken**
- Minimaler HA-Aufwand
- PoC unverändert
- Datei manuell lesbar

**Schwächen**
- JSON in Automation parsen = unschön
- Kein echtes Event-Modell
- Race conditions bei schnellem Schreiben
- Dashboard/Historie begrenzt

**PoingAir-Fit:** ⚠️ Nur Minimal-Anbindung.

**Fazit:** ❌ Notlösung, nicht empfohlen.

---

### Option J: Custom HA Integration (Custom Component / HACS)

**Was ist das?**  
Eigene Integration im HA-Stil: Config Flow, Entities, Coordinator, ggf. HACS-Veröffentlichung.

**Architektur:**
```
PoingAir Integration (Python in HA Core-Stil)
  → Config Entry → DataUpdateCoordinator → Sensoren / Events
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 5 | 2 | 5 | 4 | 4 | 5 | 5 | 3 | **4,0** |

**Stärken**
- **Native** HA-Erfahrung (UI, Entitäten, Reload)
- Professionell, langfristig wartbar
- Kein separates Add-on
- Beste UX für andere Nutzer

**Schwächen**
- **Höchster Initialaufwand** (HA-Integrations-Framework)
- PoC muss in Coordinator/Entity-Modell refactored werden
- Updates bei HA-API-Änderungen

**PoingAir-Fit:** ✅ Perfekt langfristig.

**Fazit:** ⭐ Beste **Endgame**-Lösung, wenn Zeit für saubere Entwicklung da ist.

---

### Option K: Eigenes HA-Add-on (Docker-Container)

**Was ist das?**  
PoC als Docker-Add-on im HA Add-on Store; optional MQTT oder API nach HA.

**Architektur:**
```
HA Add-on Store → PoingAir Container → MQTT/API → HA
```

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 5 | 3 | 4 | 3 | 4 | 5 | 4 | 5 | **4,1** |

**Stärken**
- PoC fast 1:1 im Container
- Installation über HA UI
- Isoliert, reproduzierbar
- Gut für „ein Klick deployen“

**Schwächen**
- Dockerfile + Add-on-Metadaten nötig
- Ressourcen: eigener Container
- MQTT oder Sidecar für HA-Entitäten
- Mehr DevOps als AppDaemon

**PoingAir-Fit:** ✅ Sehr gut für produktionsreife Verteilung.

**Fazit:** ⭐ Ideal, wenn PoingAir „wie ein richtiges Add-on“ installierbar sein soll.

---

### Option L: ha-airspace (Referenz – lokaler ADS-B)

**Was ist das?**  
Add-on für **lokalen** ADS-B-Empfang (dump1090/readsb) → MQTT → HA.

| AF | AU | WA | RB | DB | EX | ZB | PO | **Ø** |
|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:--:|:-----:|
| 1 | 3 | 4 | 3 | 4 | 2 | 4 | 1 | **1,5** |

**Hinweis:** Nur relevant **mit RTL-SDR-Hardware**. Für euren **cloud-only**-Ansatz (adsb.lol + OpenSky) nicht passend.

**Fazit:** ❌ Aktuell out of scope.

---

### Option M: ESPHome / ESP32

**Was ist das?**  
Microcontroller-Firmware für Sensoren/Aktoren in HA.

**PoingAir-Fit:** ❌ Nicht geeignet – kein HTTP-Polling, keine API-Logik, kein DB-Betrieb.

**Fazit:** Nicht anwendbar.

---

## 4. Anforderungs-Matrix

Welche Option erfüllt welche Anforderung?

| Anforderung | A REST | B OpenSky | C AppDA | D Pyscript | E NodeRED | F Shell | G MQTT | H Webhook | I File | J Custom | K Add-on |
|-------------|:------:|:---------:|:-------:|:----------:|:---------:|:-------:|:------:|:---------:|:------:|:--------:|:--------:|
| 15-s-Polling adsb.lol | ⚠️ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| Closest approach | ❌ | ❌ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ |
| Dedup / Tracking | ❌ | ⚠️ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ✅ |
| Flugzeugtyp | ✅ | ❌ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| OpenSky Route | ❌ | ⚠️ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| DB + E-Mail-Flag | ❌ | ❌ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ⚠️ | ⚠️ | ✅ | ✅ |
| 10-min E-Mail-Nachgang | ❌ | ❌ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ✅ | ❌ | ✅ | ✅ |
| Schwellenwert-Regeln | ❌ | ⚠️ | ✅ | ✅ | ⚠️ | ✅ | ✅ | ⚠️ | ❌ | ✅ | ✅ |
| HA Dashboard | ⚠️ | ⚠️ | ✅ | ✅ | ✅ | ⚠️ | ✅ | ⚠️ | ⚠️ | ✅ | ✅ |
| Ohne Extra-HW | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

Legende: ✅ gut · ⚠️ eingeschränkt · ❌ nein

---

## 5. Empfehlung nach Ziel

| Dein Ziel | Beste Option | Alternative |
|-----------|--------------|-------------|
| **Schnellster HA-Umstieg vom PoC** | **AppDaemon (C)** | Add-on (K) |
| **PoC bleibt auf dem Mac** | **MQTT (G)** | Webhook (H) |
| **Minimaler HA-Eingriff** | **MQTT (G)** | Shell/Cron (F) |
| **Langfristig „richtige“ HA-Integration** | **Custom Integration (J)** | Add-on (K) |
| **Nur Live-Karte, kein volles PoingAir** | REST+Template (A) | OpenSky (B) |
| **Visuell, kein Python** | Node-RED (E) | — |
| **Kein AppDaemon, aber Python in HA** | Pyscript (D) | — |

---

## 6. Vorgeschlagene Phasen

### Phase 1 – PoC (✅ erledigt)
Mac + `poingair.py` + Text-DB

### Phase 2 – HA-Anbindung (pragmatisch)
**AppDaemon** oder **MQTT vom Mac**

### Phase 3 – Komfort
Dashboard (Template/Lovelace), `input_*` für Schwellenwerte

### Phase 4 – Produktion (optional)
Custom Integration oder Add-on; E-Mail via `notify.smtp`

---

## 7. Gesamt-Fazit

| Kategorie | Empfehlung |
|-----------|------------|
| **Pragmatisch & schnell** | AppDaemon |
| **PoC extern lassen** | Mac/Pi + MQTT |
| **Professionell langfristig** | Custom HA Integration |
| **Installierbar wie Add-on** | Docker Add-on |
| **Nicht empfohlen als Kern** | Nur YAML, nur OpenSky, File-Watcher |

**AppDaemon** ist für PoingAir der beste Kompromiss aus Aufwand, PoC-Übernahme und Vollständigkeit. **Custom Integration** ist das langfristige Ideal, wenn ihr bereit seid, mehr Entwicklungszeit zu investieren.

---

## 8. Nächster Schritt

Nach Auswahl einer Option:
1. Architektur-Skizze für die gewählte Variante
2. Portierung des PoC
3. Beispiel-Dashboard + (später) E-Mail-Automation
