# Zielbild: robuster Betrieb der Overflight-Mailings

**Status:** ✅ seit `260810.01` umgesetzt und in späteren Releases produktiv
übernommen; Spec bleibt Abnahme-/Referenzdokument. Der vollständige
SMTP-/Notify-End-to-End-Nachweis bleibt als `IA-008` offen.
**Stand:** 10.08.2026; Statusabgleich 15.08.2026 (`260815.07`)
**Zweck:** Umsetzungsauftrag und Abnahmespezifikation (Referenz)  
**Scope:** Mailauswahl, Versand, Audit-Historie, Home-Assistant-Darstellung,
Fehlerbehandlung, Migration und Tests. Die Erkennung der Überflüge selbst ist
nicht Gegenstand dieses Pakets.

Verwandte Dokumente:
[Implementierungs-Backlog](./implementation-audit-todo.md) ·
[Umsetzungs-Handover](./email-betrieb-implementation-handover.md) ·
[E-Mail-Texte](./email-texte.md) ·
[Technikkonzept](./technikkonzept.md) ·
[AppDaemon-Installation](./installation-appdaemon.md)

## 1. Ergebnis und verbindliche Architekturentscheidung

Die vollständige Mailhistorie darf nicht in einem Home-Assistant-Sensor
gespeichert werden. Home Assistant erhält nur kleine, aktuelle Zustände und
Fehlerflags. Die vollständige, unveränderliche Historie bleibt in einem
AppDaemon-eigenen Audit-Journal erhalten.

Damit wird `sensor.overflight_monitor_email_log` nicht ersatzlos verkleinert:
Die Historie wechselt nur ihren Darstellungsort. Die bestehende Datei
`emails.log` darf bei der Migration weder gekürzt noch überschrieben noch
gelöscht werden.

Zielaufteilung:

| Ebene | Inhalt | Aufbewahrung |
| --- | --- | --- |
| HA-Entitäten | Guard, letzter Ausgang, offener Fehler, Anzahl fälliger Vorgänge | klein und Recorder-tauglich |
| strukturiertes Audit-Journal | jeder Auswahl-, Versand- und Fehlerübergang | dauerhaft, keine Default-Löschung |
| Mailbox „Gesendet“ | Original der tatsächlich eingereichten externen Nachricht | nach separatem Live-Nachweis |
| AppDaemon-Log | technische Diagnose, aggregiert und rotiert | betrieblich begrenzt, kein Fachaudit |

**Nicht verwenden:** MQTT. Für diesen lokalen, von AppDaemon gesteuerten Ablauf
entsteht dadurch kein fachlicher Vorteil. AppDaemon publiziert die wenigen
Zustände direkt nach Home Assistant.

## 2. Aktueller Befund

Die folgenden Punkte sind im aktuellen Code nachweisbar und müssen bei der
Umsetzung berücksichtigt werden:

1. `_publish_email_log()` liest bei jedem Poll die komplette `emails.log`,
   veröffentlicht die letzten 40 Zeilen doppelt als `lines` und `text` und
   verändert immer `updated_at`. Dadurch entstehen große Recorder-Payloads und
   unnötige neue Zustände, auch wenn kein Mailereignis hinzugekommen ist.
2. `read_email_log_tail()` verwendet `read_text()` und lädt mit wachsendem Log
   die vollständige Datei in den Speicher.
3. `build_email_message()` läuft in `_dispatch_email_channel()` vor dem
   `try`-Block. Fehler bei Textdatei, Template, Platzhaltern oder Konfiguration
   erzeugen daher keinen vollständigen Audit-Eintrag dieses Versuchs.
4. Ein erfolgreicher externer Serviceaufruf mit fehlgeschlagener interner
   Protokollkopie wird insgesamt als `ok` behandelt. Der Teilfehler ist nur
   Freitext und nicht separat wiederholbar.
