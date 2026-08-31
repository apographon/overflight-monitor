# E-Mail-Texte (Zeitslots)

**Stand:** 31.08.2026 (`260831.03`, live)

Maschinenlesbar (Git-Vorlage): `engine/email_texts.json.example`  
Live / Site (nicht im Git): `engine/email_texts.site.json`  
Konfiguration: `email.slots` / `email.sampling` / Regel-`email_action` und
Präsenz in `config.base.json` plus lokaler Site-Config; Kanalzustände über
HA-Helper.

Verwandt: [technikkonzept.md](./technikkonzept.md) ·
[projektstatus.md](./projektstatus.md) · [anforderungen.md](./anforderungen.md) ·
[README.md](./README.md) (Releases) ·
[Zielbild Mailbetrieb](./email-betrieb-zielbild.md) (Audit/Retry/Outbox,
umgesetzt `260810.01`)

## Zeitslots

| ID | Uhrzeit (lokal) | Bedeutung | Default-Quota / Tag |
|----|-----------------|-----------|---------------------|
| `nachtflugverbot` | 00:00–06:00 | Nachtflugverbot | 0–2 |
| `morning` | 06:00–08:00 | Morgen | 0–2 |
| `day` | 08:00–15:00 | Tag | 2–6 |
| `afternoon` | 15:00–18:00 | Nachmittag | 2–4 |
| `evening` | 18:00–21:00 | Abend | 2–3 |
| `night` | 21:00–00:00 | Später Abend / Nacht | 2–3 |

Pro Slot liegen seit Textkorpus-Version 5 genau 34 Varianten vor: neun
`freundlich`, neun `neutral`, acht `humorig` und acht `leicht_genervt` —
jeweils mit `subject` und `body`. Das sind insgesamt 204 Varianten. Subject und
Body müssen zusammenpassen (Ton + Zeitslot). Die Variante wird zufällig im Slot
gewählt; seit `260816.04` wird der zuletzt verwendete Baustein (Template-ID
**und** öffnender Textstamm) für die nächste Auswahl ausgeschlossen, damit
derselbe Wortlaut nicht direkt hintereinander kommt. Wenn im Slot keine
Alternative mehr bleibt, ist eine Wiederholung weiterhin erlaubt.

Die Spannen aus `260815.02` ergeben zusammen ein durchschnittliches Tagesziel
von 14 Meldungen. Das konkrete Ziel bleibt pro Slot und Datum stabil
pseudozufällig.

Slot-Zuordnung über `closest_at` (sonst `overflight_end`), Zeitzone
`Europe/Berlin`.

Das Tagesziel wird je Slot und Datum stabil pseudozufällig zwischen Minimum
und Maximum gezogen. Es bleibt über Neustarts gleich. Zwischen zwei
automatisch ausgewählten Sample-Mails liegt zusätzlich ein stabil gejitterter
Mindestabstand von 10 Minuten. Damit entstehen weder starre Tagesquoten noch
ein zu dichtes Raster bei Burst-Überflügen.

## Briefstil

Jeder Body ist ein kurzer Brief:

1. Anrede (slotbezogen, z. B. `Guten Abend sehr geehrte Damen und Herren.`)
2. Sachverhalt mit Platzhaltern
3. Bitte (Abflug so ändern, dass Poing weniger gestört wird)
4. Schlussformel je Ton (`Mit freundlichen Grüßen.` /
   `Mit hörbaren Grüßen.` / `Mit genervten Grüßen.`)

**Kein** Erklären von Anflug/Landung/Einflug.

### Natürlichkeit und kontrollierte Unperfektheit

Der Textkorpus soll abwechslungsreich und persönlich formuliert wirken, ohne
den sachlichen Inhalt zu verfälschen. Version 5 ergänzt 24 neue Varianten und
verwendet bewusst unterschiedliche:

- Satzlängen und Absatzrhythmen;
- Anreden und Schlussformeln;
- direkte, zurückhaltende und leicht humorige Formulierungen;
- Übergänge zwischen Sachverhalt und Bitte;
- Intensitäten innerhalb derselben Tonlage.

Sechs der 204 Varianten enthalten genau einen absichtlichen, unkritischen
Flüchtigkeitsfehler im Body. Diese Varianten sind über ihre IDs in
`tests/test_email_slots.py` festgehalten, damit eine automatische
Rechtschreibkorrektur sie nicht versehentlich entfernt oder weitere Fehler
unkontrolliert ergänzt.

