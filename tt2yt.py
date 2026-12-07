#!/usr/bin/env python3
"""
TikTok ➜ YouTube Auto-Uploader
--------------------------------

Funktion:
- Prüft alle 20 Minuten den TikTok-Account aus TT_USERNAME auf neue Videos
- Lädt neue Videos (inkl. Metadaten) mit yt-dlp herunter
- Verhindert Dubletten über eine Download-Archivdatei und eine Upload-Datenbank
- Lädt neue Dateien auf YouTube hoch (über die YouTube Data API v3)
- Schreibt ausführliche Logs in eine Datei und auf die Konsole

Voraussetzungen:
1) Python 3.10+
2) `pip install -r requirements.txt` (siehe Ende dieser Datei)
3) `client_secret.json` (Google OAuth) in das gleiche Verzeichnis legen

Starten:
- Einmalig:    python tt2yt.py --once
- Endlosschleife (alle 20 Min.):  python tt2yt.py

Optional:
- Cookie-Datei für TikTok: Legen Sie `cookies.txt` ab (Netscape-Format) und das Skript nutzt diese automatisch
- Ordnerstruktur und Konfiguration können unten bei CONFIG angepasst werden

Hinweise:
- Beim ersten YouTube-Upload öffnet sich ein OAuth-Browser-Flow. Danach wird `token.json` lokal gespeichert.
- Titel/Beschreibung/Tags werden (so gut es geht) aus den TikTok-Metadaten übernommen, können aber natürlich manuell angepasst werden.
"""

import argparse
import contextlib
import dataclasses
import datetime as dt
import json
import logging
import os
import re
import sqlite3
import sys
import time
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

# --- Third-party ---
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from google.auth.transport.requests import Request
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

import yt_dlp

# =====================
# CONFIG
# =====================
TIKTOK_USER = os.getenv("TT_USERNAME", "")
CHECK_INTERVAL_SECONDS = int(os.getenv("CHECK_EVERY_SECONDS", str(20 * 60)))  # 20 Minuten
BASE_DIR = Path(os.getenv("APP_DIR", str(Path(__file__).resolve().parent))).resolve()
DOWNLOAD_DIR = BASE_DIR / "downloads"
ARCHIVE_FILE = DOWNLOAD_DIR / "download_archive.txt"  # verhindert Doppel-Downloads (yt-dlp)
COOKIES_FILE = BASE_DIR / "cookies.txt"  # optional
DB_FILE = BASE_DIR / "uploads.db"       # verhindert Doppel-Uploads
LOG_FILE = BASE_DIR / "tiktok_to_youtube.log"
CLIENT_SECRET_FILE = BASE_DIR / "client_secret.json"
TOKEN_FILE = BASE_DIR / "token.json"

# YouTube Upload Defaults
YOUTUBE_PRIVACY_STATUS = os.getenv("YT_PRIVACY", "private")  # "public" | "unlisted" | "private"
YOUTUBE_CATEGORY_ID = os.getenv("YT_CATEGORY_ID", "22")       # 22 = People & Blogs (häufig OK für Vlogs/Clips)

# Scopes für YouTube Data API
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

# Ausgabemuster für Downloads
OUTTMPL = str(DOWNLOAD_DIR / "%(uploader)s/%(upload_date>%Y-%m-%d)s/%(id)s.%(ext)s")

# =====================
# LOGGING
# =====================
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(message)s"
logging.basicConfig(
    level=logging.INFO,
    format=LOG_FORMAT,
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler(LOG_FILE, encoding="utf-8")
    ]
)
logger = logging.getLogger("tiktok2yt")

# =====================
# DB
# =====================
DDL = """
CREATE TABLE IF NOT EXISTS uploads (
  tiktok_id TEXT PRIMARY KEY,
  file_path TEXT NOT NULL,
  youtube_video_id TEXT,
  uploaded_at TEXT NOT NULL
);
"""