5. Ein erfolgreicher `call_service()`-Rücklauf beweist nur die Annahme durch
   Home Assistant, nicht die Zustellung beim Empfänger. Der belastbare Status
   heißt daher `submitted`, nicht `sent` oder `delivered`.
6. Bei einem Notify-Fehler bleibt die Auto-Mail offen und wird derzeit in jedem
   Poll erneut versucht. Es fehlen persistente Versuchszahl, `next_retry_at`,
   Maximalzahl und Backoff.
7. Zwischen Serviceaufruf und persistiertem Ergebnis besteht ein
   Absturzfenster. Nach Neustart kann derselbe externe Vorgang erneut gesendet
   werden.
8. Manuelle Mailings werden nicht durchgängig mit einem eindeutigen,
   persistenten Versandstatus am Flug dokumentiert.
9. Ungültige Werte in `email_due_at` werden still übersprungen und können
   dauerhaft offen bleiben.
10. Schreibfehler der `emails.log` werden nur geloggt. Nach erfolgreicher
    externer Einreichung darf ein Audit-Schreibfehler niemals einen erneuten
    externen Versand auslösen, muss aber als eigener Betriebsfehler sichtbar
    werden.
11. `ErrorLog.write()` hängt unbegrenzt an `errors.log` an. Wiederholte gleiche
    Fehler werden weder aggregiert noch rotiert.
12. Fehler des Mailpfads landen nicht konsistent im zentralen `ErrorLog`; ein
    Teil erscheint nur im AppDaemon-Log.
13. `email_pick` kann bei Abbruch nach der Textauswahl im Datensatz hängen
    bleiben. Auswahlzustand und dauerhafte Versanddaten sind nicht sauber
    getrennt.
14. Auto- und manueller Pfad können ohne persistente, kanalbezogene
    Idempotenz denselben Flug parallel oder nach einem Neustart bearbeiten.

Diese Liste ergänzt die offenen Punkte aus `implementation-audit-todo.md`, besonders
den realen SMTP-/Notify-Vertrag, die mehrdeutigen Versandzustände, die
Idempotenz und das unbeschränkte Fehlerlogging.

## 3. Zielzustände in Home Assistant

Home Assistant ist eine kompakte Betriebsansicht, nicht das Audit-Archiv.
Alle Attribute müssen ausschließlich skalare, begrenzte Werte enthalten. Keine
Listen mit Logzeilen, kein kompletter Betreff oder Nachrichtentext, keine
Empfängeradressen und kein Dateipfad.

| Entität | Zustand | Erlaubte Attribute | Zweck |
| --- | --- | --- | --- |
| `sensor.overflight_monitor_email_guard` | `armed` / `blocked` | vorhandene Policy-Codes und Kanalmodus | vorhandenen Guard beibehalten |
| `sensor.overflight_monitor_email_last_result` | `none`, `submitted`, `partial`, `failed`, `suppressed`, `simulated`, `unknown` | Zeitpunkt, Ursprung, Kanal, Callsign, stabiler Ergebnis-/Fehlercode | letzter fachlicher Ausgang |
| `binary_sensor.overflight_monitor_email_problem` | `on` / `off` | `code`, `since`, `last_error_at`, `retry_at`; `device_class: problem` | sofort sichtbares Fehlerflag |
| `sensor.overflight_monitor_email_pending` | nichtnegative Ganzzahl | optional `oldest_due_at`, `next_retry_at` | offene oder fällige Vorgänge |

`sensor.overflight_monitor_email_log` bleibt während der Migration kompatibel,
wird aber kompakt:

- Zustand: Gesamtzahl der übernommenen Audit-Ereignisse oder `unknown`, wenn
  diese nicht zuverlässig bestimmbar ist.
- Attribute: höchstens `last_event_at`, `last_status`, `last_channel`,
  `last_origin`, `last_error_code` und `legacy=true/false`.