**Betreffzeilen an Behörden:** Immer sachlich und neutral — **ohne** Ton-Hinweis
(weder humorig noch genervt noch „freundliche Meldung“). Humor und Intensität
gehören in den Body (Anrede, Formulierung, Schluss). Keine Meta-Formulierungen
(z. B. „mit Augenzwinkern gemeldet“), kein missverständliches „am Tag“
(stattdessen „tagsüber“ oder Tageszeit weglassen), kein irreführendes
„Erneuter …“, wenn der Body keinen Wiederholungsbezug hat. Für `humorig` und
`leicht_genervt` werden dieselben neutralen Betreffzeilen wie bei den
`neutral`-Varianten verwendet.

Für absichtliche Fehler im Body gelten harte Grenzen:

1. niemals im Betreff;
2. niemals in Platzhaltern, Rufzeichen, Datum, Uhrzeit oder Höhenangabe;
3. niemals in Empfänger-, Absender- oder Kontaktdaten;
4. höchstens ein Fehler pro betroffener Variante;
5. keine Änderung der Bedeutung oder des gewünschten Anliegens;
6. nur in einem kleinen Teil des Korpus, nicht in jeder Mail;
7. keine beleidigenden, aggressiven oder rechtlich missverständlichen Fehler.

Die Natürlichkeit soll primär aus echten sprachlichen Varianten entstehen.
Absichtliche Tippfehler bleiben ein seltenes Stilmittel und dürfen nicht die
Glaubwürdigkeit der Meldung beschädigen.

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
7. Flugzeugklasse ist `allowed_airliner` oder `allowed_business_jet`
8. Bei `email_action: sample`: Stunden-Sicherheitsgrenze, zufälliges Slot-
   Tagesziel, gejitterter Mindestabstand und Regel-/Default-Wahrscheinlichkeit
9. Slot bestimmt außerdem Text und Ton

**Disposition (`alert_rules[].email_action`):** Priorität
**always > never > sample**. Leere `email.slots` umgehen `never`/`sample`
**nicht** mehr (`260804.06`).

**Stichproben-Quote (Uhr):** Die Stunden-/Slot-Zählung bezieht sich auf die
**Überflugzeit** (`closest_at` / `overflight_end`), nicht auf die
Wanduhr-Sendezeit. Nach dem Delay (3–10 Min) kann der Versand in die nächste
Uhrzeit fallen, die Quote bleibt in der Ereignis-Stunde — bewusst so
dokumentiert (kein Soft-Bug).

Die Regel `<4 km / <7.000 ft` besitzt `email_probability=1.0`, unterliegt aber
weiterhin Slot-Ziel, Stundenlimit und Mindestabstand. Der restliche
`<4 km / <10.000 ft`-Kernkorridor verwendet standardmäßig `0.8`. Ein Flug muss
nicht als Referenzflughafen-bezogen erkannt sein.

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
4. Flugzeugklassifizierung → unbekannt/ausgeschlossen: keine Mail
5. Disposition (`always`/`sample`/`never`) + Slot-Ziel/Mindestabstand
6. Slot-/Ton-Text wählen (oder `slots_disabled` ohne Text-Pick)
7. HA-Notify: Extern und/oder Intern-Test (`Nur Intern:`); Archiv:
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
   Subject/Body-Templates am Flug. Die Flugzeugklassifizierung bleibt auch im
   manuellen Pfad fail-closed.

Push-Benachrichtigungen gibt es nicht.

Unit-Tests: `tests/test_email_slots.py`, `tests/test_email_policy.py`,
`tests/test_entity_naming.py`, `tests/test_overview_hat_gestort.py`.

Auch der Overview-Shortcut auf dem HA-Home-Dashboard muss dieselbe entity_id
drücken (Spiegel: `dashboard/overview-home-schnellzugriff.yaml`).

## Config-Schlüssel (Kurz)

```json
"email": {
  "texts_file": "email_texts.site.json",
  "sampling": {
    "probability": 0.8,
    "max_per_hour": 4,
    "minimum_gap_minutes_min": 10,
    "minimum_gap_minutes_max": 10
  },
  "presence": { "mode": "home_only", "entity": "…", "home_states": ["home"] },
  "slots": [
    { "id": "evening", "start_hour": 18, "end_hour": 21,
      "min_emails_per_day": 2, "max_emails_per_day": 3 }
  ]
}
```