class UploadDB:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self._ensure()

    def _ensure(self):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(DDL)
            conn.commit()
        finally:
            conn.close()

    def has(self, tiktok_id: str) -> bool:
        conn = sqlite3.connect(self.db_path)
        try:
            cur = conn.execute("SELECT 1 FROM uploads WHERE tiktok_id=?", (tiktok_id,))
            return cur.fetchone() is not None
        finally:
            conn.close()

    def insert(self, tiktok_id: str, file_path: str, youtube_video_id: Optional[str]):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "INSERT OR IGNORE INTO uploads (tiktok_id, file_path, youtube_video_id, uploaded_at) VALUES (?,?,?,?)",
                (tiktok_id, file_path, youtube_video_id, dt.datetime.utcnow().isoformat()),
            )
            conn.commit()
        finally:
            conn.close()

    def set_youtube_id(self, tiktok_id: str, youtube_id: str):
        conn = sqlite3.connect(self.db_path)
        try:
            conn.execute(
                "UPDATE uploads SET youtube_video_id=? WHERE tiktok_id=?",
                (youtube_id, tiktok_id),
            )
            conn.commit()
        finally:
            conn.close()

# =====================
# YOUTUBE AUTH
# =====================

def get_youtube_service() -> "googleapiclient.discovery.Resource":
    if not CLIENT_SECRET_FILE.exists():
        logger.error("client_secret.json nicht gefunden: %s", CLIENT_SECRET_FILE)
        raise FileNotFoundError("client_secret.json fehlt")

    creds = None
    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
    # Wenn keine (gültigen) Credentials vorhanden sind, OAuth-Flow starten
    if not creds or not creds.valid:
        if creds and creds.expired and creds.refresh_token:
            creds.refresh(Request())
        else:
            flow = InstalledAppFlow.from_client_secrets_file(str(CLIENT_SECRET_FILE), SCOPES)
            creds = flow.run_local_server(port=0)
        with open(TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(creds.to_json())

    youtube = build("youtube", "v3", credentials=creds)
    return youtube

# =====================
# YT-DLP WRAPPER
# =====================

@dataclasses.dataclass
class DownloadedItem:
    tiktok_id: str
    filepath: Path
    title: Optional[str] = None
    description: Optional[str] = None
    tags: Optional[List[str]] = None


def _progress_hook_factory(collected: List[DownloadedItem]):
    def hook(d):
        # Wir reagieren erst bei 'finished' und sammeln Pfad + ID
        if d.get('status') == 'finished':
            info = d.get('info_dict', {})
            tid = str(info.get('id') or "")
            title = info.get('title')
            desc = info.get('description')
            # Tags aus Hashtags extrahieren (Fallback)
            tags = info.get('tags') or []
            if not tags and desc:
                tags = re.findall(r"#(\w+)", desc)
            filepath = Path(d.get('filename'))
            collected.append(DownloadedItem(tiktok_id=tid, filepath=filepath, title=title, description=desc, tags=tags))
            logger.info("Download fertig: %s (ID=%s)", filepath.name, tid)
    return hook


def download_new_tiktoks(username: str) -> List[DownloadedItem]:
    url = f"https://www.tiktok.com/@{username}"
    collected: List[DownloadedItem] = []

    ydl_opts = {
        "outtmpl": OUTTMPL,
        "download_archive": str(ARCHIVE_FILE),
        "quiet": True,
        "no_warnings": True,
        "noplaylist": True,
        "progress_hooks": [_progress_hook_factory(collected)],
        "writesubtitles": False,
        "writedescription": True,
        "writeinfojson": True,
        "merge_output_format": "mp4",
        # Stabilität: mit Cookie-Datei (falls vorhanden) verringert man Rate-Limits/Login-Hürden
        **({"cookiefile": str(COOKIES_FILE)} if COOKIES_FILE.exists() else {}),
    }

    logger.info("Prüfe TikTok-Feed: %s", url)
    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        try:
            # yt-dlp lädt nur, was noch NICHT im download_archive steht
            ydl.download([url])
        except Exception as e:
            logger.error("yt-dlp Fehler: %s", e)

    if not collected:
        logger.info("Keine neuen TikTok-Videos gefunden.")
    return collected

# =====================
# YOUTUBE UPLOAD
# =====================


def upload_to_youtube(youtube, item: DownloadedItem) -> Optional[str]:
    title = item.title or f"TikTok {item.tiktok_id}"
    description = (item.description or "").strip()

    body = {
        "snippet": {
            "title": title[:100],  # YouTube-Titellimit beachten
            "description": description[:4900],
            "categoryId": YOUTUBE_CATEGORY_ID,
            **({"tags": item.tags[:500]} if item.tags else {}),
        },
        "status": {
            "privacyStatus": YOUTUBE_PRIVACY_STATUS,
        },
    }

    media = MediaFileUpload(str(item.filepath), chunksize=-1, resumable=True, mimetype="video/*")

    logger.info("Starte YouTube-Upload: %s", item.filepath.name)
    request = youtube.videos().insert(part=",".join(body.keys()), body=body, media_body=media)

    # Resumable upload Loop
    response = None
    attempt = 0
    while response is None:
        attempt += 1
        try:
            status, response = request.next_chunk()
            if status is not None:
                logger.info("Upload-Fortschritt: %.2f%%", float(status.progress()) * 100)
        except Exception as e:
            logger.warning("Upload unterbrochen (Versuch %d): %s", attempt, e)
            time.sleep(min(2 ** attempt, 60))

    if 'id' in response:
        video_id = response['id']
        logger.info("YouTube-Upload fertig. Video-ID: %s", video_id)
        return video_id

    logger.error("Unerwartete Antwort beim Upload: %s", response)
    return None

# =====================
# MAIN LOOP
# =====================


def run_once(db: UploadDB):
    # 1) Neue TikToks herunterladen
    new_items = download_new_tiktoks(TIKTOK_USER)

    if not new_items:
        return

    # 2) YouTube Service
    youtube = get_youtube_service()

    # 3) Für jedes neue Item prüfen/hochladen
    for item in new_items:
        try:
            tid = item.tiktok_id
            if not tid:
                logger.warning("Überspringe Element ohne TikTok-ID: %s", item.filepath)
                continue

            if db.has(tid):
                logger.info("Bereits hochgeladen (DB): %s", tid)
                continue

            yt_id = upload_to_youtube(youtube, item)
            db.insert(tid, str(item.filepath), yt_id)
        except Exception as e:
            logger.exception("Fehler beim Verarbeiten %s: %s", item.filepath, e)


def main():
    parser = argparse.ArgumentParser(description="TikTok ➜ YouTube Auto-Uploader")
    parser.add_argument("--once", action="store_true", help="Nur einen Durchlauf ausführen und beenden")
    args = parser.parse_args()
    if not TIKTOK_USER:
        parser.error("Bitte TT_USERNAME setzen.")

    # Ordner anlegen
    DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)
    if not ARCHIVE_FILE.exists():
        ARCHIVE_FILE.touch()

    db = UploadDB(DB_FILE)

    if args.once:
        run_once(db)
        return

    logger.info("Starte Endlosschleife. Intervall: %d Sekunden", CHECK_INTERVAL_SECONDS)
    while True:
        start = time.time()
        try:
            run_once(db)
        except Exception as e:
            logger.exception("Laufzeitfehler im Zyklus: %s", e)
        # Nächsten Start so timen, dass das Intervall eingehalten wird
        elapsed = time.time() - start
        sleep_s = max(5, CHECK_INTERVAL_SECONDS - int(elapsed))
        logger.info("Warte %d Sekunden bis zum nächsten Check...", sleep_s)
        time.sleep(sleep_s)


if __name__ == "__main__":
    main()

# =====================
# requirements.txt (Kopieren Sie den Block in eine separate Datei namens requirements.txt)
# ---------------------
# google-api-python-client>=2.134.0
# google-auth>=2.33.0
# google-auth-oauthlib>=1.2.1
# yt-dlp>=2025.1.1
# requests>=2.32.3
# ---------------------