- Zu entfernen: `lines`, `text`, `path`, Empfänger, Betreff und das bei jedem
  Poll neu erzeugte `updated_at`.
- Nach Anpassung des Dashboards kann die Entität als veraltet markiert und in
  einer späteren Hauptversion entfernt werden.

Publikationsregeln:

- `set_state()` nur aufrufen, wenn sich Zustand oder normalisierte Attribute
  wirklich geändert haben.
- Attribute zusammen unter 2 KiB halten; Zielwert unter 1 KiB.
- Technische Exceptions auf stabile Codes abbilden. Rohtexte und Tracebacks
  gehören ausschließlich in das private Diagnose-Log.
- `email_problem` bleibt so lange `on`, bis der betreffende Fehler behoben oder
  ausdrücklich quittiert ist. Ein späterer erfolgreicher, anderer Vorgang darf
  einen persistierenden Journal-/Konfigurationsfehler nicht verdecken.

## 4. Dauerhafte Historie

### 4.1 Sofortmaßnahme ohne Historienverlust

Die vorhandene `emails.log` bleibt bytegenau erhalten und wird zunächst weiter
append-only beschrieben. Nur ihre Veröffentlichung als HA-Attribut wird
beendet. Vor dem Deployment sind Dateigröße, Zeilenzahl, SHA-256 und Pfad zu
protokollieren. Nach dem Deployment müssen dieselben Altzeilen weiterhin
vorhanden sein.

Das bisherige Dashboard-Unterfenster mit 40 Rohzeilen wird durch Karten für
Guard, letzten Ausgang, Fehlerflag und Warteschlange ersetzt. Ein Hinweis nennt
den privaten Audit-Speicherort, veröffentlicht den Pfad aber nicht als
Entity-Attribut.

### 4.2 Strukturiertes Zieljournal

Neue Ereignisse werden in einem versionierten JSONL-Journal gespeichert, zum
Beispiel unter `data/email-audit/YYYY-MM.jsonl`. Eine Zeile ist genau ein
Ereignis. Monatswechsel legt eine neue Datei an; alte Dateien werden weder
automatisch gelöscht noch überschrieben. Dieses Format ist unabhängig von der
noch nicht freigegebenen SQLite-Aktivierung des Flugarchivs.

Verbindliche Felder je Ereignis:

```json
{
  "schema_version": 1,
  "event_id": "uuid",
  "occurred_at": "UTC-ISO-8601",
  "mail_job_id": "stabiler Schlüssel",
  "flight_id": "stabile Flug-ID",
  "origin": "auto|manual",
  "feedback_count": 1,
  "channel": "external|internal_protocol|internal_test",
  "from_status": "prepared",
  "to_status": "submitting",
  "result_code": "notify_call_started",
  "attempt": 1,
  "next_retry_at": null,
  "message_sha256": "Hash über normalisierten Betreff und Body",
  "template_id": "optional",
  "slot_id": "optional",
  "tone": "optional"
}
```

Datenschutz und Betrieb:

- Keine Zugangsdaten oder Tokens schreiben.
- Empfänger im Journal standardmäßig als stabile Rollen
  (`authority`, `internal_archive`) speichern, nicht als Klartextadressen.
- Betreff und Body nicht in HA-Zustände übernehmen. Im Journal reichen
  Template-Metadaten und `message_sha256`; die Originalnachricht soll nach dem
  noch ausstehenden Live-Nachweis in der Mailbox „Gesendet“ liegen.
- Datei mit restriktiven Rechten anlegen und in HA-/Synology-Backup aufnehmen.
- Append muss Flush und `fsync` verwenden. Ein unvollständiger letzter
  JSONL-Datensatz muss beim Start erkannt, isoliert und als
  `audit_corrupt_tail` gemeldet werden; frühere gültige Zeilen bleiben nutzbar.
- Eine kleine, atomar ersetzte Statusdatei darf den aktuellen Zustand je
  `mail_job_id` materialisieren. Das JSONL-Journal selbst bleibt append-only.

