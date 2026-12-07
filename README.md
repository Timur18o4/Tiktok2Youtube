# Tiktok2Youtube

Automatisiert den Transfer eigener TikTok-Videos zu YouTube mit Windows-Skripten oder Python. Titel, Beschreibung und Tags werden aus verfügbaren Metadaten übernommen.

## Python-Variante

Voraussetzungen: Python 3.10+, ggf. FFmpeg im PATH, ein Google-Cloud-Projekt mit aktivierter YouTube Data API v3 und OAuth-Client vom Typ Desktop-App. Die OAuth-Datei lokal als `client_secret.json` ablegen. Optional: eigene TikTok-Cookies im Netscape-Format als `cookies.txt` speichern. Niemals diese Dateien veröffentlichen.

```powershell
python -m pip install -r requirements.txt
$env:TT_USERNAME = "DEIN_TIKTOK_NAME"
$env:YT_PRIVACY = "private"
python tt2yt.py --once
```

Beim ersten Upload erfolgt die Google-OAuth-Anmeldung. `python tt2yt.py` startet den wiederkehrenden Abruf (standardmäßig alle 20 Minuten). Die Download-Archivdatei und SQLite-Upload-Datenbank unterstützen die Dublettenvermeidung. Status: `private` (Standard), `unlisted` oder `public`. Weitere Umgebungsvariablen: `CHECK_EVERY_SECONDS`, `APP_DIR`, `YT_CATEGORY_ID`.

## Windows-Variante

Die Original-Batch-Variante benötigt `yt-dlp.exe` und ein kompatibles `youtubeuploader.exe` (mit dessen eigener lokaler OAuth-Konfiguration). Die Programme separat aus ihren offiziellen Quellen beziehen und neben `tt2yt.bat` ablegen. Die genaue Version des ursprünglichen YouTube-Uploaders ist nicht dokumentiert. Optional FFmpeg im PATH bereitstellen.

```powershell
$env:TIKTOK_USER = "DEIN_TIKTOK_NAME"
.\tt2yt.bat
```

**Achtung:** Die Batch-Variante lädt öffentlich hoch, löscht erfolgreich hochgeladene lokale Videos und entfernt lokale MP4-Dateien, die älter als 20 Minuten sind. Sie führt einen Durchlauf aus; für wiederkehrende Ausführung kann die Windows-Aufgabenplanung verwendet werden. `tt2yt.vbs` startet die Batch-Datei ohne sichtbares Fenster; dabei muss `TIKTOK_USER` im Prozessumfeld verfügbar sein.

## Hinweise

Nur Videos übertragen, für die die nötigen Nutzungsrechte bestehen. Zugangsdaten, heruntergeladene Medien, Protokolle und lokale Datenbanken gehören nicht in Git. Experimentelle Instagram- und Testskripte sind nicht Teil dieses bereinigten Kernprojekts.

Die GitHub-Fassung verwendet portable Pfade und konfigurierbare TikTok-Namen. Eine echte Anmeldung oder ein Upload wurde für diese Fassung nicht getestet.
