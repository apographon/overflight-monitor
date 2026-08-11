# E-Mail-Texte (Zeitslots)

**Stand:** 10.08.2026 (`260810.01`)

Maschinenlesbar (Git-Vorlage): `engine/email_texts.json.example`  
Live / Site (nicht im Git): `engine/email_texts.site.json`  
Konfiguration: `email.slots` / `email.sampling` / Regel-`email_action` in
Site-Config; Präsenz und Kanäle in `appdaemon/apps.yaml`.

Verwandt: [technikkonzept.md](./technikkonzept.md) ·
[projektstatus.md](./projektstatus.md) · [anforderungen.md](./anforderungen.md) ·
[README.md](./README.md) (Releases) ·
[Zielbild Mailbetrieb](./email-betrieb-zielbild.md) (Audit/Retry/Outbox,
umgesetzt `260810.01`)

## Zeitslots

| ID | Uhrzeit (lokal) | Bedeutung | Default-Quota / Tag |
|----|-----------------|-----------|---------------------|
| `nachtflugverbot` | 00:00–06:00 | Nachtflugverbot | 5 |
| `morning` | 06:00–08:00 | Morgen | 3 |
| `day` | 08:00–15:00 | Tag | 5 |
| `afternoon` | 15:00–18:00 | Nachmittag | 4 |
| `evening` | 18:00–21:00 | Abend | 4 |
| `night` | 21:00–00:00 | Später Abend / Nacht | 3 |

Pro Slot ≥30 Varianten mit Tonlagen `freundlich`, `neutral`, `humorig`,
`leicht_genervt` — jeweils mit `subject` und `body`. Subject und Body müssen
zusammenpassen (Ton + Zeitslot).

Slot-Zuordnung über `closest_at` (sonst `overflight_end`), Zeitzone
`Europe/Berlin`.

## Briefstil

Jeder Body ist ein kurzer Brief:

1. Anrede (slotbezogen, z. B. `Guten Abend sehr geehrte Damen und Herren.`)
2. Sachverhalt mit Platzhaltern
3. Bitte (Abflug so ändern, dass Poing weniger gestört wird)
4. Schlussformel je Ton (`Mit freundlichen Grüßen.` /
   `Mit hörbaren Grüßen.` / `Mit genervten Grüßen.`)

**Kein** Erklären von Anflug/Landung/Einflug.

## Platzhalter (nur im Body-Fließtext)

| Platzhalter | Inhalt | Beispiel |
|-------------|--------|----------|
| `{callsign}` | Rufzeichen | `DGPAN` |
| `{date}` | Datum lokal `TT.MM.JJJJ` | `29.07.2026` |
| `{time}` | Uhrzeit ca. (5-Minuten-Rundung) | `18:05` |
| `{altitude_ft}` | Höhe ca., auf 250 ft gerundet, Tausenderpunkt | `5.500` |

Beispielstil:

> Guten Abend sehr geehrte Damen und Herren.
>
> Am Abend des 29.07.2026 war ein Überflug von DGPAN gegen 18:05 über Poing in
> einer Höhe von ca. 5.500ft deutlich hörbar. Es wäre schön, wenn die Flugzeuge
> den Abflug verändern könnten, damit wir in Poing nicht ständig dieser Störung
> ausgesetzt sind. Ich bitte Sie dies zur Kenntnis zu nehmen.
>
> Vielen Dank und mit freundlichen Grüßen.

**Betreff:** ohne Rufzeichen, inhaltlich zum Body passend
(z. B. `Abendflug über Poing – Bitte um Kenntnisnahme`).

**Footer** (`email.footer`): nur Absender-/Kontaktdaten, **ohne** Grußformel.
Die Grußformel steht im Text und folgt der Tonlage. Der Footer wird nach dem
Body angehängt.

## Versandbedingungen (konfigurierbar)

Alle müssen greifen:

1. `email.enabled=true`
2. Freigabe-Schalter („E-Mail aktiv“ / `kill_switch_entity`) = **`on`**
   (fail-closed)
3. Extern-Kanal aktiv (`external_communication_entity` = **`on`**)
   **oder** Intern-Helper allein (Test/Protokoll an dich);
   Protokollkopie zur Behördenmail nur, wenn Intern zusätzlich **`on`**
4. Präsenz laut `email.presence` / `apps.yaml`
   (`always` = kein Block; `home_only` = nur zuhause, sonst Defer)
5. Delay abgelaufen (`email_due_at`, zufällig 3–10 Min nach Überflugende)
6. Mindestens eine `alert_rules`-Treffer mit Disposition ≠ `never`
7. Bei `email_action: sample`: Stunden-Quote / 15‑Min-Bucket / optional
   `sampling.probability` (Default **1.0**)
8. Slot-Texte: Daypart-Quota nur wenn **keine** Regel-`email_action`
   konfiguriert ist (Legacy); sonst dienen Slots vor allem der Textwahl