Die alte `emails.log` wird nicht automatisch in JSONL umgeschrieben. Sie wird
als `legacy` registriert und dauerhaft aufbewahrt. Eine optionale spätere
Migration muss Anzahl und Hash vor/nach der Konvertierung nachweisen.

## 5. Versandmodell und Idempotenz

Ein Mailing besteht aus einem fachlichen Job und null bis mehreren
kanalbezogenen Zustellversuchen.

Stabile Job-IDs:

- Auto extern: `flight_id:auto:external`
- Auto Protokollkopie: `flight_id:auto:internal_protocol`
- Manueller Versand: `flight_id:manual:manual_feedback_count:channel`
- Interner Test: entsprechend mit Kanal `internal_test`

Die Job-ID darf nie aus Betreff, Zeitstempel des Versuchs oder zufälliger
Templatewahl gebildet werden. Ein Retry behält Job-ID, Nachricht und
Idempotency-Key; nur `attempt` wird erhöht.

Verbindliche Zustandsmaschine:

```text
selected -> prepared -> submitting -> submitted
    |           |             |
    |           |             +-> unknown
    |           +-> failed_retryable -> prepared
    +-> not_selected / suppressed / expired / failed_terminal

submitted external + failed internal_protocol = partial
```

Regeln:

1. `prepared` einschließlich finalem Nachrichtenhash und Job-ID muss dauerhaft
   geschrieben sein, bevor ein externer Service aufgerufen wird. Wenn das
   Audit nicht beschreibbar ist, erfolgt kein externer Versand.
2. Direkt vor `call_service()` wird `submitting` dauerhaft geschrieben.
3. Nach fehlerfreiem Rücklauf wird `submitted` geschrieben. Dieser Status
   bedeutet nur Übergabe an Home Assistant.
4. Findet der Neustart einen Job in `submitting`, wird er zu `unknown`. Ohne
   echte Idempotenzunterstützung des SMTP-/Notify-Providers erfolgt kein
   automatischer externer Retry; sonst droht Doppelversand.
5. Externer Versand und interne Protokollkopie werden separat gespeichert.
   Fehler der Protokollkopie dürfen keine zweite externe Mail auslösen.
6. Ein manueller Feedbackeintrag bleibt unabhängig vom Mailausgang erhalten.
   Die Mail bekommt trotzdem einen eigenen, persistenten Status.
7. Die bestehende Semantik „Master/Kanal aus erzeugt keinen Backlog“ bleibt:
   fällige Jobs werden mit stabilem Grund `suppressed_mail_off` oder
   `suppressed_channel_off` abgeschlossen.
8. Präsenzbedingtes `defer` erhält ein konfigurierbares `expires_at`. Nach dem
   Ablauf wird `expired`, nicht später überraschend versendet.

## 6. Fehlerklassen und Behandlung

| Fehlerklasse | Beispiele | Status | Automatik |
| --- | --- | --- | --- |
| Konfiguration | Empfänger fehlt, Notify-Name ungültig, Template fehlt | `failed_terminal` | kein Retry; Problemflag an |
| Nachrichtenerzeugung | ungültige Platzhalter/Textdatei/Encoding | `failed_terminal` | auditieren; kein Serviceaufruf |
| absichtliche Sperre | Master/Kanal aus, Regel `never`, abgelaufen | `suppressed` / `not_selected` / `expired` | kein Retry, kein Backlog |
| vorübergehender Dienstfehler | HA-Service nicht verfügbar, eindeutig vor Annahme gescheitert | `failed_retryable` | persistentes Backoff und Maximalzahl |
| unklare Annahme | Timeout/Absturz nach Beginn des Serviceaufrufs | `unknown` | extern kein automatischer Retry |
| Teilfehler | extern `submitted`, Protokollkopie fehlgeschlagen | `partial` | nur internen Kanal wiederholen |
| Audit-Schreibfehler vor Versand | Datei voll, Rechte, I/O | `failed_terminal` | fail-closed; kein externer Versand |
| Audit-Schreibfehler nach Übergabe | HA nahm Auftrag an, Ergebnis nicht schreibbar | `unknown` + Audit-Problem | keinen externen Blind-Retry |
| beschädigtes `email_due_at` | nicht parsebares Datum | `failed_terminal` | Fehlercode statt ewiger Warteschleife |

