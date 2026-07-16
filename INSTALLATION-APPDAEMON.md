# Overflight Monitor – Installationsanleitung AppDaemon (Home Assistant)

**Stand:** 16.07.2026  
**Ziel:** Überflug-Monitor 24/7 auf Home Assistant (Poll alle 15 s, Sensoren, optional Push bei ALERT)  
**Status/ToDos:** [projektstatus.md](./projektstatus.md)

> Push und E-Mail sind **optional und teils noch ToDo**. Die App läuft auch ohne `notify_service`; Alerts erscheinen dann nur als Sensor/Event.

Geschätzter Aufwand: **30–45 Minuten** (beim ersten Mal)

---

## Was du am Ende hast

- Laufende Überflug-Erkennung für einen **konfigurierbaren Standort** (Standard-Radius 12 km)
- Home-Assistant-Sensoren (`sensor.overflight_monitor_*` oder Legacy `sensor.poingair_*`)
- Push-Benachrichtigung bei lauten/tiefen Überflügen (optional)
- Persistente Datenbank unter `/config/appdaemon/apps/overflight_monitor/data/`

---

## Voraussetzungen

| Was | Details |
|-----|---------|
| **Home Assistant** | HA OS, Supervised oder Container mit Add-on-Store |
| **AppDaemon Add-on** | Wird in Schritt 1 installiert |
| **OpenSky-Zugang** | OAuth Client-ID + Client-Secret ([OpenSky](https://opensky-network.org)) |
| **Netzwerk** | HA braucht Internet (adsb.lol + OpenSky) |
| **Optional** | HA Companion App auf dem Handy (für Push) |
| **Optional** | SSH- oder Terminal-Add-on (für `install.sh`) |

---

## Übersicht der Schritte

1. [AppDaemon Add-on installieren](#schritt-1-appdaemon-add-on-installieren)
2. [Projekt-Dateien auf Home Assistant kopieren](#schritt-2-projekt-dateien-auf-home-assistant-kopieren)
3. [Install-Skript ausführen](#schritt-3-install-skript-ausführen)
4. [OpenSky-Secrets eintragen](#schritt-4-opensky-secrets-eintragen)
5. [apps.yaml konfigurieren](#schritt-5-appsyaml-konfigurieren)
6. [AppDaemon starten und prüfen](#schritt-6-appdaemon-starten-und-prüfen)
7. [Optional: Push-Automation](#schritt-7-optional-push-automation)
8. [Optional: Lovelace-Karte](#schritt-8-optional-lovelace-karte)

---

## Schritt 1: AppDaemon Add-on installieren

1. Home Assistant öffnen → **Einstellungen** → **Add-ons** → **Add-on Store**
2. Oben rechts **⋮** → **Repositories** prüfen (Standard reicht meist)
3. Nach **AppDaemon** suchen (Community Add-ons / hassio-addons)
4. **AppDaemon** auswählen → **Installieren**
5. Warten bis Installation fertig
6. Tab **Konfiguration** – Standard belassen (Erstinstallation)
7. **Starten** klicken
8. **Beim Starten anzeigen** aktivieren (Autostart)

**Erfolgskontrolle:** Add-on-Status zeigt **Läuft**. Im Log erscheint kein fataler Fehler.

> Falls AppDaemon schon installiert ist: einfach weiter mit Schritt 2. Nicht neu installieren.

---

## Schritt 2: Projekt-Dateien auf Home Assistant kopieren

Du brauchst den Ordner `appdaemon/` aus dem Repo auf dem HA-Host unter `/config/appdaemon/`.

### Variante A – Vom Mac per SCP (empfohlen)

```bash
cd /pfad/zum/overflight-monitor-repo
scp -r appdaemon/ root@homeassistant.local:/config/
```

- Hostname `homeassistant.local` durch deine HA-IP ersetzen, z. B. `root@192.168.1.50`
- SSH muss auf HA aktiv sein (**Einstellungen → Add-ons → Terminal & SSH** oder **Advanced SSH & Web Terminal**)

**Erfolgskontrolle:**

```bash
ssh root@homeassistant.local "ls -la /config/appdaemon/"
```

Erwartete Dateien: `install.sh`, `apps.yaml.example`, `apps/`, `readme.md`

### Variante B – Samba / Netzlaufwerk

1. **Samba Share** Add-on installieren und starten
2. Mac: Finder → **Gehe zu → Mit Server verbinden** → `smb://homeassistant.local/config`
3. Ordner `appdaemon/` aus dem Projekt nach `/config/appdaemon/` kopieren

### Variante C – Nur File Editor (ohne Terminal)

Wenn kein SSH/Samba verfügbar:

1. **File editor** Add-on installieren
2. In HA: **File editor** → Ordner `/config/appdaemon/` anlegen
3. Dateien manuell anlegen/kopieren aus dem Repo-Ordner `appdaemon/` (oder `install.sh` nutzen):
   - `install.sh`, `apps.yaml.example`
   - `apps/overflight_monitor/` (App + `poc/overflight_monitor.py` + `poc/config.json.example`)
   - optional Legacy: `apps/poingair/`

→ Variante A oder B ist deutlich einfacher.

---

## Schritt 3: Install-Skript ausführen

Das Skript legt die finale Verzeichnisstruktur an und kopiert die Engine.

### Per SSH / Terminal-Add-on auf HA:

```bash
bash /config/appdaemon/install.sh
```

**Erwartete Ausgabe:**

```
→ Ziel: /config/appdaemon/apps/overflight_monitor
→ apps.yaml angelegt – bitte OpenSky-Secrets, Standort und notify_service anpassen
Fertig. Nächste Schritte: ...
```

### Ergebnis auf dem HA-Host:

```
/config/appdaemon/
├── apps.yaml
├── install.sh
└── apps/
    ├── overflight_monitor/
    │   ├── overflight_monitor.py
    │   ├── poc/
    │   │   ├── overflight_monitor.py   ← Engine
    │   │   └── config.json
    │   └── data/
    └── poingair/                       ← optional Legacy-Shim
```

**Erfolgskontrolle:**

```bash
ls -la /config/appdaemon/apps/overflight_monitor/poc/overflight_monitor.py
```

Datei muss existieren und > 50 KB groß sein.

---

## Schritt 4: OpenSky-Secrets eintragen

Credentials **nicht** fest in Git committen. Auf HA in `/config/secrets.yaml` eintragen.

### 4a. secrets.yaml öffnen

- **File editor** → `/config/secrets.yaml`
- Falls die Datei nicht existiert: neu anlegen

### 4b. Einträge hinzufügen

```yaml
opensky_client_id: DEIN_CLIENT_ID
opensky_client_secret: DEIN_CLIENT_SECRET_HIER
```

Werte aus `poc/config.json` (Block `opensky`) oder vom [OpenSky OAuth-Portal](https://opensky-network.org).

### 4c. configuration.yaml prüfen

In `/config/configuration.yaml` muss stehen:

```yaml
secrets: !include secrets.yaml
```

Falls nicht vorhanden: einfügen und **Einstellungen → System → YAML-Konfiguration prüfen → Neu starten**.

> Die `!secret`-Referenzen in `apps.yaml` funktionieren nur, wenn Home Assistant die Secrets kennt. AppDaemon liest die aufgelösten Werte beim Start.

---

## Schritt 5: apps.yaml konfigurieren

Datei: **`/config/appdaemon/apps.yaml`**

Falls `install.sh` sie neu angelegt hat, enthält sie schon einen PoingAir-Block. Sonst den Block aus `apps.yaml.example` einfügen.

### 5a. Vollständiger PoingAir-Block

```yaml
poingair:
  module: poingair.poingair
  class: PoingAir
  project_dir: /config/appdaemon/apps/poingair
  app_dir: /config/appdaemon/apps/poingair
  config: /config/appdaemon/apps/poingair/poc/config.json
  poll_interval: 15
  notify_service: notify.mobile_app_DEIN_GERAET
  opensky_client_id: !secret opensky_client_id
  opensky_client_secret: !secret opensky_client_secret
  entity_prefix: sensor.poingair
  paths:
    database: data/overflights.txt
    email_log: data/emails.log
    error_log: data/errors.log
```

### 5b. notify_service finden

1. **Entwicklerwerkzeuge** → Tab **Dienste**
2. Dropdown **notify.** aufklappen
3. Deinen Mobile-App-Dienst wählen, z. B. `notify.mobile_app_iphone_von_oliver`
4. Exakt diesen Namen bei `notify_service` eintragen

Kein Handy / kein Push gewünscht? Zeile weglassen oder leer lassen:

```yaml
  notify_service: ""
```

Alerts erscheinen dann trotzdem als Event `poingair_alert` und Sensor `sensor.poingair_last_alert`.

### 5c. Standort und Regeln anpassen (optional)

In `/config/appdaemon/apps/poingair/poc/config.json`:

| Einstellung | Standard | Bedeutung |
|-------------|----------|-----------|
| `location.latitude/longitude` | 48.17 / 11.713 | Eponaweg 3, Poing |
| `detection.radius_km` | 12 | Erfassungsradius |
| `filters.ignore_light_aircraft` | true | Heli & GA ignorieren |
| `alert_rules` | 4 Regeln | Wann ALERT ausgelöst wird |

OpenSky-Felder in `config.json` können leer bleiben – `apps.yaml` überschreibt sie via Secrets.

### 5d. Falls apps.yaml schon andere Apps enthält

PoingAir-Block **einfach unten anhängen**. Beispiel:

```yaml
hello_world:
  module: hello
  class: HelloWorld

poingair:
  module: poingair.poingair
  class: PoingAir
  # ... wie oben
```

---

## Schritt 6: AppDaemon starten und prüfen

### 6a. AppDaemon neu starten

**Einstellungen → Add-ons → AppDaemon → Neu starten**

(Warte ~30 Sekunden)

### 6b. Log prüfen

Im AppDaemon-Add-on → Tab **Log**. Erwartete Zeilen:

```
PoingAir gestartet – Poll alle 15s, DB /config/appdaemon/apps/poingair/data/overflights.txt
POLL   adsb.lol → X Flugzeuge im Radius
Status: aktiv=..., prüfung=..., geloggt=..., wartend=...
```

**Typische Fehler im Log:**

| Meldung | Lösung |
|---------|--------|
| `PoingAir PoC nicht gefunden` | Schritt 3 (`install.sh`) wiederholen |
| `ModuleNotFoundError: poingair` | `module:` muss `poingair.poingair` heißen |
| `No such app: poingair` | Block fehlt in `apps.yaml` oder YAML-Syntaxfehler |
| OpenSky 403 | Client-ID/Secret in `secrets.yaml` prüfen |
| OpenSky Rate Limit | Normal bei vielen Abfragen – pausiert 2 min, läuft weiter |

### 6c. Sensoren in Home Assistant prüfen

**Einstellungen → Geräte & Dienste → Entitäten** → nach `poingair` filtern

| Entität | Erwartung nach ~1 Minute |
|---------|--------------------------|
| `sensor.poingair_active` | Zahl ≥ 0, Attribut `active_traces` |
| `sensor.poingair_completed` | Steigt mit der Zeit |
| `sensor.poingair_last_overflight` | Name eines Flugzeugs oder `unknown` |

### 6d. Fehler-Log auf dem Dateisystem

```bash
tail -20 /config/appdaemon/apps/poingair/data/errors.log
```

Leer oder nur gelegentliche OpenSky-Rate-Limit-Einträge = OK.

### 6e. Checkliste „Installation erfolgreich“

- [ ] AppDaemon Add-on läuft
- [ ] Log zeigt `PoingAir gestartet`
- [ ] Log zeigt alle ~15 s `POLL adsb.lol → …`
- [ ] `sensor.poingair_active` existiert
- [ ] Sensoren aktualisieren sich (~15 s), Dashboard zeigt **Last Run**
- [ ] Kein wiederholter Crash im AppDaemon-Log

---

## Schritt 7: Optional – Push-Automation

Falls `notify_service` in `apps.yaml` gesetzt ist, kommt Push automatisch bei ALERT.

Zusätzlich oder alternativ – Automation in HA:

**Einstellungen → Automationen → Automation erstellen → YAML bearbeiten**

```yaml
alias: PoingAir – Push bei ALERT
description: Benachrichtigung bei lautem/tiefem Überflug
triggers:
  - trigger: event
    event_type: poingair_alert
actions:
  - action: notify.mobile_app_DEIN_GERAET
    data:
      title: "Flug über Poing"
      message: "{{ trigger.event.data.trace }}"
      data:
        rules: "{{ trigger.event.data.rules }}"
mode: queued
max: 5
```

`notify.mobile_app_DEIN_GERAET` durch deinen echten Dienst ersetzen.

**Testen:** Warten bis ein ALERT im AppDaemon-Log erscheint (`ALERT DLH…`) oder Event unter **Entwicklerwerkzeuge → Ereignisse** (`poingair_alert`).

---

## Schritt 8: Optional – Lovelace-Karte

Minimale Übersichtskarte:

```yaml
type: entities
title: PoingAir
entities:
  - entity: sensor.poingair_active
    name: Aktive Überflüge
  - entity: sensor.poingair_completed
    name: Geloggt
  - entity: sensor.poingair_last_overflight
    name: Letzter Überflug
  - entity: sensor.poingair_last_alert
    name: Letzter Alarm
```

Für die Trace-Liste – Markdown-Karte mit Template:

```yaml
type: markdown
content: >
  {% set traces = state_attr('sensor.poingair_active', 'active_traces') %}
  {% if traces %}
  **Aktiv:**
  {% for t in traces %}
  - {{ t }}
  {% endfor %}
  {% else %}
  Keine aktiven Überflüge
  {% endif %}
```

---

## Updates (neue Engine-Version deployen)

```bash
# Repo-Ordner appdaemon/ nach HA kopieren, dann:
bash /config/appdaemon/install.sh
```

AppDaemon neu starten. Bestehende `config.json` und HA-Storage-Archive bleiben erhalten.

---

## Troubleshooting

### App startet nicht

1. YAML-Syntax in `apps.yaml` prüfen (Einrückung mit Leerzeichen, kein Tab)
2. Pfad `/config/appdaemon/apps/poingair/poingair.py` existiert?
3. AppDaemon-Log von Anfang an lesen (erste rote Zeile ist meist die Ursache)

### Sensoren fehlen in HA

- AppDaemon erstellt Entitäten beim ersten Poll – 15–30 s warten
- In AppDaemon-Log nach `set_state` Fehlern suchen
- HA neu laden: **Entwicklerwerkzeuge → YAML → Alle YAML-Konfigurationen neu laden** (hilft selten, aber schadet nicht)

### Keine Push-Nachrichten

1. `notify_service` in `apps.yaml` korrekt?
2. HA Companion App auf dem Handy eingeloggt?
3. Test: **Entwicklerwerkzeuge → Dienste** → `notify.mobile_app_…` manuell mit Testnachricht aufrufen
4. ALERT im Log? Ohne ALERT (Regeln nicht getroffen) gibt es keinen Push

### Viele OpenSky-Fehler

- Normal: Rate-Limit → 2 min Pause, dann weiter
- Bei 403: OAuth-Credentials in `secrets.yaml` prüfen (Token-URL ist in der Engine hardcoded – kein Handlungsbedarf)

### AppDaemon-Add-on nach HA-Update kaputt

Add-on aktualisieren, neu starten, Log prüfen. PoingAir-Dateien unter `/config/appdaemon/` bleiben in der Regel erhalten.

---

## Kurzreferenz Pfade

| Was | Pfad auf HA |
|-----|-------------|
| AppDaemon-Konfiguration | `/config/appdaemon/apps.yaml` |
| App (generisch) | `/config/appdaemon/apps/overflight_monitor/overflight_monitor.py` |
| Engine | `/config/appdaemon/apps/overflight_monitor/poc/overflight_monitor.py` |
| Konfiguration | `/config/appdaemon/apps/overflight_monitor/poc/config.json` |
| Legacy-Shim (optional) | `/config/appdaemon/apps/poingair/` |
| Archiv | `/homeassistant/.storage/poingair_overflights` (bzw. `<slug>_overflights`) |
| Secrets | `/config/secrets.yaml` |

---

## Nächste Schritte (nach Installation)

- Dashboard-Karte feintunen
- Alert-Regeln in `config.json` nach Korridor-Kalibrierung anpassen
- Langfristig: native HA-Integration (siehe [ha-native-integration.md](./ha-native-integration.md))

Bei Fragen oder Problemen: AppDaemon-Log + `data/errors.log` sind die erste Anlaufstelle.