**Disposition (`alert_rules[].email_action`):** Priorität
**always > never > sample**. Leere `email.slots` umgehen `never`/`sample`
**nicht** mehr (`260804.06`).

**Stichproben-Quote (Uhr):** Die Stunden-/Bucket-Zählung bezieht sich auf die
**Überflugzeit** (`closest_at` / `overflight_end`), nicht auf die
Wanduhr-Sendezeit. Nach dem Delay (3–10 Min) kann der Versand in die nächste
Uhrzeit fallen, die Quote bleibt in der Ereignis-Stunde — bewusst so
dokumentiert (kein Soft-Bug).

**Kein Backlog:** Bei ausgeschaltetem Master/Kanal werden fällige Auto-Mails
verworfen; beim Wiedereinschalten kein Nachversand alter Schuld
(`260804.01`).

**Empfänger:** Extern = Behörden-`to` nur wenn External-Helper `on`.
Intern allein = Protokollkopie an dich mit Betreff-Präfix `Nur Intern:`.
Bei Extern+Intern zusätzlich BCC-Protokollkopie (`[Protokoll Extern]`).

### Kanal-Matrix (Master muss `on` sein)

Dashboard-UI: Überschrift **eMail Notifier**, Kacheln
**Master (Kill Switch)** · **Extern (Externe eMails)** · **Intern (BCC)**.

| Extern | Intern | Ergebnis |
| --- | --- | --- |
| an | an | Behördenmail + BCC/Protokoll (`[Protokoll Extern] …`) |
| an | aus | Nur Behördenmail (keine Kopie an dich) |
| aus | an | Nur Test/Protokoll an dich (`Nur Intern: …`) |
| aus | aus | Kein Versand; fällige Auto-Mails werden verworfen |

Beim Wiedereinschalten von Master/Extern/Intern: **kein** Backlog-Nachversand.

## Laufzeit-Ablauf (Auto-Mail)

1. Due-Mails nach Delay sammeln
2. Regeln prüfen → sonst `not_selected` / `rule_never`
3. Präsenz → bei `home_only` und nicht zuhause: **defer**
4. Disposition (`always`/`sample`/`never`) + Sample-Quote
5. Slot-/Ton-Text wählen (oder `slots_disabled` ohne Text-Pick)
6. HA-Notify: Extern und/oder Intern-Test (`Nur Intern:`); Archiv:
   `email_status`, Slot-/Ton-IDs — **keine** Subject/Body-Templates am Flug

## Mail-Button (manuell / Feedback)

Entity: `input_button.overflight_monitor_hat_gestort`
(Kanonische Entity: `input_button.overflight_monitor_hat_gestort`; Legacy-IDs sind durch `tests/test_entity_naming.py` gesperrt.)

entity_id nutzen; sonst greift der Button nicht. Guard:
`tests/test_entity_naming.py`.

**Zeitfenster:** Nur Flüge mit Referenzzeit (`closest_at`, sonst Ende/Start)
innerhalb der **letzten 15 Minuten** lösen Feedback + optionale Mail aus.
Ältere Flüge werden ignoriert (kein Fallback auf den letzten Archivflug).

**Doppelklick:** Innerhalb von **30 Sekunden** nach einem erfolgreichen Trigger
für denselben Flug (In-Memory-Reserve + `manual_feedback_at`) werden weitere
Drücke ignoriert — kein zweites Feedback, keine zweite Mail. Danach zählt ein
Druck wieder normal (Feedback-Zähler steigt).

1. Subjektives Feedback am Flug speichern (`manual_feedback_status=recorded`,
   `type=disturbed`, Zeit, Quelle, Zähler) und Archiv schreiben — **unabhängig**
   von Kill-Switch/Dry-Run/Mail.
2. Sensor `sensor.overflight_monitor_last_feedback` aktualisieren.
3. Optional Mail: derselbe Slot-Textpool und dieselbe Empfänger-Policy;
   **umgeht** Slot-Quota und Sampling; Texte immer frisch; keine sticky
   Subject/Body-Templates am Flug.

Push-Benachrichtigungen gibt es nicht.

Unit-Tests: `tests/test_email_slots.py`, `tests/test_email_policy.py`,
`tests/test_entity_naming.py`, `tests/test_overview_hat_gestort.py`.

Auch der Overview-Shortcut auf dem HA-Home-Dashboard muss dieselbe entity_id
drücken (Spiegel: `dashboard/overview-home-schnellzugriff.yaml`).

## Config-Schlüssel (Kurz)

```yaml
# apps.yaml
email_presence_mode: home_only   # always | home_only | away_only
email_presence_entity: device_tracker.example_phone
email_presence_home_states:
  - home
```

```json
"email": {
  "texts_file": "email_texts.site.json",
  "sampling": { "probability": 1.0, "max_per_slot_per_day": 3 },
  "presence": { "mode": "home_only", "entity": "…", "home_states": ["home"] },
  "slots": [
    { "id": "evening", "start_hour": 18, "end_hour": 21, "max_emails_per_day": 4 }
  ]
}
```