Retry-Vorgabe für eindeutig retryfähige Fehler:

- höchstens drei Versuche;
- Backoff 1, 5 und 15 Minuten, jeweils mit kleinem Jitter;
- `attempt`, `last_attempt_at` und `next_retry_at` vor Neustarts persistieren;
- nach dem dritten Fehler `failed_terminal` und Problemflag setzen;
- keine Retry-Schleife im Poll-Intervall;
- manuelle Wiederaufnahme nur über eine explizite Service-/Admin-Aktion, die
  im Audit als eigenes Ereignis erscheint.

Exception-Texte werden bereinigt und begrenzt. Stabile Codes wie
`notify_unavailable`, `recipient_missing`, `template_invalid`,
`audit_write_failed`, `submit_outcome_unknown` und `retry_exhausted` steuern
Dashboard und Tests. Tracebacks bleiben im privaten technischen Log.

## 7. Technisches Fehlerlogging

`errors.log` ist nicht das Mailaudit. Es benötigt dennoch eine Begrenzung:

- zeit- oder größenbasierte Rotation mit komprimierten Archiven;
- konfigurierbare Aufbewahrung, standardmäßig beispielsweise 90 Tage für
  technische Diagnose;
- identische Fehlerbursts nach Schlüssel aggregieren: erste Meldung sofort,
  danach Zähler und periodische Zusammenfassung;
- Schreiben des Fehlerlogs darf den Poll-Zyklus nicht beenden;
- wenn Fehlerlog und Audit beide nicht beschreibbar sind, setzt der Wrapper
  nach Möglichkeit das HA-Problemflag `logging_unavailable` und bleibt für
  externe Kommunikation fail-closed.

Die begrenzte Aufbewahrung betrifft nur technische Diagnose. Das fachliche
Mailaudit besitzt keine Default-Retention.

## 8. Konkrete Änderungen für den Coding Agent

### Paket A – Recorder-Problem sofort beseitigen

1. In `appdaemon/apps/overflight_monitor/overflight_monitor.py`
   `_publish_email_log()` durch kompakte Publikation ersetzen.
2. In `engine/overflight_monitor.py` das vollständige Einlesen der Datei aus
   dem Poll-Pfad entfernen. Falls für die Übergangsphase die letzte Zeile nötig
   ist, vom Dateiende begrenzt lesen.
3. Unveränderte normalisierte Zustände nicht erneut publizieren.
4. Dashboard `dashboard/overflight-monitor.yaml` auf Guard, Last Result,
   Pending und Problemflag umstellen; Rohtextansicht entfernen.
5. Die vorhandene `emails.log` nicht verändern.

### Paket B – strukturiertes Audit und Zustandsmodell

1. Eigenes Modul `engine/email_audit.py` anlegen; keine Auditlogik im HA-Wrapper
   verstreuen.
2. Versioniertes Ereignismodell, JSONL-Append, Monatsdateien, Materialisierung
   und Start-Recovery implementieren.
3. Kanalbezogene Job-ID und Statusübergänge implementieren.
4. Legacy-Log registrieren und Bestandsnachweis erzeugen; keine automatische
   Konvertierung oder Löschung.
5. HA-Projektion ausschließlich aus dem materialisierten Zustand erzeugen.

### Paket C – Versandpfad härten

