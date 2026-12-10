# ForeverAIRP

[English](../README.md) · [Русский](README.ru.md) · [Deutsch](README.de.md) · [Français](README.fr.md) · [Español](README.es.md)

ForeverAIRP übersetzt Nachrichten von Spielern und NSCs in WoW Forever. Über den Stift neben einer Chatzeile kannst du sie übersetzen oder eine Antwort in der Sprache deines Charakters entwerfen. Der Windows-Assistent verarbeitet die ausgewählte Nachricht im Hintergrund.

## Installation und Aktualisierung

1. Kopiere den ganzen Ordner `addon\ForeverAIRP` nach `Interface\AddOns` im Spielverzeichnis. Die Datei muss unter `Interface\AddOns\ForeverAIRP\ForeverAIRP.toc` liegen. Aktiviere das Addon in der Charakterauswahl. Der TOC-Wert ist `16001`. Mit `/dump select(4, GetBuildInfo())` siehst du die Interface-Version deines Clients.
2. Starte `dist\ForeverAIRP.exe` unter Windows. Für die portable EXE ist Python bereits enthalten. Aktualisiere das gesamte Addon und starte Spiel und Assistent nach einem Update neu.

Für den Start aus dem Quellcode benötigst du Python 3.11+ mit Tk. Führe diese Befehle im Projektverzeichnis in PowerShell aus.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m foreverairp
```

Mit 64-Bit-Python erstellt `.\build-exe.ps1` die Datei `dist\ForeverAIRP.exe` mit Übersetzungen, Hinweistönen und Sprachbibliotheken. Zum ersten Build werden Abhängigkeiten heruntergeladen. Für ein eigenes Symbol verwende `.\build-exe.ps1 -IconPath '.\symbol.png'` mit einer quadratischen PNG-Datei ab 256 × 256 Pixeln oder einer ICO-Datei.

Aktiviere auf dem Build-Rechner im Python-Installationsprogramm für Windows die Komponente **tcl/tk and IDLE**. Vor dem Ersetzen der EXE in `dist` öffnet das Skript die Oberfläche mit einem temporären Profil und prüft, ob Tcl/Tk aus der EXE geladen wurde. Die fertige EXE kannst du auf einen Rechner ohne Python kopieren.

## Verbindung und Sprachen

Das Addon übernimmt die Textsprache des Spielclients. Der Assistent verwendet standardmäßig die Anzeigesprache von Windows. Unter **Sprachen und Eingabe → Oberflächensprache (nach Neustart)** kannst du Englisch, Russisch, Deutsch, Französisch oder Spanisch wählen. Speichere die Einstellungen und starte den Assistenten neu. Für weitere Systemsprachen wird Englisch verwendet. Ausgangssprache (`auto` zur Erkennung), Zielsprache für Chat und Sprache für eigene Nachrichten werden separat eingestellt.

- **Kompatibler HTTP-Server.** Gib unter **Verbindung** die Basis-URL (z. B. `http://127.0.0.1:1234/v1`) und bei Bedarf den Schlüssel ein. Lade die Modelle oder gib die Modell-ID ein. Der Assistent nutzt `GET /models` und `POST /chat/completions`. Mit einem lokalen mehrsprachigen Modell mit JSON-Ausgabe bleiben Übersetzung und Kontext auf deinem PC.
- **ChatGPT-Abo.** Melde dich im Systembrowser an und erlaube die Nutzung des Abos. Wähle ein Modell des Kontos. **Konto hinzufügen** registriert ein weiteres Konto. Beim Kontowechsel wird die Modellliste aktualisiert. Ein externer Anbieter erhält die gewählte Nachricht samt Kontext. [Anmeldung](https://developers.openai.com/siwc/token-sharing-open-source/sign-in) · [Kontomodelle](https://developers.openai.com/siwc/token-sharing-open-source/models-and-inference)
- **Proxy.** Der Assistent nutzt für Modellanfragen, Anmeldung und Downloads die Proxy-Einstellungen von Windows einschließlich Ausnahmen, PAC und WPAD. Loopback-Adressen werden direkt erreicht. Mit `$env:FOREVERAIRP_PROXY_MODE = 'environment'` vor dem Start gelten `HTTP_PROXY`, `HTTPS_PROXY` und `NO_PROXY`. Für Protokolle ohne Vorgabe entscheidet Windows. [Windows-Proxy](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpopen)

Die Einstellungen stehen in `%LOCALAPPDATA%\ForeverAIRP\settings.json`. Schlüssel sind der jeweiligen Basis-URL zugeordnet. Windows DPAPI schützt Schlüssel und ChatGPT-Anmeldungen in separaten Dateien.

## Eine Chatnachricht übersetzen

1. Öffne das Fenster mit einem Linksklick auf das Minikartensymbol oder mit `/fairp`. Rechtsklick öffnet die Einstellungen. Ziehe das Symbol an die gewünschte Stelle am Rand.
2. Klicke auf den Stift neben einer Chatzeile. Im aktiven Reiter erscheinen Original, Autor und Kanal. Wähle **Übersetzen**, **Antworten** oder **RP-Antwort**. Ein anderer Klick ersetzt die vorbereitete **Anfrage**. Kopiere sie mit **Strg+C**. Ein kurzer Ton bestätigt den Eingang.
3. Nach dem aufsteigenden Signal drücke **Strg+V** im Anfrage- oder Übersetzungsfeld. Zu Antworten erscheinen sowohl der Text für den Chat als auch die Übersetzung der Antwort zum Gegenlesen. Die RP-Antwort verwendet den Stil des Charakterprofils oder die allgemeine RP-Anweisung.
4. Bearbeite die Antwort bei Bedarf. Mit **Antwort übersetzen** kannst du den geänderten Text erneut prüfen. **In Chat einfügen** setzt ihn ins Eingabefeld. Wähle den Kanal und sende mit **Enter**. Lange Nachrichten werden in Teilen bis 255 Byte eingefügt. Klicke nach jedem gesendeten Teil erneut. Felder lassen sich mit **Strg+A**, **Strg+C** kopieren.

### Eigener Text und Sitzungen

Wähle **Eigener Text** und schreibe unter **Dein Text**. **Übersetzen** überträgt den Text in die eingestellte Zielsprache für eigene Nachrichten. **RP übersetzen** verwendet zusätzlich den Charakterstil. Kopiere die Anfrage und füge das Ergebnis nach dem Signal ein. Prüfe oder bearbeite **Übersetzung für den Chat** und füge sie in die Chateingabe ein. **Weiterer Text** beginnt eine neue Nachricht. **Chatnachricht** führt zum ausgewählten Gesprächspartner zurück.

Die aktive Sitzung ist gold unterstrichen. **+** neben den Reitern öffnet eine neue. Jeder Reiter behält Modus und Entwurf. **Sitzung löschen** entfernt nach Bestätigung auch Verlauf und Entwurf. Nach dem Löschen des letzten Reiters öffnet sich ein leerer. Schließen und erneutes Öffnen startet eine Sitzung. Ältere Reiter bleiben bis zum Löschen oder Neuladen der Spieloberfläche verfügbar. **−** und **+** in der Titelleiste klappen das Fenster ein und aus. Die ausgeklappte Größe ist fest. Lange Texte scrollen im jeweiligen Feld.

**Verlauf** zeigt Sprecher, Originale und Antworten. Der KI-Vorschlag wird beim Einfügen in den Chat durch deine dann aktuelle Fassung ersetzt. **Verlauf mitsenden** schickt frühere Beiträge der aktiven Sitzung mit. In das Paket passen bis zu 49.152 Zeichen. Es werden die jüngsten vollständigen Einträge übernommen. Die Voreinstellung für neue Sitzungen findest du per Rechtsklick auf das Minikartensymbol.

### Zwischenablage und Transaktionen

Unter **Bereit fürs Spiel** stehen Zeitpunkt, Status, Aktion, Autor und Text jeder Transaktion. Der farbige Pfad zeigt **Warten → Einlesen → Übersetzung läuft → Zugestellt**. Einlesen umfasst das Lesen der Paketmetadaten. Zugestellt bestätigt das Schreiben des Ergebnisses in die Zwischenablage. Warteschlange, Spracheingabe, belegte oder geänderte Zwischenablage und Fehler haben eigene Status.

Öffne eine Zeile per Doppelklick oder **Enter**. In den Details siehst du den zeitlichen Ablauf, Original, Ergebnis und die vollständigen Pakete. Kopiere das Anfragepaket für eine Wiederholung oder das Ergebnispaket zum Einfügen. Der Assistent prüft vor dem Ersetzen unter derselben Windows-Sperre Änderungsnummer und Inhalt der ursprünglichen `FARP2;Q,`-Anfrage. Kopierst du inzwischen etwas anderes, bleibt dieses erhalten. Hole das `FARP2;R,`-Paket dann aus den Details. Ein gespeichertes Ergebnis lässt sich auch nach einem Neustart ohne erneuten Modellaufruf abrufen. Das Addon ordnet es anhand von Anfrage, Aktion und Ursprungsnachricht der richtigen Sitzung zu.

### Journal, Profil und Stimme

- `/fairp journal` öffnet Erklärungen, drei Antwortvorschläge, eigene Nachrichten und **Sprache**. `/fairp history` zeigt nach Kanal filterbare Übersetzungen. `/fairp draft` öffnet bearbeitbare Nachrichtenteile. `/fairp import` fokussiert das Ergebnisfeld und `/fairp export` bereitet eine Übersetzung vor.
- Speichere unter **Charakterwissen** Vorgeschichte, Sprechstil, Weltwissen und Glossar unter dem vollen Charakternamen. Der persönliche Stil hat Vorrang. Profile und Ergebnisse stehen in `%LOCALAPPDATA%\ForeverAIRP\context.sqlite3`. Für ältere Anfragen kann der Assistent bis zu acht frühere Nachrichten desselben Sprechers und Kanals heranziehen.
- Aktiviere `/chatlog` und wähle unter **Sprachen und Eingabe** die Datei `Logs\WoWChatLog.txt`. **Neue Zeilen lesen** beginnt am Dateiende. Wähle Nachrichten mit Strg oder Umschalt, übersetze und kopiere sie. `/fairp legacyimport` nimmt manuelle FARP1-Ergebnisse an. `/fairp legacy` exportiert bis zu acht wartende Nachrichten.
- Lade **Whisper small (486 MB)** oder wähle einen lokalen CTranslate2-Modellordner. Der Download kann abgebrochen und mit bereits geprüften Dateien fortgesetzt werden. Für den Quellstart installiere `.\.venv\Scripts\python.exe -m pip install -e ".[voice]"`. Kopiere eine Sprachanfrage aus dem Journal. Halte nach der Bereitschaftsmeldung **F8** gedrückt und lasse die Taste zur Erkennung los. Bis zu 60 Sekunden Audio werden lokal verarbeitet. Der Anbieter erhält Transkript und Kontext. Ausschalten des Mikrofons gibt die Warteschlange frei. Ohne Sprachanfrage landet das Diktat im Entwurfsfeld. Windows kann eingehende Übersetzungen auf Wunsch vorlesen. [Whisper-Modell](https://huggingface.co/Systran/faster-whisper-small/tree/536b0662742c02347bc0e980a01041f333bce120)

## Tests

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\build\venv\Scripts\python.exe -m unittest discover -s tests -p test_build.py -v
```

Die Tests verwenden die echten Lua-Dateien mit simuliertem Spiel-API, Tk, einen lokalen HTTP-Testserver und kurze PCM-Aufnahmen. Prüfe im Spiel eine Spieler- und eine NSC-Zeile, eine überarbeitete Antwort, Sitzungswechsel und das manuelle Einfügen. Teste Mikrofon und autorisierten Anbieter mit deiner eigenen Konfiguration.
