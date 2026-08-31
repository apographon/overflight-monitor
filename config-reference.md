# Overflight Monitor – zentrale Parameterreferenz

**Stand:** 15.08.2026 (`260815.07`, lokal dokumentiert; live `260815.05`)

Diese Datei ist der verbindliche Einstieg für alle veränderbaren
Laufzeitparameter. Der beabsichtigte Vertrag bildet fachliches Verhalten
ausschließlich aus `engine/config.base.json` und der lokalen
`engine/config.site.json`; die aktive `apps.yaml` enthält nur
AppDaemon-Wiring, Notify-Services und Secrets.

**Aktuelle Einschränkung (`IA-001`):** Das Audit `260815.06` hat neben der
bereinigten Root-Datei eine tatsächlich aktive `apps/apps.yaml` mit alten
Fach-Overrides gefunden. Bis zur Pfadvereinheitlichung können diese Werte die
hier dokumentierte JSON-Priorität weiterhin übersteuern. Vor jeder
Parameteränderung muss deshalb die aktive AppDaemon-Datei geprüft werden.
Umsetzung und Abnahme:
[implementation-audit-todo.md](./implementation-audit-todo.md#ia-001--aktiven-appsyaml-pfad-mit-deploy-vertrag-vereinheitlichen).

## Priorität

1. `config.base.json` enthält vollständige, commit-fähige Standardwerte.
2. `config.site.json` überschreibt standortbezogene Werte rekursiv.
3. Dictionaries werden rekursiv zusammengeführt; Listen werden vollständig
   ersetzt. Eine lokale `alert_rules`- oder `email.slots`-Liste ersetzt daher
   die jeweilige Basisliste.
4. Die tatsächlich aktive `apps/apps.yaml` darf keine fachlichen Overrides
   enthalten. Der Wrapper versteht alte Overrides weiterhin nur zur
   Abwärtskompatibilität; IA-001 beseitigt die aktuell noch aktive Altdatei.
5. HA-Helper ändern ausschließlich den aktuellen Betriebszustand, nicht die
   gespeicherte Parameterisierung.

Änderungen an JSON benötigen einen AppDaemon-Neustart. Änderungen an
HA-Helpern wirken unmittelbar. Lokale Site-Dateien und Secrets bleiben
gitignored.

## Erfassung, Auswertung und Mail-Korridor

| Bereich | Parameter | Wirkung |
| --- | --- | --- |
| Erfassung | `detection.radius_km` | Radius der ADS-B-Erfassung |
| Erfassung | `detection.poll_interval_seconds` | Poll-Intervall |
| Erfassung | `detection.exit_miss_polls` | tolerierte fehlende Polls |
| Statistik | `calibration.*` | Dashboard-, Korridor- und Hörbarkeitsauswertung |
| Mail | `alert_rules[].distance_km_lt` | Mail-Regel: maximale Entfernung |
| Mail | `alert_rules[].altitude_ft_lt` | Mail-Regel: maximale Höhe |

Diese drei Bereiche sind unabhängig: Eine Änderung an `calibration.*` verändert
keine Mailentscheidung. Mail-Höhe und Mail-Radius werden ausschließlich in
`alert_rules` festgelegt.

## Mail-Auswahl

Für einen Flug werden die folgenden Gates in dieser Reihenfolge geprüft:

1. passende `alert_rules`;
2. zulässige Flugzeugklassifizierung;
3. `email_action`;
4. Stundenlimit;
5. Slot-Tagesziel;
6. Mindestabstand;
7. Wahrscheinlichkeit;
8. Präsenz und Kommunikationsschalter.

| Parameter | Standard | Wirkung |
| --- | ---: | --- |
| `alert_rules[].email_action` | `sample` | `never` sperrt, `sample` nutzt alle Quoten, `always` umgeht Sampling-Quoten |
| `alert_rules[].email_probability` | regelabhängig | Wahrscheinlichkeit einer passenden Sample-Regel; bei mehreren Treffern gilt der höchste Wert |
| `email.sampling.probability` | `0.8` | Fallback, wenn keine passende Regel eine Wahrscheinlichkeit setzt |
| `email.sampling.max_per_hour` | `4` | maximales Sample-Kontingent pro Stunde |
| `email.slots[].min_emails_per_day` | slotabhängig | Untergrenze des stabilen Tagesziels |
| `email.slots[].max_emails_per_day` | slotabhängig | Obergrenze des stabilen Tagesziels |
| `email.sampling.minimum_gap_minutes_min/max` | `10` / `10` | Mindestabstand zwischen Sample-Mails |
| `email.sampling.selection_seed` | `overflight-monitor` | stabile Auswahl von Tagesziel und Mindestabstand |

Die sechs aktuellen Slot-Spannen `0–2`, `0–2`, `2–6`, `2–4`, `2–3`, `2–3`
ergeben zusammen ein durchschnittliches Tagesziel von 14. Das ist kein
Versandversprechen: Fehlen geeignete Flüge oder greift ein anderes Gate, kann
die tatsächliche Zahl niedriger sein.

`email.sampling.max_per_slot_per_day` und `distribute_minutes` sind nur
Kompatibilitäts-Fallbacks. Sobald ein Slot `max_emails_per_day` und die
Sampling-Config `minimum_gap_minutes_min/max` enthält, steuern diese
Fallbacks die aktuelle Auswahl nicht.

## Versand und Laufzeitschalter

| Parameter/Helper | Wirkung |
| --- | --- |
| `email.enabled` | statischer Hauptschalter in der Site-Config |
| `email.kill_switch_entity` | HA-Mail-Master |
| `email.external_communication_entity` | externer SMTP-Kanal |
| `email.internal_communication_entity` | interner Protokoll-/Testkanal |
| `email.presence.mode` | `always`, `home_only` oder `away_only` |
| `email.presence.entity` | optionale Präsenz-Entity |
| `email.dry_run.enabled` | statischer Schutz für internen Testbetrieb |

Produktiver externer Versand erfordert gleichzeitig:

- `email.enabled=true`;
- Mail-Master `on`;
- External-Helper `on`;
- zulässige Präsenz;
- eine positive Mailentscheidung.

`apps.yaml` bestimmt nur die verwendeten internen und externen Notify-Services.
Empfänger, BCC, Signatur und Präsenz bleiben in der lokalen Site-Config.

## Weitere Parametergruppen

- `location` und `reference_airport`: Standort und Referenzflughafen;
- `enrichment`: OpenSky-Nachladung und Retry-Verhalten;
- `filters`: Archiv- und Klassifizierungsfilter;
- `statistics`: Auswertungsfenster;
- `paths`: Runtime-Dateien relativ zum Projektverzeichnis;
- `long_term_storage`: SQLite-Aktivierung, Datenbank und Snapshot;
- `email.texts_file`: lokale Mailtextdatei.

OpenSky-Zugangsdaten gehören ausschließlich in `secrets.yaml` und werden über
`apps.yaml` eingespeist. Mailtexte liegen in `email_texts.site.json`.

## Leseschlüssel für den Detailkatalog

- **Default** bezeichnet den Wert in `config.base.json`, nicht zwingend den
  aktuell produktiven Site-Wert.
- **Site** bedeutet: typischerweise in der gitignorierten `config.site.json`
  überschreiben.
- **Neustart** bedeutet: AppDaemon kontrolliert neu starten; ein reiner
  Dashboard-Reload reicht nicht.
- **Sofort** gilt nur für HA-Helper. JSON-Dateien werden nicht bei jeder
  Entscheidung neu eingelesen.
- **Kompatibilität** kennzeichnet Altpfade, die nicht für neue Konfigurationen
  verwendet werden sollen.
- Zahlen müssen JSON-Zahlen sein, Booleans echte `true`/`false`; Zeichenketten
  wie `"false"` oder `"15"` sind keine gleichwertigen Ersatzwerte.

## Standort und Referenzflughafen

| Parameter | Typ / Default | Wirkung und Hinweise |
| --- | --- | --- |
| `location.name` | Text / `Observer location` | Anzeigename des Beobachtungsstandorts. Site-Pflichtwert; Beispielwert sperrt die Site-Prüfung. |
| `location.latitude` | Zahl / `48.0` | Breitengrad des Beobachtungspunkts. Site-Pflichtwert; Platzhalterkoordinaten sind nicht produktionsfähig. |
| `location.longitude` | Zahl / `11.0` | Längengrad des Beobachtungspunkts. Site-Pflichtwert. |
| `location._placeholder` | Boolean / `true` | Kennzeichnet die Basis absichtlich als nicht produktionsbereit. Nicht als produktiven Site-Wert übernehmen. |
| `reference_airport.name` | Text / `Reference airport` | Anzeigename des Referenzflughafens für Route, Richtung und UI. |
| `reference_airport.icao` | Text / `ICAO` | ICAO-Kennung; wird unter anderem in Korridorbezeichnungen und MUC-bezogenen Filtern verwendet. |
| `reference_airport.latitude` | Zahl / `0.0` | Breitengrad des Referenzflughafens. |
| `reference_airport.longitude` | Zahl / `0.0` | Längengrad des Referenzflughafens. |
| `reference_airport._placeholder` | Boolean / `true` | Basis-Schutzmarker; in der Site-Vorlage nicht erforderlich. |

Änderungen benötigen einen AppDaemon-Neustart. Standortänderungen verändern
Entfernungen und Richtungen aller neuen Beobachtungen; historische Datensätze
werden nicht rückwirkend neu berechnet.

## ADS-B-Erfassung

| Parameter | Typ / Default | Mehr / weniger | Aktivierung |
| --- | --- | --- | --- |
| `detection.radius_km` | Zahl / `12` km | Größer: mehr API-Daten und längere beobachtete Flugbahnen. Kleiner: weniger Last, aber spätere Erfassung und mögliche Lücken. Der Provider-Maximalradius wird technisch begrenzt. | Neustart |
| `detection.poll_interval_seconds` | Ganzzahl / `15` s | Kleiner: feinere zeitliche Auflösung und mehr Last. Größer: weniger Last, gröbere Flugbahn. Werte unter der realen Callback-Laufzeit führen zu Rückstand. | Neustart |
| `detection.dedup_window_minutes` | Ganzzahl / `30` min | Größer: dasselbe Flugzeug wird nach Abschluss länger nicht als neuer Überflug registriert. Kleiner: Rückkehrer können früher erneut gezählt werden. | Neustart |
| `detection.exit_miss_polls` | Ganzzahl / `3` | Anzahl aufeinanderfolgender erfolgreicher Snapshots ohne Flug vor Abschluss. Providerfehler zählen nicht. Ungültige, nicht-ganzzahlige oder Werte `<1` fallen auf `3` zurück. | Neustart |

Für den Poll gilt derzeit: Der 15-Sekunden-Default darf nicht auf 10 Sekunden
reduziert werden, bevor die beobachtete Callback-Laufzeit von regelmäßig
13–19 Sekunden behoben und erneut gemessen ist.

## OpenSky-Anreicherung

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `enrichment.retry_after_minutes` | Ganzzahl / `5` min | Wartezeit bis zum nächsten Versuch nach einer nicht erfolgreichen Anreicherung. |
| `enrichment.lazy_interval_minutes` | Ganzzahl / `10` min | Abstand der Hintergrundzyklen für noch nicht angereicherte Korridorflüge. |
| `enrichment.max_per_cycle` | Ganzzahl / `6` | Maximale Zahl von Anreicherungsversuchen je Hintergrundzyklus. Höher erhöht API-Last und Callback-Dauer. |
| `enrichment.only_corridor` | Boolean / `true` | `true`: nur Korridorflüge nachladen; `false`: breiterer Bestand und deutlich mehr API-Last. |
| `enrichment.max_attempts` | Ganzzahl / `4` | Maximale Versuche pro Flug. |

Diese Werte werden beim Start eingelesen. Besonders `max_per_cycle` und
`lazy_interval_minutes` beeinflussen die Poll-Callback-Laufzeit und dürfen nicht
isoliert vom OpenSky-Rate-Limit bewertet werden.

## Filter und Flugzeugklassifizierung

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `filters.only_muc_related` | Boolean / `false` | Wenn aktiv, werden nur zum Referenzflughafen passende Routen fachlich berücksichtigt. |
| `filters.ignore_light_aircraft` | Boolean / `true` | Schließt leichte Flugzeuge aus dem normalen Alertpfad aus. |
| `filters.archive_excluded_aircraft` | Boolean / `true` | Behält ausgeschlossene Flugzeuge trotzdem im Archiv. |
| `filters.require_known_civil_for_email` | Boolean / `true` | Fail-closed: automatische Mail nur für bekannte zulässige zivile Klassen. |
| `filters.<klassifikationsliste>` | Liste / optional | Die Engine versteht zusätzliche Klassifikationslisten nur, wenn der jeweilige Codepfad sie explizit abfragt. Nicht dokumentierte Schlüssel nicht spekulativ ergänzen. |

Die konkreten Airliner-/Business-/Helikopter-/Segler-/Militärlisten sind derzeit
Codekonstanten und keine frei veränderbaren Laufzeitparameter. Ein Filterwechsel
ändert nur neue Entscheidungen; das Archiv wird nicht rückwirkend umgeschrieben.

## Logging

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `logging.track_distance_km_lt` | Zahl / `8` km | Historischer Konfigurationswert. Der aktuelle Runtime-Code besitzt dafür keinen direkten Verbraucher; daher nicht als wirksamen Tuningparameter verwenden. |

Der Schlüssel bleibt vorerst aus Kompatibilitätsgründen in der Basis. Eine
spätere Bereinigung muss per Regressionstest klären, ob externe Auswerter ihn
noch lesen.

## Kalibrierung und Statistik-Korridor

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `calibration.corridor_distance_km_lt` | Zahl / `4` km | Maximale Entfernung für den statistischen Core-Korridor. |
| `calibration.corridor_altitude_ft_lt` | Ganzzahl / `10000` ft | Höhenobergrenze des statistischen Core-Korridors. |
| `calibration.loud_distance_km_lt` | Zahl / `4` km | Entfernungsschwelle für die lokale Laut-Heuristik. |
| `calibration.loud_altitude_ft_lt` | Ganzzahl / `7000` ft | Höhenschwelle für die lokale Laut-Heuristik. |
| `calibration.audible_distance_km_lt` | Zahl / `8` km | Entfernungsschwelle für die Hörbarkeits-Heuristik. |
| `calibration.audible_altitude_ft_lt` | Ganzzahl / `10000` ft | Höhenschwelle für die Hörbarkeits-Heuristik. |
| `calibration.observation_distance_km_lt` | Zahl / `12` km | Äußerer Beobachtungsbereich für niedrig fliegende Flugzeuge. |
| `calibration.observation_altitude_ft_lt` | Ganzzahl / `5000` ft | Höhenobergrenze des äußeren Beobachtungsbereichs. |

Diese Werte steuern Klassifizierung, Statistik und UI, aber **nicht** die
Mailberechtigung. Dafür gelten ausschließlich `alert_rules`. Alle
Kalibrierungswerte werden beim Neustart eingelesen.

## Mail – Grundbetrieb und Kanäle

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `email.enabled` | Boolean / `false` | Statischer Hauptschalter. `false` sperrt Mail unabhängig von den HA-Helpern. Produktiv wird er bewusst nur in der lokalen Site-Config aktiviert. |
| `email.kill_switch_entity` | Entity-ID / Mail-Master | HA-Hauptschalter; muss für Versand `on` sein. |
| `email.internal_communication_entity` | Entity-ID / interner Helper | Schaltet internen Protokoll-/Testkanal. |
| `email.dry_run_entity` | Entity-ID / gleicher interner Helper | Kompatibilitätsalias für den internen Kanal. Neue Konfigurationen sollen dieselbe Entity wie `internal_communication_entity` verwenden. |
| `email.external_communication_entity` | Entity-ID / External-Helper | Schaltet den externen SMTP-Kanal. |
| `email.dry_run.enabled` | Boolean / `true` | Statische Freigabe der internen Dry-Run-Konfiguration. Nicht mit dem HA-Helperzustand verwechseln. |
| `email.dry_run.entity` | Entity-ID / interner Helper | Entity innerhalb des Dry-Run-Blocks; soll mit den beiden oberen internen Entity-Feldern übereinstimmen. |

Produktiver externer Betrieb benötigt gleichzeitig `email.enabled=true`,
Mail-Master `on`, External-Helper `on`, zulässige Präsenz und eine positive
Mailentscheidung. Der interne Helper darf für reinen externen Betrieb `off`
sein. Änderungen an den HA-Helpern wirken sofort; Änderungen an Entity-IDs oder
dem statischen Schalter erst nach Neustart.

## Mail – Versandzeitpunkt

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `email.delay_after_overflight_minutes_min` | Zahl / `3` min | Untergrenze der einmalig ausgewählten Verzögerung nach Überflugende. |
| `email.delay_after_overflight_minutes_max` | Zahl / `10` min | Obergrenze der Verzögerung. |
| `email.delay_after_overflight_minutes` | Zahl / `5` min | Legacy-/Fallback-Festwert. Sobald Min oder Max gesetzt ist, ergänzen Min/Max fehlende Grenzen aus diesem Wert. |

Wenn nur der Festwert gesetzt ist, sind Unter- und Obergrenze identisch. Negative
Werte werden aktuell auf null begrenzt; vertauschte Min/Max-Werte werden vom Code
sortiert. Neue Konfigurationen sollen sich darauf nicht verlassen, sondern
gültige, aufsteigende Grenzen liefern.

## Mail – Identität und Empfänger

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `email.from_name` | Text / Platzhalter | Anzeigename des Absenders. Nur lokale Site-Datei. |
| `email.from_email` | E-Mail / Platzhalter | Absenderadresse. Nur lokale Site-Datei. |
| `email.reply_to_name` | Text / Platzhalter | Anzeigename für Antworten. |
| `email.reply_to_email` | E-Mail / Platzhalter | Antwortadresse. |
| `email.to` | Liste / Beispieladresse | Externe Hauptempfänger. Niemals echte Adressen committen. |
| `email.bcc` | Liste / leer | Zusätzliche BCC-Empfänger im externen Betrieb. |
| `email.dry_run.to` | Liste / interne Beispieladresse | Ausschließlich interne Test-/Protokollziele. |
| `email.dry_run.bcc` | Liste / leer | Muss im sicheren Dry-Run leer bleiben. |
| `email.footer` | Text / Platzhalter | Lokale Signatur; persönliche Daten nur in der gitignorierten Site-Datei. |

Empfängeränderungen benötigen AppDaemon-Neustart und einen anschließenden
Preflight. Adressen dürfen weder in Logs noch in commit-fähiger Dokumentation
ausgegeben werden.

## Mail – Präsenz

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `email.presence.mode` | Enum / `always` | `always`, `home_only` oder `away_only`. |
| `email.presence.entity` | Entity-ID / leer | Ausgewertete Präsenz-Entity; bei `always` nicht erforderlich. |
| `email.presence.home_states` | Liste / `["home"]` | Zustände, die als zuhause gelten. |

Die Präsenz wird zum Entscheidungs-/Versandzeitpunkt geprüft. Unbekannte oder
nicht verfügbare Zustände dürfen nicht großzügig als zulässig interpretiert
werden. Fachliche Präsenzparameter gehören seit `260815.03` in JSON, nicht in
`apps.yaml`.

## Mail – Sampling und Mengenbegrenzung

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `email.sampling.probability` | Zahl / `0.8` | Fallback-Wahrscheinlichkeit von 0 bis 1. Regelwerte haben Vorrang; bei mehreren passenden Sample-Regeln gilt der höchste Regelwert. |
| `email.sampling.max_per_hour` | Ganzzahl / `4` | Stunden-Sicherheitsgrenze für `sample`; erhöht allein nicht das Tagesziel. |
| `email.sampling.max_per_slot_per_day` | Ganzzahl / `2` | Kompatibilitäts-Fallback, wenn ein Slot kein eigenes Maximum besitzt. |
| `email.sampling.minimum_gap_minutes_min` | Ganzzahl / `10` | Untergrenze des Mindestabstands. |
| `email.sampling.minimum_gap_minutes_max` | Ganzzahl / `10` | Obergrenze des Mindestabstands; muss mindestens so groß wie das Minimum sein. |
| `email.sampling.selection_seed` | Text / `overflight-monitor` | Stabilisiert Tagesziel und Abstand. Eine Änderung mischt die Auswahl neu und ist daher fachlich relevant. |

Die Reihenfolge ist Stundenlimit → Slot-Tagesziel → Mindestabstand →
Wahrscheinlichkeit. Ein höheres Stundenlimit erzeugt keine zusätzlichen Mails,
wenn bereits das Tagesziel oder der Mindestabstand begrenzt.

## Mail – Zeitfenster

Jedes Objekt unter `email.slots[]` besitzt:

| Feld | Typ | Wirkung |
| --- | --- | --- |
| `id` | Text | Stabile technische Slot-ID; wird in Archiv, Audit und Textauswahl gespeichert. Nicht nachträglich umbenennen. |
| `label` | Text | Anzeigename. |
| `start_hour` | Ganzzahl 0–23 | Inklusive Startstunde in lokaler Zeit. |
| `end_hour` | Ganzzahl 1–24 | Exklusive Endstunde; `24` bezeichnet Mitternacht am Tagesende. |
| `min_emails_per_day` | Ganzzahl ≥0 | Untergrenze des stabilen täglichen Slot-Ziels. |
| `max_emails_per_day` | Ganzzahl ≥ Minimum | Obergrenze des täglichen Slot-Ziels. |

Die aktuelle Basis:

| Slot | Uhrzeit | Min–Max | Durchschnitt |
| --- | --- | ---: | ---: |
| `nachtflugverbot` | 00:00–06:00 | 0–2 | 1 |
| `morning` | 06:00–08:00 | 0–2 | 1 |
| `day` | 08:00–15:00 | 2–6 | 4 |
| `afternoon` | 15:00–18:00 | 2–4 | 3 |
| `evening` | 18:00–21:00 | 2–3 | 2,5 |
| `night` | 21:00–24:00 | 2–3 | 2,5 |

Die Durchschnittssumme beträgt 14. Da Listen beim Site-Merge vollständig
ersetzt werden, muss ein Site-Override von `email.slots` immer die komplette
gewünschte Slot-Liste enthalten.

## Mail – Texte und Templates

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `email.texts_file` | Pfad / `email_texts.json.example` | Primäre Slot-/Tonlagen-Datei. Produktiv typischerweise `email_texts.site.json`; wird per mtime neu geladen. |
| `email.default_template` | Text / `disturbed` | Fallback-Template-ID, wenn kein passender Slot-Text gewählt werden kann. |
| `email.templates.<id>.subject` | Text | Fallback-Betreff mit erlaubten Platzhaltern. |
| `email.templates.<id>.body` | Text | Fallback-Body. |
| `alert_rules[].email_template` | Text | Bevorzugte Fallback-Variante der Regel; bei erfolgreicher Slot-Textauswahl hat die Slot-Datei Vorrang. |

Die parallelen JSON-Templates sind ein Kompatibilitäts-/Fallbackpfad. Neue
produktive Texte sollen in `email_texts.site.json` gepflegt werden.

## Alert-Regeln

`alert_rules` ist eine prioritätsbewertete Liste. Ein Site-Override ersetzt die
gesamte Basisliste.

| Feld | Typ | Wirkung |
| --- | --- | --- |
| `name` | Text | Stabile Regelbezeichnung für Diagnose und Archiv. |
| `distance_km_lt` | Zahl | Mailberechtigung nur unterhalb dieser Entfernung. |
| `altitude_ft_lt` | Ganzzahl | Mailberechtigung nur unterhalb dieser Höhe. |
| `email_action` | Enum | `never`, `sample` oder `always`; Priorität `always > never > sample`. |
| `email_probability` | Zahl 0–1 | Wahrscheinlichkeit bei `sample`; stärkster passender Regelwert gewinnt. |
| `email_template` | Text | Fallback-Textvariante. |

Beispiel (zwei Regeln für tiefe Flüge): Unter 6600 ft `always` (ohne Slot-/Stunden-Quote);
darunter bis 7000 ft weiterhin `sample` mit `email_probability: 1.0` für Flüge, die nur diese
Regel treffen (6600–6999 ft). Bei Mehrfachtreffer gilt `always` > `never` > `sample`.

`always` umgeht Sampling-Stundenlimit, Slot-Ziel, Mindestabstand und
Wahrscheinlichkeit. `sample` mit `email_probability=1.0` umgeht diese Quoten
**nicht**. Änderungen an Höhe oder Entfernung verändern die Mailberechtigung,
nicht den ADS-B-Erfassungsradius.

## OpenSky-Zugang

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `opensky.client_id` | Text / leer | Laufzeitwert wird produktiv aus `secrets.yaml` über `apps.yaml` injiziert. |
| `opensky.client_secret` | Secret / leer | Niemals in JSON, Dokumentation, Tests oder Logs eintragen. |

Die leeren JSON-Felder sind sichere Fallbacks. Produktive Credentials gehören
ausschließlich in Secrets.

## SQLite-Langzeitarchiv

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `long_term_storage.enabled` | Boolean / `false` | Aktiviert das optionale SQLite-Archiv. Produktiv gesperrt, bis externer Backup-/Restore-Nachweis vorliegt. |
| `long_term_storage.database_path` | Pfad / `data/overflights.sqlite` | SQLite-Hauptdatei relativ zum Projekt, sofern kein sicherer absoluter Pfad vorgesehen ist. |
| `long_term_storage.snapshot_path` | Pfad / `data/backup/overflights-snapshot.sqlite` | Atomarer SQLite-Snapshot; muss von der Datenbankdatei verschieden sein. |
| `long_term_storage.snapshot_interval_hours` | Zahl / `24` h | Snapshot-Intervall; muss größer als null sein. |

Die UI darf diesen Block nicht als normalen Slider-/Toggle-Bereich anbieten.
Aktivierung bleibt ein eigener Cutover mit Backup, Restore-Test und Rollback.

## Statistik

| Parameter | Typ / Default | Wirkung |
| --- | --- | --- |
| `statistics.lookback_days` | Ganzzahl / `30` Tage | Zeitraum der gleitenden Statistik. Werte werden intern auf mindestens 1 begrenzt. |
| `statistics.week_count` | Ganzzahl / `12` Wochen | Anzahl ausgewerteter Kalenderwochen; intern mindestens 1. |

Größere Werte erhöhen den ausgewerteten Archivumfang und können Dashboard- und
Sensorberechnung verteuern.

## Runtime-Pfade

| Parameter | Default | Inhalt |
| --- | --- | --- |
| `paths.database` | `data/overflights.txt` | Legacy-/Dateiarchivpfad; im HA-Betrieb ist `.storage` kanonisch. |
| `paths.email_log` | `data/emails.log` | Legacy-Mailprotokoll. |
| `paths.email_audit` | `data/email-audit` | JSONL-Audit, Outbox und Retry-Daten. |
| `paths.error_log` | `data/errors.log` | lokales Fehlerprotokoll. |
| `paths.poll_coverage` | `data/poll-coverage.json` | persistente Poll-Abdeckung. |
| `paths.track_log` | `data/track.jsonl` | Track-/Diagnosedaten. |

Pfade sind Betriebsparameter, keine Slider. Änderungen benötigen Backup,
Migration, Neustart und Prüfung aller bisherigen Datenorte.

## `apps.yaml` – erlaubtes Wiring

Neue Konfigurationen verwenden dort ausschließlich:

| Schlüssel | Zweck |
| --- | --- |
| `module`, `class` | AppDaemon-App laden |
| `project_dir`, `app_dir`, `config` | kanonische App-/Config-Pfade |
| `display_name`, `entity_prefix` | HA-Anzeige und Sensorpräfix |
| `email_notify_service` | interner Notify-Service |
| `email_external_notify_service` | Legacy-Fallback für Extern (HA-Notify); bei aktivem Direct-SMTP ungenutzt |
| `email_smtp_enabled` | Extern per direktem SMTP (smtplib), umgeht HA-`target`-Schema |
| `email_smtp_host` / `port` / `encryption` | SMTP-Transport (`starttls`/`tls`/`none`); Host darf auf `email_imap_host` fallen |
| `email_imap_*` | optionales IMAP-APPEND nach erfolgreichem Extern-Versand |
| `email_imap_receipt_cleanup_enabled` | regelmäßige INBOX-Suche nach DFS-„Eingangsbestätigung“, Verschieben in Papierkorb, JSONL-Log mit heuristischer Zuordnung zur letzten externen Mail |
| `email_imap_receipt_cleanup_interval_seconds` | Intervall in Sekunden (Minimum 300, Default 300 = 5 min) |
| `email_imap_trash_folder` | Papierkorb-Ordner (leer = Server-\\Trash auto) |
| `email_imap_receipt_log` | JSONL-Protokoll relativ zu `project_dir` (Default `data/dfs-receipts.jsonl`) |
| `email_trigger_entity` | manueller „Hat gestört“-Button |
| `opensky_client_id`, `opensky_client_secret` | Secret-Referenzen |

Der Wrapper versteht ältere `poll_interval`, `paths`,
`email_*_communication_entity` und `email_presence_*`-Overrides weiterhin.
Sie sind nicht mehr kanonisch und dürfen nicht in neue `apps.yaml` übernommen
werden, weil sie JSON-Werte unauffällig übersteuern.

Weitere Wrapper-Optionen wie `map_slots`, `map_max_altitude_ft`, `app_slug`,
`storage_basename` oder `ha_storage_path` sind technische
Installations-/Kompatibilitätsoptionen. Sie werden nicht als fachliche
Alltagsparameter oder Slider angeboten.

## Home-Assistant-Laufzeitschalter

| Entity | Bedeutung | Wirkung |
| --- | --- | --- |
| `input_boolean.overflight_monitor_e_mail_aktiv` | Mail-Master | `off` sperrt alle Mailkanäle sofort. |
| `input_boolean.overflight_monitor_external_communication_helper` | Extern | `on` erlaubt bei sonst positiver Policy den externen SMTP-Kanal. |
| `input_boolean.overflight_monitor_email_dry_run` | Intern | `on` erlaubt internen Protokoll-/Testkanal. |
| `input_button.overflight_monitor_hat_gestort` | manuelles Feedback | Speichert Feedback und kann innerhalb des Frischefensters eine manuelle Mailentscheidung auslösen. |

Diese Entities verändern Betriebszustand, aber keine JSON-Defaults. Der
zukünftige Slider-Entwurf ist getrennt in
[parameter-ui-todo.md](./parameter-ui-todo.md) beschrieben.

## Noch nicht frei konfigurierbare Konstanten

Folgende Werte erfordern derzeit Codeänderung und Deployment:

- Zeitzone `Europe/Berlin`;
- Klassifikationslisten und mehrere Sicherheitsgrenzen für Flugzeugtypen;
- Frischefenster und Cooldown des manuellen Buttons;
- Retry-/Terminal-Policy des Mail-Audits;
- Provider-Maximalradius und Placeholder-Erkennung;
- Entscheidungsreihenfolge und Merge-Semantik.

Diese Konstanten dürfen nicht allein deshalb zu Slidern werden, weil sie
technisch als Zahl oder Text vorliegen. Eine UI-Freigabe benötigt jeweils
eigenen Wertebereich, Wirkungserklärung, Validierung, Test und Rollback.

## Änderungssicherheit

Vor jeder produktiven Parameteränderung:

1. aktuellen effektiven Wert und Quelle feststellen;
2. Wechselwirkungen in dieser Referenz prüfen;
3. lokale Site-Config oder Basis ändern;
4. vollständige Tests und `git diff --check`;
5. read-only Replay für Mailparameter;
6. Kommunikations-Gates schließen;
7. Backup und Installer-Dry-Run;
8. deployen und Live-Smoke durchführen;
9. effektive Werte und Versionssensor prüfen;
10. Mailbetrieb nur auf ausdrückliche Freigabe wieder aktivieren.

Bis die geplante Parameter-UI umgesetzt ist, gibt es keine sichere
Sofortübernahme beliebiger JSON-Werte aus dem Dashboard.
