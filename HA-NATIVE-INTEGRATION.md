# Overflight Monitor – Native Home Assistant Integration (optional)

**Stand:** 16.07.2026  
**Status:** **Optional / später** – aktueller Betrieb ist **AppDaemon** ([PROJEKTSTATUS.md](./PROJEKTSTATUS.md))  
**Bezug:** [ANFORDERUNGEN.md](./ANFORDERUNGEN.md) · [Engine](./appdaemon/apps/overflight_monitor/poc/) · [HA-INTEGRATION-OPTIONEN.md](./HA-INTEGRATION-OPTIONEN.md)

---

## 1. Einordnung

Dieses Dokument beschreibt eine mögliche **native Custom Integration** (inkl. Push „Zu laut“).  
**Heute:** Erkennung und Dashboard laufen über AppDaemon. Native Integration nur nötig, wenn AppDaemon langfristig nicht reicht.

PoingAir / Overflight Monitor **kann** später als native HA-Integration umgesetzt werden.

**Gründe (unverändert gültig):**
- Überflug-Daten landen direkt in HA (Entitäten, Recorder, Dashboard)
- Push-Meldungen über die **Companion App** (iPhone + Apple Watch)
- Aktions-Buttons für **„Zu laut“**-Feedback zur Schwellenwert-Kalibrierung
- Einrichtung über die HA-UI (kein separates AppDaemon nötig)

Die **AppDaemon-Engine** unter `appdaemon/apps/overflight_monitor/poc/` ist die Referenz für die Fachlogik; eine native Integration würde sie im Integrations-Framework verpacken.

---

## 2. Architektur

```
┌─────────────────────────────────────────────────────────────┐
│              PoingAir Custom Integration                     │
│                                                              │
│  Config Flow (UI) ──▶ Coordinator (15 s Poll)                 │
│                           │                                  │
│              ┌────────────┼────────────┐                    │
│              ▼            ▼            ▼                    │
│         adsb.lol      OpenSky      SQLite/Store             │
│              │            │            │                    │
│              └────────────┴────────────┘                    │
│                           │                                  │
│              ┌────────────┴────────────┐                    │
│              ▼                         ▼                    │
│         HA Entities              Services/Events             │
│    (Sensoren, Attribute)    (report_feedback, …)            │
└──────────────────────────────┬──────────────────────────────┘
                               │
         ┌─────────────────────┼─────────────────────┐
         ▼                     ▼                     ▼
   HA Recorder           Companion App          Dashboard
   (Historie)         (Push + Watch Actions)    (Lovelace)
```

---

## 3. HA-Entitäten (geplant)

| Entity | Typ | Beispiel |
|--------|-----|----------|
| `sensor.poingair_aircraft_count` | Sensor | `3` (aktive Flugzeuge im Radius) |
| `sensor.poingair_last_overflight` | Sensor | `DLH99H` |
| Attribute | — | distance_km, altitude_ft, type, dep, arr, muc_related |
| `event.poingair_overflight_completed` | Event | Nach jedem abgeschlossenen Überflug |
| `button.poingair_report_too_loud` | Optional | Dashboard-Feedback ohne Push |

**Historie:** Entitäten im Recorder → Auswertung in HA (Statistik, Graphen).

---

## 4. Mobile Meldung & Kalibrierung

### 4.1 Ablauf

```
Überflug abgeschlossen (+ optional 10 min Anreicherung)
        │
        ▼
Push an iPhone: „DLH99H (A320) – 3,8 km, 7.650 ft“
        │
        ├── [Zu laut]  ──▶ poingair.report_feedback(too_loud)
        └── [OK]       ──▶ poingair.report_feedback(ok)
        │
        ▼
Feedback in DB gespeichert (verknüpft mit overflight_id)
        │
        ▼
Kalibrierungs-Auswertung (manuell oder Vorschlag)
```

### 4.2 Companion App (iPhone)

Actionable Notification über `notify.mobile_app_…`:

```yaml
action:
  - service: notify.mobile_app_<dein_iphone>
    data:
      title: "PoingAir – Überflug"
      message: "DLH99H (A320) · 3,8 km · 7.650 ft · EDDM → ?"
      data:
        tag: "poingair-{{ overflight_id }}"
        actions:
          - action: "POINGAIR_TOO_LOUD"
            title: "Zu laut"
          - action: "POINGAIR_OK"
            title: "OK"
```