1. Nachrichtenerzeugung in den abgesicherten und auditierten Ablauf ziehen.
2. Vor externem Versand `prepared` und `submitting` dauerhaft schreiben.
3. Interne und externe Zustellung in getrennte Versuche aufteilen.
4. `submitted`, `partial`, `unknown`, terminale und retryfähige Fehler sauber
   unterscheiden.
5. Persistentes Backoff und Maximalversuche ergänzen.
6. `email_pick` nur als kurzlebige Auswahl verwenden und in jedem Exitpfad
   bereinigen; finale Template-Metadaten gehören zum Mailjob.
7. Manuellen Mailstatus ebenso vollständig persistieren wie Auto-Mailstatus.
8. Eine Start-Recovery für `prepared`, `submitting` und fällige Retries
   implementieren.

### Paket D – Preflight, Diagnose und Betriebsfreigabe

1. Beim Start Mailkonfiguration, Templates, Empfängerrollen, Servicebezeichner
   und Schreibbarkeit des Auditpfads prüfen, ohne eine Mail zu senden.
2. Rotierendes, aggregiertes technisches Errorlog implementieren.
3. Einen internen Testmodus bereitstellen, der niemals externe Ziele anspricht.
4. Den realen HA-Notify-/SMTP-Vertrag in einer Staging-Abnahme prüfen:
   Empfänger, Header, Fehlerverhalten und Bedeutung des Rücklaufs.
5. Erst danach externen Kanal produktiv freigeben.

Paket A ist ein kleiner, separat deploybarer Sofortfix. Pakete B und C sollen
gemeinsam freigegeben werden, weil ein neuer Versandstatus ohne dauerhaftes
Audit keinen verlässlichen Cutover ergibt.

## 9. Verpflichtende Tests

Mindestens folgende Regressionstests ergänzen:

1. HA-Payload enthält weder `lines` noch `text`, Empfänger, Betreff oder Body
   und bleibt unter 2 KiB.
2. Ohne neues Ereignis erfolgt kein weiterer `set_state()`-Aufruf.
3. Eine große Legacy-Logdatei wird im Poll-Pfad nicht vollständig gelesen.
4. Fehler in `build_email_message()` erzeugt einen terminalen Audit-Eintrag
   und keinen Notify-Aufruf.
5. Audit-Schreibfehler bei `prepared` verhindert externen Notify-Aufruf.
6. Extern erfolgreich, Protokollkopie fehlgeschlagen ergibt `partial`; Retry
   ruft nur den internen Kanal auf.
7. Notify-Exception vor Annahme setzt Backoff; kein Versuch vor
   `next_retry_at`; nach drei Versuchen terminal.
8. Neustart bei `submitting` ergibt `unknown` und keinen automatischen externen
   Doppelversand.
9. Derselbe Auto-Job wird bei zwei Polls nur einmal extern eingereicht.
10. Zwei manuelle Feedbacks nach Ablauf des Cooldowns besitzen unterschiedliche
    Job-IDs; ein Doppelklick innerhalb des Cooldowns bleibt wirkungslos.
11. Ungültiges `email_due_at` wird terminal mit stabilem Fehlercode beendet.
12. Master/Kanal aus bleibt `suppressed` und erzeugt nach Einschalten keinen
    Backlog.
13. Deferral läuft nach `expires_at` in `expired`, nicht in verspäteten Versand.
14. Unvollständige letzte JSONL-Zeile erhält frühere Ereignisse und setzt
    `audit_corrupt_tail`.
15. Monatswechsel legt neue Datei an; alte Monatsdatei bleibt bytegleich.
16. Fehlerburst wird aggregiert und Rotation erhält Diagnosearchive.
17. Fehler beim Audit nach einem angenommenen Notify führt zu `unknown`, nicht
    zu einem automatischen externen Retry.
18. Alle vorhandenen Mailpolicy-, Slot-, Delay- und Feedbacktests bleiben grün.