Automation reagiert auf die Action und ruft den Integration-Service auf:

```yaml
action:
  - service: poingair.report_feedback
    data:
      overflight_id: "{{ trigger.event.data.overflight_id }}"
      feedback: "too_loud"
```

*(Exakter Service-Name wird bei Implementierung festgelegt.)*

### 4.3 Apple Watch

Die **Home Assistant Companion App** kann Push-Benachrichtigungen auf die **Apple Watch** spiegeln (wenn in iOS/Watch konfiguriert). Die Aktions-Buttons erscheinen je nach Watch-Modell eingeschränkt – mindestens die Meldung selbst ist sichtbar; Feedback oft per Tap auf die Notification am iPhone.

### 4.4 Datenmodell – Feedback

Erweiterung pro Überflug:

| Feld | Wert |
|------|------|
| `user_feedback` | `too_loud` · `ok` · `null` |
| `feedback_at` | ISO-Zeitstempel |
| `feedback_source` | `mobile_app` · `dashboard` |

---

## 5. Schwellenwert-Kalibrierung

### Phase 1 – Sammeln (ohne Automatik)

- Jeder „Zu laut“-Klick wird gespeichert
- Dashboard/Liste: alle als laut markierten Überflüge
- Du siehst Muster: z. B. „unter 5 km und 8.000 ft = oft zu laut“

### Phase 2 – Vorschläge (optional, später)

Integration analysiert Feedback und schlägt vor:

```
Vorschlag: distance_km_lt = 5,5  (basierend auf 12× „zu laut“)
Vorschlag: altitude_ft_lt = 8500
```

Du bestätigst oder passt in der Config-UI an.

### Phase 3 – Automatische Anpassung (optional, weit später)

Nur mit expliziter Freigabe – z. B. langsame Anpassung der Grenzwerte basierend auf gleitendem Mittel der Feedback-Daten.

**Empfehlung:** Mit **Phase 1** starten (reines Sammeln + manuelle Auswertung).

---

## 6. Implementierungs-Roadmap

| Phase | Inhalt | Basis |
|-------|--------|-------|
| **0** | Engine / früher Mac-PoC | ✅ erledigt (Mac-PoC entfernt, Engine in AppDaemon) |
| **1** | Custom Integration: Polling, Tracking, DB | PoC-Logik portieren |
| **2** | Entitäten + Events + Config Flow | HA-Framework |
| **3** | Push + Action-Buttons + `report_feedback` | Companion App |
| **4** | Dashboard (letzter Überflug, Historie, Feedback-Liste) | Lovelace |
| **5** | E-Mail (optional, `notify.smtp`) | F-11 ff. |
| **6** | Kalibrierungs-Vorschläge | F-24 |

### Aufwand (Orientierung)

| Wer | Phase 1–3 |
|-----|-----------|
| Entwickler allein | ca. 1–3 Wochen |
| Mit Cursor | ca. 3–7 Tage (+ Testzeit auf deiner HA-Instanz) |

---

## 7. Ordnerstruktur (geplant)

```
custom_components/
  poingair/
    __init__.py          # Setup, Config Entry
    manifest.json
    config_flow.py       # UI-Einrichtung
    coordinator.py       # adsb.lol Poll, Tracking
    sensor.py            # Entitäten
    opensky.py           # Anreicherung
    store.py             # SQLite / JSON
    const.py
    strings.json         # UI-Texte (DE/EN)
```

Installation: Kopie nach `/config/custom_components/poingair/` → HA neu starten → Integration hinzufügen.

---

## 8. Was du in der App siehst (Zielbild)

**Push:**
> **PoingAir – Überflug**  
> DLH99H · Airbus A320 · 3,8 km · 7.650 ft  
> EDDM → EGLL  
> [Zu laut]  [OK]

**Dashboard:**
- Letzter Überflug (Sensor mit Attributen)
- Liste der letzten 10 Überflüge
- Anzahl „zu laut“ diese Woche
- Aktuelle Schwellenwerte (input_number / Config)

---

## 9. Nächster Schritt

1. **Phase 1** starten: Custom Integration mit PoC-Logik (ohne Push)
2. Auf deiner HA-Instanz testen (Entitäten sichtbar?)
3. **Phase 3**: Push + „Zu laut“-Button
4. Einige Wochen Feedback sammeln → Schwellenwerte kalibrieren