Für HA-abhängige Logik ist ein AppDaemon-Fake mit State-, Event-, Service- und
Scheduler-Verhalten zu verwenden. Mock-Tests des bloßen `call_service()`-Aufrufs
ersetzen den späteren Staging-Nachweis des realen Notify-Vertrags nicht.

## 10. Migration und Rollback

Vor Deployment:

1. externen Kanal ausschalten;
2. Pfad, Größe, Zeilenzahl und SHA-256 der bestehenden `emails.log` sichern;
3. Home-Assistant- und AppDaemon-Backup erstellen;
4. neuen Auditpfad in das Synology-Backup aufnehmen;
5. Paket A deployen und Recorder-Verhalten beobachten;
6. Pakete B/C zunächst nur im internen Testmodus deployen.

Cutover:

- Bereits verarbeitete Flüge nicht pauschal erneut zu Jobs machen.
- Offene Legacy-Vorgänge beim Start mit stabilem Grund
  `suppressed_before_audit_cutover` abschließen, sofern keine eindeutig
  persistierte Job-ID existiert. So entsteht kein Überraschungs-Backlog.
- Altlog unverändert behalten und im neuen System als Legacy-Bestand anzeigen.
- Nach internem Test und realem SMTP-Vertragsnachweis externen Kanal bewusst
  aktivieren.

Rollback:

- externer Kanal zuerst ausschalten;
- Code auf vorherige Version zurücksetzen, Auditdateien aber niemals löschen;
- keine `unknown`- oder `submitting`-Jobs automatisch extern nachholen;
- anhand Job-ID, Legacy-Log und empfangener Mailbox manuell entscheiden.

## 11. Abnahmekriterien

Das Paket ist erst abgeschlossen, wenn alle folgenden Aussagen belegt sind:

- [x] Keine vollständige Mailhistorie befindet sich in HA-State oder Attributen.
- [x] Die bisherige `emails.log` ist unverändert erhalten (append-only /
  unangetastet).
- [x] HA Recorder: keine großen Rohlog-Attribute mehr (kompakte Ops-Projektion).
- [x] Jeder neue fachliche Mailübergang besitzt genau einen strukturierten
  Audit-Eintrag mit stabiler Job-ID.
- [x] Externe Einreichung ist bei nicht beschreibbarem Audit fail-closed.
- [x] Neustart und Retry können keine bereits eingereichte externe Mail blind
  duplizieren.
- [x] Ein Fehler der internen Protokollkopie löst niemals einen erneuten externen
  Versand aus.
- [x] Dashboard zeigt Guard, letzten Ausgang, offene Vorgänge und aktiven Fehler
  ohne Rohlog.
- [x] Technische Logs sind rotiert/aggregiert, das Fachaudit bleibt dauerhaft.
- [ ] Interner Testmodus und externer Staging-Test sind dokumentiert /
  live nachgewiesen.
- [ ] Backup und testweiser Restore des neuen Auditpfads sind nachgewiesen.
- [x] Vollständige Testsuite ist grün; neue Tests sind den Kriterien zugeordnet
  (`260810.01`, Suite Stand `260810.02`: 191 OK).

**Lokal umgesetzt:** `260810.01`. **Betrieblich offen:** Staging-SMTP,
Audit-Backup/Restore, Prod-Deploy.

## 12. Bewusste Nicht-Ziele

- kein MQTT-Broker und keine MQTT-Entitäten;
- keine Speicherung von Mailbody oder Empfängerlisten im HA Recorder;
- keine automatische Löschung alter Mailaudit-Ereignisse;
- keine Behauptung „zugestellt“, solange nur die Übergabe an den HA-Service
  nachgewiesen ist;
- keine automatische Wiederholung eines externen Vorgangs mit unklarem
  Ausgang;
- keine gleichzeitige Aktivierung des noch nicht abgenommenen SQLite-
  Langzeitarchivs allein wegen dieses Mailpakets.
