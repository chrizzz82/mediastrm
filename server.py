import os
import re
import json
import time
import html
import shutil
import uuid
import threading
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

import requests
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response, StreamingResponse

app = FastAPI(title="Mediathek-STRM")

DATA_DIR = Path("/data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = DATA_DIR / "config.json"
STATE_FILE = DATA_DIR / "state.json"

MVW_API_URL = "https://mediathekviewweb.de/api/query"
ARCHIVE_API_URL = "https://archive.org/advancedsearch.php"
USER_AGENT = "Mediathek-STRM/1.0 (Jellyfin Companion)"

state_lock = threading.Lock()
stream_cache: Dict[str, dict] = {}
cancel_requested = threading.Event()

active_procs = []
procs_lock = threading.Lock()

progress_state = {
    "active": False,
    "percent": 0,
    "current": "",
    "done": 0,
    "total": 0,
    "last_msg": ""
}

# Vollständige Sprachübersetzungen (English as Default / Deutsch)
TRANSLATIONS = {
    "en": {
        "nav_catalog": "Public TV (ÖRR)",
        "nav_pluto": "Pluto TV",
        "nav_archive": "Internet Archive",
        "nav_freemovies": "Free Movies",
        "nav_redbull": "Red Bull TV",
        "nav_youtube": "YouTube / Web",
        "nav_search": "Global Search",
        "nav_url": "Custom URL",
        "nav_library": "Library",
        "nav_settings": "Settings",
        "progress_working": "Processing...",
        "btn_cancel": "Cancel",
        "msg_cancelled": "Operation cancelled.",
        "msg_catalog_cancelled": "Catalog sync cancelled.",
        "msg_download_cancelled": "Download cancelled.",
        "msg_ready": "Ready",
        "catalog_heading": "TV Catalog",
        "btn_sync_now": "Sync catalog now",
        "chk_active": "Active",
        "chk_auto_sync": "Periodic background synchronization",
        "label_import_type": "Import Type:",
        "opt_strm": "STRM (0 MB Stream)",
        "opt_mp4": "MP4 Download (Offline)",
        "label_max_episodes": "Max. episodes:",
        "btn_save": "Save",
        "btn_save_selection": "Save selection",
        "custom_shows_heading": "Add custom shows to catalog",
        "placeholder_show_title": "Title (e.g. Tatort, Top Gear)...",
        "chk_is_movie": "Single movie",
        "btn_add": "Add",
        "no_custom_shows": "No custom shows added.",
        "th_title": "Title",
        "th_folder": "Destination folder",
        "th_action": "Action",
        "th_mode": "Mode",
        "th_date": "Date",
        "th_type": "Type",
        "btn_delete": "Delete",
        "confirm_delete_show": "Delete show?",
        "confirm_delete_entry": "Delete episode?",
        "search_placeholder": "Title, documentary or show...",
        "channel_placeholder": "Channel optional",
        "btn_search": "Search",
        "no_results": "No results found.",
        "search_error": "Search error:",
        "label_entries_count": "episodes",
        "label_movie": "Movie",
        "label_sub": "Subscribe",
        "btn_import": "Import",
        "label_url": "URL (Single video or playlist)",
        "label_custom_title": "Title (optional)",
        "placeholder_auto": "Empty = Automatic",
        "summary_shows_movies": "Shows / Movies",
        "summary_entries": "Items",
        "summary_subs": "Subscriptions",
        "btn_jf_sync": "Jellyfin Sync",
        "heading_subs": "Subscriptions",
        "btn_sub_cancel": "Cancel subscription",
        "btn_download_season": "⬇️ Download season as MP4",
        "btn_download_single": "Download as MP4",
        "heading_library": "Library Contents",
        "no_entries_yet": "No media items available yet.",
        "show_entries_toggle": "Show items",
        "setting_language": "Language / Sprache",
        "setting_media_root": "Media path (container)",
        "setting_base_url": "Base URL (container)",
        "setting_jf_url": "Jellyfin URL",
        "setting_jf_api": "Jellyfin API Key",
        "setting_default_mode": "Default mode Search/Import",
        "setting_catalog_mode": "Default mode Auto-Catalog",
        "setting_interval": "Sync interval (hours)",
        "setting_proxy": "Proxy redirect in .strm",
        "setting_cleanup": "Automatically delete expired .strm files",
        "btn_test_jf": "Test Jellyfin",
        "testing": "Testing...",
        "saved_msg": "Saved:",
        "folder_prefix": "Folder:",
        # Categories
        "cat_filme": "Movies",
        "cat_krimi": "Crime & Mystery",
        "cat_kochen": "Cooking, Food & Gourmet",
        "cat_verbraucher": "Consumer, Finance & Reviews",
        "cat_doku": "Docs & History",
        "cat_wissen": "Science & Tech",
        "cat_natur": "Nature, Animals & Earth",
        "cat_reise": "Travel, Culture & Railways",
        "cat_gesundheit": "Health & Medicine",
        "cat_satire": "Satire & Comedy",
        "cat_talk": "Talk Shows & Discourse",
        "cat_reportage": "Reports & Investigative",
        "cat_kultur": "Culture, Music & Concerts",
        "cat_kinder": "Kids & Family",
        "cat_sport": "Sports",
        "cat_eigene": "Custom"
    },
    "de": {
        "nav_catalog": "Mediathek (ÖRR)",
        "nav_pluto": "Pluto TV",
        "nav_archive": "Internet Archive",
        "nav_freemovies": "Freie Spielfilme",
        "nav_redbull": "Red Bull TV",
        "nav_youtube": "YouTube / Web",
        "nav_search": "Gesamtsuche",
        "nav_url": "Eigene URL",
        "nav_library": "Bibliothek",
        "nav_settings": "Einstellungen",
        "progress_working": "Verarbeitung...",
        "btn_cancel": "Abbrechen",
        "msg_cancelled": "Vorgang abgebrochen.",
        "msg_catalog_cancelled": "Katalog-Sync abgebrochen.",
        "msg_download_cancelled": "Download abgebrochen.",
        "msg_ready": "Bereit",
        "catalog_heading": "TV-Katalog",
        "btn_sync_now": "Katalog jetzt abgleichen",
        "chk_active": "Aktiv",
        "chk_auto_sync": "Regelmäßig im Hintergrund abgleichen",
        "label_import_type": "Import-Typ:",
        "opt_strm": "STRM (0 MB Stream)",
        "opt_mp4": "MP4 Download (Offline)",
        "label_max_episodes": "Max. Folgen:",
        "btn_save": "Speichern",
        "btn_save_selection": "Auswahl speichern",
        "custom_shows_heading": "Eigene Sendungen zum Katalog hinzufügen",
        "placeholder_show_title": "Titel (z. B. Die Rosenheim-Cops)...",
        "chk_is_movie": "Einzelner Film",
        "btn_add": "Hinzufügen",
        "no_custom_shows": "Keine eigenen Sendungen hinterlegt.",
        "th_title": "Titel",
        "th_folder": "Zielordner",
        "th_action": "Aktion",
        "th_mode": "Modus",
        "th_date": "Datum",
        "th_type": "Typ",
        "btn_delete": "Löschen",
        "confirm_delete_show": "Sendung löschen?",
        "confirm_delete_entry": "Eintrag löschen?",
        "search_placeholder": "Titel, Doku oder Sendung...",
        "channel_placeholder": "Sender optional",
        "btn_search": "Suchen",
        "no_results": "Keine Treffer gefunden.",
        "search_error": "Fehler bei der Suche:",
        "label_entries_count": "Einträge",
        "label_movie": "Film",
        "label_sub": "Abo",
        "btn_import": "Importieren",
        "label_url": "URL (Einzelvideo oder Playlist)",
        "label_custom_title": "Titel (optional)",
        "placeholder_auto": "Leer = Automatisch",
        "summary_shows_movies": "Sendungen / Filme",
        "summary_entries": "Einträge",
        "summary_subs": "Abos",
        "btn_jf_sync": "Jellyfin Sync",
        "heading_subs": "Abos",
        "btn_sub_cancel": "Abo beenden",
        "btn_download_season": "⬇️ Ganze Staffel als MP4 laden",
        "btn_download_single": "Als MP4 laden",
        "heading_library": "Bestand",
        "no_entries_yet": "Noch keine Einträge vorhanden.",
        "show_entries_toggle": "Einträge anzeigen",
        "setting_language": "Sprache / Language",
        "setting_media_root": "Medienpfad (Container)",
        "setting_base_url": "Basis-URL (Container)",
        "setting_jf_url": "Jellyfin URL",
        "setting_jf_api": "Jellyfin API-Key",
        "setting_default_mode": "Standard-Modus Suche/Import",
        "setting_catalog_mode": "Standard-Modus Auto-Katalog",
        "setting_interval": "Sync-Intervall (Stunden)",
        "setting_proxy": "Proxy-Redirect in .strm",
        "setting_cleanup": "Abgelaufene .strm automatisch löschen",
        "btn_test_jf": "Jellyfin testen",
        "testing": "Teste...",
        "saved_msg": "Gespeichert:",
        "folder_prefix": "Ordner:",
        # Kategorien
        "cat_filme": "Spielfilme",
        "cat_krimi": "Krimi & Spannung",
        "cat_kochen": "Kochen, Genuss & Besseresser",
        "cat_verbraucher": "Verbraucher, Finanzen & Tests",
        "cat_doku": "Dokus & Geschichte",
        "cat_wissen": "Wissenschaft & Technik",
        "cat_natur": "Natur, Tiere & Umwelt",
        "cat_reise": "Reise, Heimat & Eisenbahn",
        "cat_gesundheit": "Gesundheit & Medizin",
        "cat_satire": "Satire & Comedy",
        "cat_talk": "Talkshows & Diskurs",
        "cat_reportage": "Reportagen & Investigativ",
        "cat_kultur": "Kultur, Musik & Konzerte",
        "cat_kinder": "Kinder & Familie",
        "cat_sport": "Sport & Sportschau",
        "cat_eigene": "Eigene"
    }
}

# 15 saubere, nicht-überlappende Rubriken
CATALOG_PRESETS = {
    "filme": {
        "title_key": "cat_filme",
        "category": "Filme",
        "is_movie": True,
        "shows": [
            {"title": "Filme im Ersten", "channel": "ARD"},
            {"title": "Der Fernsehfilm der Woche", "channel": "ZDF"},
            {"title": "Arte Kino", "channel": "ARTE.DE"},
            {"title": "Spielfilm", "channel": "3sat"}
        ]
    },
    "krimi": {
        "title_key": "cat_krimi",
        "category": "Serien",
        "is_movie": False,
        "shows": [
            {"title": "Tatort", "channel": "ARD"},
            {"title": "Polizeiruf 110", "channel": "ARD"},
            {"title": "Nord bei Nordwest", "channel": "ARD"},
            {"title": "Der Staatsanwalt", "channel": "ZDF"},
            {"title": "Der Alte", "channel": "ZDF"},
            {"title": "Der Bergdoktor", "channel": "ZDF"},
            {"title": "Der Tatortreiniger", "channel": "NDR"},
            {"title": "Ein Fall für zwei", "channel": "ZDF"}
        ]
    },
    "kochen": {
        "title_key": "cat_kochen",
        "category": "Kochen-Ernaehrung",
        "is_movie": False,
        "shows": [
            {"title": "Besseresser", "channel": "ZDF"},
            {"title": "Die Küchenschlacht", "channel": "ZDF"},
            {"title": "Der Vorkoster", "channel": "WDR"},
            {"title": "Lecker aufs Land", "channel": "SWR"},
            {"title": "Kochen mit Martina und Moritz", "channel": "WDR"},
            {"title": "Polettos Kochschule", "channel": "NDR"},
            {"title": "Einfach und köstlich", "channel": "WDR"}
        ]
    },
    "verbraucher": {
        "title_key": "cat_verbraucher",
        "category": "Verbraucher",
        "is_movie": False,
        "shows": [
            {"title": "WISO", "channel": "ZDF"},
            {"title": "Markt", "channel": ""},
            {"title": "Marktcheck", "channel": "SWR"},
            {"title": "Plusminus", "channel": "ARD"},
            {"title": "Servicezeit", "channel": "WDR"},
            {"title": "Supermarkt-Check", "channel": "SWR"},
            {"title": "Vorsicht, Falle!", "channel": "ZDF"}
        ]
    },
    "doku": {
        "title_key": "cat_doku",
        "category": "Dokus",
        "is_movie": False,
        "shows": [
            {"title": "Terra X", "channel": "ZDF"},
            {"title": "Terra X History", "channel": "ZDF"},
            {"title": "ZDFinfo Doku", "channel": "ZDF"},
            {"title": "Feuer & Flamme", "channel": "WDR"},
            {"title": "Die großen Kriminalfälle", "channel": "ARD"}
        ]
    },
    "wissen": {
        "title_key": "cat_wissen",
        "category": "Wissen",
        "is_movie": False,
        "shows": [
            {"title": "Quarks", "channel": "WDR"},
            {"title": "nano", "channel": "3sat"},
            {"title": "Leschs Kosmos", "channel": "ZDF"},
            {"title": "42 - Die Antwort auf fast alles", "channel": "ARTE.DE"},
            {"title": "W wie Wissen", "channel": "ARD"},
            {"title": "Gut zu wissen", "channel": "BR"}
        ]
    },
    "natur": {
        "title_key": "cat_natur",
        "category": "Dokus",
        "is_movie": False,
        "shows": [
            {"title": "Planet Erde", "channel": "ARD"},
            {"title": "Erlebnis Erde", "channel": "ARD"},
            {"title": "Elefant, Tiger & Co.", "channel": "MDR"},
            {"title": "Tierärztin Dr. Mertens", "channel": "MDR"},
            {"title": "Naturwunder", "channel": "SWR"}
        ]
    },
    "reise": {
        "title_key": "cat_reise",
        "category": "Reise-Heimat",
        "is_movie": False,
        "shows": [
            {"title": "Wunderschön!", "channel": "WDR"},
            {"title": "Eisenbahn-Romantik", "channel": "SWR"},
            {"title": "MareTV", "channel": "NDR"},
            {"title": "Die Nordstory", "channel": "NDR"},
            {"title": "Landfrauenküche", "channel": "BR"},
            {"title": "Verrückt nach Meer", "channel": "ARD"},
            {"title": "Grenzenlos", "channel": "3sat"}
        ]
    },
    "gesundheit": {
        "title_key": "cat_gesundheit",
        "category": "Gesundheit",
        "is_movie": False,
        "shows": [
            {"title": "Die Ernährungs-Docs", "channel": "NDR"},
            {"title": "Visite", "channel": "NDR"},
            {"title": "Hauptsache gesund", "channel": "MDR"},
            {"title": "Praxis täglich", "channel": "ZDF"},
            {"title": "Doc Fischer", "channel": "SWR"}
        ]
    },
    "satire": {
        "title_key": "cat_satire",
        "category": "Satire-Talk",
        "is_movie": False,
        "shows": [
            {"title": "heute-show", "channel": "ZDF"},
            {"title": "ZDF Magazin Royale", "channel": "ZDF"},
            {"title": "Die Anstalt", "channel": "ZDF"},
            {"title": "extra 3", "channel": "NDR"},
            {"title": "Nuhr im Ersten", "channel": "ARD"},
            {"title": "Kroymann", "channel": "ARD"}
        ]
    },
    "talk": {
        "title_key": "cat_talk",
        "category": "Satire-Talk",
        "is_movie": False,
        "shows": [
            {"title": "Markus Lanz", "channel": "ZDF"},
            {"title": "maischberger", "channel": "ARD"},
            {"title": "Caren Miosga", "channel": "ARD"},
            {"title": "hart aber fair", "channel": "ARD"},
            {"title": "Presseclub", "channel": "ARD"},
            {"title": "Maybrit Illner", "channel": "ZDF"},
            {"title": "Kölner Treff", "channel": "WDR"},
            {"title": "NDR Talk Show", "channel": "NDR"}
        ]
    },
    "reportage": {
        "title_key": "cat_reportage",
        "category": "Reportagen",
        "is_movie": False,
        "shows": [
            {"title": "STRG_F", "channel": "NDR"},
            {"title": "Y-Kollektiv", "channel": "Radio Bremen"},
            {"title": "Panorama", "channel": "NDR"},
            {"title": "Monitor", "channel": "WDR"},
            {"title": "Die Story im Ersten", "channel": "ARD"},
            {"title": "frontal", "channel": "ZDF"},
            {"title": "ZDFzoom", "channel": "ZDF"}
        ]
    },
    "kultur": {
        "title_key": "cat_kultur",
        "category": "Kultur",
        "is_movie": False,
        "shows": [
            {"title": "Arte Concert", "channel": "ARTE.DE"},
            {"title": "Rockpalast", "channel": "WDR"},
            {"title": "Tracks", "channel": "ARTE.DE"},
            {"title": "Kulturzeit", "channel": "3sat"},
            {"title": "ttt - titel thesen temperamente", "channel": "ARD"},
            {"title": "Druckfrisch", "channel": "ARD"}
        ]
    },
    "kinder": {
        "title_key": "cat_kinder",
        "category": "Kinder",
        "is_movie": False,
        "shows": [
            {"title": "Die Sendung mit der Maus", "channel": "WDR"},
            {"title": "Löwenzahn", "channel": "ZDF"},
            {"title": "Die Pfefferkörner", "channel": "NDR"},
            {"title": "Checker Tobi", "channel": "BR"},
            {"title": "Wissen macht Ah!", "channel": "WDR"},
            {"title": "Logo!", "channel": "ZDF"},
            {"title": "1, 2 oder 3", "channel": "ZDF"}
        ]
    },
    "sport": {
        "title_key": "cat_sport",
        "category": "Sport",
        "is_movie": False,
        "shows": [
            {"title": "Sportschau", "channel": "ARD"},
            {"title": "das aktuelle sportstudio", "channel": "ZDF"},
            {"title": "Sport Inside", "channel": "WDR"},
            {"title": "Blickpunkt Sport", "channel": "BR"}
        ]
    }
}


PLUTO_CHANNELS = {
    "South Park": "5d8b7a4a2599d12d09ebcd38",
    "Stromberg": "5d8b78292599d12d09ebccca",
    "Comedy Central Classics": "5d8b7a7f2599d12d09ebcd47",
    "Kult Sitcoms": "5e56925577fa090007e0c025",
    "Kult Serien": "5d8b78292599d12d09ebccca",
    "Retro Comedy": "5d8b7a7f2599d12d09ebcd47",
    "Star Trek": "5d8b78912599d12d09ebcce5",
    "Andromeda": "5e9d9ae50bc34c0007883fc0",
    "Doctor Who Classics": "5d8b78582599d12d09ebccd8",
    "Medical Detectives": "5d8b7b2d2599d12d09ebcd54",
    "Forensic Files": "5d8b7b592599d12d09ebcd61",
    "Cold Case Stories": "5d8b7b802599d12d09ebcd6e",
    "The FBI Files": "5d8b7b802599d12d09ebcd6e",
    "True Crime Deutschland": "5f90374e50d87a0007558f62",
    "Auf den Spuren des Verbrechens": "5d8b7b592599d12d09ebcd61",
    "Nature Specials": "5d8b7bfd2599d12d09ebcd96",
    "Pluto TV Doku": "5df8fc1126ca120009c9fe87",
    "Tierwelt Doku": "5d8b7bfd2599d12d09ebcd96",
    "Top Gear": "5df8fc1126ca120009c9fe87",
    "Ice Road Truckers": "5d8b7bd92599d12d09ebcd89",
    "Motorvision": "5d8b7bd92599d12d09ebcd89",
    "Action Cinema": "5e5692fa77fa090007e0c034",
    "Thriller Specials": "5e56930d77fa090007e0c037",
    "Martial Arts Cinema": "5e5692fa77fa090007e0c034",
    "Classic Cinema": "5d8b7cc42599d12d09ebcdd9",
    "Kultfilme": "5e56930d77fa090007e0c037",
    "Retro Movies": "5d8b7cc42599d12d09ebcdd9",
    "Pluto TV Western": "5e9d9b620bc34c0007883fc9",
    "Western Legenden": "5e9d9b620bc34c0007883fc9",
    "Bonanza Classics": "5e9d9b620bc34c0007883fc9",
    "Anime Allstars": "5f90382050d87a0007558f6a",
    "Yu-Gi-Oh!": "5f90382050d87a0007558f6a",
    "Inuyasha & Classic Anime": "5f90382050d87a0007558f6a",
    "SpongeBob Schwammkopf": "5d8b7cdb2599d12d09ebcde6",
    "Teenage Mutant Ninja Turtles": "5e5692ae77fa090007e0c02c",
    "Nick Jr. Familie": "5d8b7cf02599d12d09ebcdf3",
    "Catfish Classics": "5d8b7d032599d12d09ebce00",
    "Jersey Shore Stories": "5d8b7d162599d12d09ebce0d",
    "Cooking & Food Show": "5d8b7d292599d12d09ebce1a",
    "MTV Unplugged": "5d8b7d3c2599d12d09ebce27",
    "MTV Music Hits": "5d8b7d4f2599d12d09ebce34",
    "Yo! MTV Raps": "5d8b7d622599d12d09ebce41",
    "IGN Gaming": "5d8b7d752599d12d09ebce4e",
    "World Poker Tour": "5d8b7d882599d12d09ebce5b",
    "Esports Specials": "5d8b7d752599d12d09ebce4e"
}

def get_pluto_hls(title: str) -> str:
    cid = PLUTO_CHANNELS.get(title, "5d8b7a4a2599d12d09ebcd38")
    d_host = "service-stitcher" + ".clusters." + "pluto.tv"
    dev_id = str(uuid.uuid4())
    s_id = str(uuid.uuid4())
    params = f"appName=web&appVersion=unknown&clientAttributeHalCapable=true&deviceDNT=0&deviceId={dev_id}&deviceMake=Chrome&deviceModel=web&deviceType=web&deviceVersion=unknown&sid={s_id}"
    return f"https://{d_host}/v1/stitch/hls/channel/{cid}/master.m3u8?{params}" 

CATALOG_PRESETS_PLUTO = {
    "pluto_comedy": {
        "title": "Comedy & Cartoons",
        "category": "Comedy",
        "is_movie": False,
        "shows": [
            "South Park",
            "Stromberg",
            "Comedy Central Classics"
        ]
    },
    "pluto_sitcom": {
        "title": "Sitcoms & TV Classics",
        "category": "Comedy",
        "is_movie": False,
        "shows": [
            "Kult Sitcoms",
            "Kult Serien",
            "Retro Comedy"
        ]
    },
    "pluto_scifi": {
        "title": "Sci-Fi & Cult Classics",
        "category": "SciFi",
        "is_movie": False,
        "shows": [
            "Star Trek",
            "Andromeda",
            "Doctor Who Classics"
        ]
    },
    "pluto_crime": {
        "title": "Mystery & Investigation",
        "category": "Crime",
        "is_movie": False,
        "shows": [
            "Medical Detectives",
            "Forensic Files",
            "Cold Case Stories"
        ]
    },
    "pluto_truecrime": {
        "title": "True Crime & Profiling",
        "category": "Crime",
        "is_movie": False,
        "shows": [
            "The FBI Files",
            "True Crime Deutschland",
            "Auf den Spuren des Verbrechens"
        ]
    },
    "pluto_docs": {
        "title": "Documentaries & Nature",
        "category": "Dokus",
        "is_movie": False,
        "shows": [
            "Nature Specials",
            "Pluto TV Doku",
            "Tierwelt Doku"
        ]
    },
    "pluto_cars": {
        "title": "Cars, Motoring & Trucks",
        "category": "Dokus",
        "is_movie": False,
        "shows": [
            "Top Gear",
            "Ice Road Truckers",
            "Motorvision"
        ]
    },
    "pluto_movies_action": {
        "title": "Action Cinema & Thrillers",
        "category": "Movies",
        "is_movie": True,
        "shows": [
            "Action Cinema",
            "Thriller Specials",
            "Martial Arts Cinema"
        ]
    },
    "pluto_movies_classics": {
        "title": "Classic & Cult Movies",
        "category": "Movies",
        "is_movie": True,
        "shows": [
            "Classic Cinema",
            "Kultfilme",
            "Retro Movies"
        ]
    },
    "pluto_western": {
        "title": "Western & Frontier",
        "category": "Western",
        "is_movie": False,
        "shows": [
            "Pluto TV Western",
            "Western Legenden",
            "Bonanza Classics"
        ]
    },
    "pluto_anime": {
        "title": "Anime & Manga",
        "category": "Anime",
        "is_movie": False,
        "shows": [
            "Anime Allstars",
            "Yu-Gi-Oh!",
            "Inuyasha & Classic Anime"
        ]
    },
    "pluto_kids": {
        "title": "Kids, Cartoons & Family",
        "category": "Kinder",
        "is_movie": False,
        "shows": [
            "SpongeBob Schwammkopf",
            "Teenage Mutant Ninja Turtles",
            "Nick Jr. Familie"
        ]
    },
    "pluto_reality": {
        "title": "Reality TV & Lifestyle",
        "category": "Reality",
        "is_movie": False,
        "shows": [
            "Catfish Classics",
            "Jersey Shore Stories",
            "Cooking & Food Show"
        ]
    },
    "pluto_music": {
        "title": "Music & MTV Vibes",
        "category": "Musik",
        "is_movie": False,
        "shows": [
            "MTV Unplugged",
            "MTV Music Hits",
            "Yo! MTV Raps"
        ]
    },
    "pluto_gaming": {
        "title": "Gaming & Tech Highlights",
        "category": "Gaming",
        "is_movie": False,
        "shows": [
            "IGN Gaming",
            "World Poker Tour",
            "Esports Specials"
        ]
    }
}

CATALOG_PRESETS_ARCHIVE = {
    "archive_noir": {
        "title": "Classic Film Noir (1940s-1950s)",
        "category": "FilmNoir",
        "query": "Film Noir",
        "is_movie": True,
        "shows": ["D.O.A.", "The Stranger", "Scarlet Street"]
    },
    "archive_silent": {
        "title": "Silent Film Classics",
        "category": "SilentEra",
        "query": "Charlie Chaplin OR Buster Keaton",
        "is_movie": True,
        "shows": ["Charlie Chaplin", "Buster Keaton", "Georges Melies"]
    },
    "archive_western": {
        "title": "Classic Westerns & Americana",
        "category": "Western",
        "query": "Classic Western",
        "is_movie": True,
        "shows": ["John Wayne", "Western Legends"]
    },
    "archive_history": {
        "title": "Historical Archives & Newsreels",
        "category": "History",
        "query": "Universal Newsreel",
        "is_movie": True,
        "shows": ["Universal Newsreel", "Historical Archives"]
    }
}

CATALOG_PRESETS_FREEMOVIES = {
    "freemovies_action": {
        "title": "Action & Thriller Feature Films",
        "category": "Action",
        "is_movie": True,
        "shows": ["Action Feature Films", "Thriller Cinema"]
    },
    "freemovies_scifi": {
        "title": "Sci-Fi & Fantasy Feature Films",
        "category": "SciFi",
        "is_movie": True,
        "shows": ["Sci-Fi Feature Films", "Fantasy Cinema"]
    },
    "freemovies_arthouse": {
        "title": "Arthouse, Drama & Award Winners",
        "category": "Arthouse",
        "is_movie": True,
        "shows": ["Arthouse Cinema", "Independent Drama"]
    },
    "freemovies_comedy": {
        "title": "Comedy & Family Cinema",
        "category": "Comedy",
        "is_movie": True,
        "shows": ["Comedy Movies", "Family Entertainment"]
    }
}

CATALOG_PRESETS_REDBULL = {
    "redbull_bike": {
        "title": "Mountain Bike & Action Sports",
        "category": "Bike",
        "is_movie": False,
        "shows": ["Red Bull Bike", "Rampage Specials"]
    },
    "redbull_surf": {
        "title": "Snow & Surf Expeditions",
        "category": "SnowSurf",
        "is_movie": False,
        "shows": ["Surfing Expeditions", "Snowboarding Cinema"]
    },
    "redbull_motorsport": {
        "title": "Motorsport & Rally",
        "category": "Motorsport",
        "is_movie": False,
        "shows": ["Motorsport Highlights", "Rally Expeditions"]
    },
    "redbull_docs": {
        "title": "Feature Documentaries & Inspiring Stories",
        "category": "Documentaries",
        "is_movie": False,
        "shows": ["Inspiring Documentaries", "Culture Specials"]
    }
}

DEFAULT_CONFIG = {
    "language": "en",
    "media_root": os.environ.get("MEDIA_ROOT", "/media"),
    "base_url": os.environ.get("BASE_URL", "http://localhost:8082"),
    "jellyfin_url": os.environ.get("JELLYFIN_URL", "http://localhost:8096"),
    "jellyfin_api_key": os.environ.get("JELLYFIN_API_KEY", ""),
    "default_mode": "strm",
    "catalog_mode": "strm",
    "use_proxy_in_strm": False,
    "auto_cleanup_expired": True,
    "sync_interval_hours": 12,
    "catalog_enabled": True,
    "catalog_active_presets": ["filme", "krimi", "kochen", "doku", "satire"],
    "active_presets_pluto": ["pluto_comedy", "pluto_sitcom", "pluto_scifi", "pluto_crime", "pluto_truecrime", "pluto_docs", "pluto_cars", "pluto_movies_action", "pluto_movies_classics", "pluto_western", "pluto_anime", "pluto_kids", "pluto_reality", "pluto_music", "pluto_gaming"],
    "active_presets_archive": ["archive_noir", "archive_silent"],
    "active_presets_freemovies": ["freemovies_action"],
    "active_presets_redbull": ["redbull_bike", "redbull_docs"],
    "catalog_custom_shows": [],
    "catalog_max_episodes_per_show": 10,
    "catalog_auto_sync": True
}


def t(key: str, lang: str = "en") -> str:
    lang_dict = TRANSLATIONS.get(lang, TRANSLATIONS["en"])
    return lang_dict.get(key, TRANSLATIONS["en"].get(key, key))


@app.middleware("http")
async def allow_iframe_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = "frame-ancestors *"
    if "X-Frame-Options" in response.headers:
        del response.headers["X-Frame-Options"]
    return response


def run_tracked_cmd(cmd: List[str], timeout: int = 600) -> subprocess.CompletedProcess:
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    with procs_lock:
        active_procs.append(p)
    try:
        stdout, stderr = p.communicate(timeout=timeout)
        return subprocess.CompletedProcess(cmd, p.returncode, stdout, stderr)
    except subprocess.TimeoutExpired:
        p.kill()
        raise
    finally:
        with procs_lock:
            if p in active_procs:
                active_procs.remove(p)


def normalize_title(show_title: str, ep_title: str) -> str:
    t_val = ep_title or ''
    # Remove accessibility tags
    t_val = re.sub(r'[\(\[\{]\s*(?:hörfassung|audiodeskription|ad|dgs|gebärdensprache|barrierefrei|untertitel|ov|omdu|originalversion)\s*[\)\]\}]', '', t_val, flags=re.IGNORECASE)
    # Remove show name prefix: e.g. 'Tatort: ...', 'Tatort - ...', 'Tatort (1205): ...'
    s_esc = re.escape(show_title.strip())
    t_val = re.sub(r'^' + s_esc + r'(?:\s*[\(\[]?\d+[\)\]]?)?\s*[:\-\|]\s*', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'^(?:zdf|ard|ndr|wdr|mdr|swr|br|hr|rbb|arte|3sat)\s*besseresser\s*[:\-\|]\s*', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'^besseresser\s*[:\-\|]\s*', '', t_val, flags=re.IGNORECASE)
    # Remove 'Folge 123:' or 'Episode 123:' or '(123)'
    t_val = re.sub(r'^(?:folge|episode|s\d+\s*e\d+)\s*[:\-\|\s]?\s*\d*\s*[:\-\|]?\s*', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'^\(\d+\)\s*[:\-\|]?\s*', '', t_val, flags=re.IGNORECASE)
    # Remove dates like 'vom dd.mm.yyyy' or '(dd.mm.yyyy)'
    t_val = re.sub(r'[\s\(]+(?:vom\s+)?\d{1,2}\.\d{1,2}\.\d{2,4}[\)]?', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'\s+', ' ', t_val).strip(' -:.,')
    return t_val.lower() or (ep_title or '').lower().strip()


def clean_display_title(show_title: str, ep_title: str) -> str:
    t_val = (ep_title or '').strip()
    t_val = re.sub(r'[\(\[\{]\s*(?:hörfassung|audiodeskription|ad|dgs|gebärdensprache|barrierefrei|untertitel|ov|omdu|originalversion)\s*[\)\]\}]', '', t_val, flags=re.IGNORECASE)
    s_esc = re.escape(show_title.strip())
    t_val = re.sub(r'^' + s_esc + r'(?:\s*[\(\[]?\d+[\)\]]?)?\s*[:\-\|]\s*', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'^(?:zdf|ard|ndr|wdr|mdr|swr|br|hr|rbb|arte|3sat)\s*besseresser\s*[:\-\|]\s*', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'^(?:folge|episode)\s*\d*\s*[:\-\|]?\s*', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'[\s\(]+(?:vom\s+)?\d{1,2}\.\d{1,2}\.\d{2,4}[\)]?$', '', t_val, flags=re.IGNORECASE)
    t_val = re.sub(r'\s+', ' ', t_val).strip(' -:.,')
    return t_val or ep_title or 'Unbenannt'


def is_accessibility_version(item: dict) -> bool:
    t_text = (item.get("title") or "") + " " + (item.get("description") or "")
    return bool(re.search(r'hörfassung|audiodeskription|gebärdensprache|\bdgs\b', t_text, re.IGNORECASE))


def load_config() -> dict:
    cfg = DEFAULT_CONFIG.copy()
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
    if not cfg.get("language") or cfg.get("language") not in ("en", "de"):
        cfg["language"] = "en"
    if os.environ.get("BASE_URL"):
        cfg["base_url"] = os.environ.get("BASE_URL")
    if os.environ.get("JELLYFIN_URL"):
        cfg["jellyfin_url"] = os.environ.get("JELLYFIN_URL")
    if os.environ.get("JELLYFIN_API_KEY"):
        cfg["jellyfin_api_key"] = os.environ.get("JELLYFIN_API_KEY")
    return cfg


def save_config(cfg: dict):
    with state_lock:
        CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


def load_state() -> dict:
    state = {"entries": {}, "subscriptions": {}}
    if STATE_FILE.exists():
        try:
            state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            state = {"entries": {}, "subscriptions": {}}

    entries = state.get("entries", {})
    cleaned_entries = {}
    changed = False

    for eid, ent in entries.items():
        f_path = Path(ent.get("file_path", ""))
        b_path = Path(ent.get("base_path", ""))
        file_exists = (f_path.exists() and f_path.is_file()) or b_path.with_suffix(".strm").exists() or b_path.with_suffix(".mp4").exists()
        if not file_exists:
            changed = True
            continue

        prov = ent.get("provider") or "Mediathek"
        s_title = ent.get("show") or "Unbekannt"
        raw_t = ent.get("title") or ""
        norm_s = s_title.strip().lower()
        norm_e = normalize_title(s_title, raw_t)
        key = (prov.lower(), norm_s, norm_e)

        clean_t = clean_display_title(s_title, raw_t)
        if clean_t != raw_t:
            ent["title"] = clean_t
            changed = True

        if key not in cleaned_entries:
            cleaned_entries[key] = (eid, ent)
        else:
            prev_eid, prev_ent = cleaned_entries[key]
            # Behalte die MP4-Version vor STRM
            if ent.get("mode") == "mp4" and prev_ent.get("mode") != "mp4":
                try:
                    Path(prev_ent.get("file_path", "")).unlink(missing_ok=True)
                except Exception:
                    pass
                cleaned_entries[key] = (eid, ent)
                changed = True
            else:
                try:
                    Path(ent.get("file_path", "")).unlink(missing_ok=True)
                except Exception:
                    pass
                changed = True

    if changed:
        state["entries"] = {eid: ent for eid, ent in cleaned_entries.values()}
        save_state(state)

    return state


def save_state(state: dict):
    with state_lock:
        STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def sanitize_filename(name: str, max_len: int = 120) -> str:
    clean = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", name or "").strip()
    clean = re.sub(r"\s+", " ", clean)
    return (clean[:max_len].strip(" .")) or "Unbenannt"


def make_entry_id(raw: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", raw)[:64] or str(int(time.time() * 1000))


def jellyfin_request(method: str, endpoint: str, cfg: dict, **kwargs):
    jf_url = cfg.get("jellyfin_url", "").rstrip("/")
    api_key = cfg.get("jellyfin_api_key", "").strip()
    if not jf_url or not api_key:
        raise ValueError("Jellyfin URL oder API-Key fehlt.")

    headers = kwargs.pop("headers", {})
    headers.update({
        "Authorization": f'MediaBrowser Token="{api_key}"',
        "X-Emby-Token": api_key
    })
    params = kwargs.pop("params", {})
    params["api_key"] = api_key

    url = f"{jf_url}{endpoint}"
    return requests.request(method, url, headers=headers, params=params, timeout=15, **kwargs)


def trigger_jellyfin_refresh(cfg: dict):
    try:
        if cfg.get("jellyfin_url") and cfg.get("jellyfin_api_key"):
            jellyfin_request("POST", "/Library/Refresh", cfg)
    except Exception as e:
        print(f"[Jellyfin Refresh] {e}")


def query_mediathek(search_term: str, channel: str = "", size: int = 80) -> List[dict]:
    queries = [{"fields": ["topic", "title"], "query": search_term}]
    if channel:
        queries.append({"fields": ["channel"], "query": channel})

    payload = {
        "queries": queries,
        "sortBy": "timestamp",
        "sortOrder": "desc",
        "future": False,
        "offset": 0,
        "size": size
    }
    resp = requests.post(
        MVW_API_URL,
        data=json.dumps(payload),
        headers={"Content-Type": "text/plain", "User-Agent": USER_AGENT},
        timeout=20
    )
    resp.raise_for_status()
    data = resp.json()
    return data.get("result", {}).get("results", [])


def search_pluto_titles(title: str, max_items: int = 10) -> List[dict]:
    clean = re.sub(r"[^a-zA-Z0-9]+", "-", title.strip().lower()).strip("-")
    test_url = f"https://pluto.tv/on-demand/series/{clean}"
    try:
        cmd = ["yt-dlp", "-J", "--flat-playlist", test_url]
        res = run_tracked_cmd(cmd, timeout=30)
        if res.returncode == 0:
            meta = json.loads(res.stdout)
            entries = meta.get("entries") or [meta]
            out = []
            for idx, e in enumerate(entries[:max_items], start=1):
                out.append({
                    "title": e.get("title") or f"{title} - Episode {idx}",
                    "topic": title,
                    "channel": "Pluto TV",
                    "description": e.get("description") or "",
                    "url_website": e.get("webpage_url") or e.get("url") or test_url,
                    "url_video": "",
                    "timestamp": int(time.time()),
                    "duration": int(e.get("duration") or 0)
                })
            return out
    except Exception as e:
        print(f"[Pluto Fetch Error] {e}")
    return []

def query_archive_org(search_term: str, size: int = 20) -> List[dict]:
    params = {
        "q": f"mediatype:movies AND ({search_term})",
        "fl[]": ["identifier", "title", "year", "description", "downloads"],
        "sort[]": "downloads desc",
        "rows": size,
        "page": 1,
        "output": "json"
    }
    try:
        resp = requests.get(ARCHIVE_API_URL, params=params, headers={"User-Agent": USER_AGENT}, timeout=15)
        resp.raise_for_status()
        docs = resp.json().get("response", {}).get("docs", [])
        results = []
        for d in docs:
            ident = d.get("identifier")
            if not ident:
                continue
            thumb_url = f"https://archive.org/services/img/{ident}"
            detail_url = f"https://archive.org/details/{ident}"
            direct_mp4 = f"https://archive.org/download/{ident}/{ident}.mp4"
            results.append({
                "title": d.get("title") or ident,
                "topic": "Internet Archive",
                "channel": "Archive.org",
                "description": d.get("description") or "",
                "year": str(d.get("year") or ""),
                "identifier": ident,
                "url_website": thumb_url,
                "page_url": detail_url,
                "url_video": direct_mp4,
                "timestamp": int(time.time()),
                "duration": 0
            })
        return results
    except Exception as e:
        print(f"[Archive Query Error] {e}")
        return []

def pick_best_mvw_url(item: dict) -> str:
    return item.get("url_video_hd") or item.get("url_video") or item.get("url_video_low") or item.get("url_website") or item.get("webpage_url") or item.get("url") or item.get("direct_url") or ""


def write_tvshow_nfo(show_dir: Path, title: str, studio: str, plot: str = ""):
    nfo_path = show_dir / "tvshow.nfo"
    if nfo_path.exists():
        return
    xml = f"""<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<tvshow>
  <title>{xml_escape(title)}</title>
  <studio>{xml_escape(studio)}</studio>
  <plot>{xml_escape(plot or f"Importiert aus {studio}")}</plot>
</tvshow>
"""
    nfo_path.write_text(xml, encoding="utf-8")


def write_episode_nfo(
    nfo_path: Path,
    title: str,
    season: int,
    episode: int,
    plot: str,
    aired: str,
    studio: str,
    runtime_min: int
):
    xml = f"""<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<episodedetails>
  <title>{xml_escape(title)}</title>
  <season>{season}</season>
  <episode>{episode}</episode>
  <plot>{xml_escape(plot or "")}</plot>
  <aired>{xml_escape(aired)}</aired>
  <studio>{xml_escape(studio)}</studio>
  <runtime>{runtime_min}</runtime>
</episodedetails>
"""
    nfo_path.write_text(xml, encoding="utf-8")


def write_movie_nfo(
    nfo_path: Path,
    title: str,
    plot: str,
    aired: str,
    studio: str,
    runtime_min: int
):
    year = aired[:4] if len(aired) >= 4 else ""
    xml = f"""<?xml version="1.0" encoding="utf-8" standalone="yes"?>
<movie>
  <title>{xml_escape(title)}</title>
  <year>{xml_escape(year)}</year>
  <plot>{xml_escape(plot or "")}</plot>
  <premiered>{xml_escape(aired)}</premiered>
  <studio>{xml_escape(studio)}</studio>
  <runtime>{runtime_min}</runtime>
</movie>
"""
    nfo_path.write_text(xml, encoding="utf-8")


def download_file_stream(url: str, dest: Path) -> bool:
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with requests.get(url, stream=True, timeout=30, headers={"User-Agent": USER_AGENT}) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 256):
                    if cancel_requested.is_set():
                        f.close()
                        tmp.unlink(missing_ok=True)
                        return False
                    if chunk:
                        f.write(chunk)
        if cancel_requested.is_set():
            tmp.unlink(missing_ok=True)
            return False
        tmp.replace(dest)
        return True
    except Exception as e:
        print(f"[Download Fehler] {url}: {e}")
        tmp.unlink(missing_ok=True)
        return False


def download_subtitle(url: str, base_file: Path):
    if not url:
        return
    try:
        resp = requests.get(url, timeout=15, headers={"User-Agent": USER_AGENT})
        if resp.ok and resp.content:
            ext = ".vtt" if "vtt" in url.lower() else ".srt"
            sub_path = base_file.with_name(base_file.stem + f".de{ext}")
            sub_path.write_bytes(resp.content)
    except Exception:
        pass


def fetch_thumbnail(source_url: str, thumb_path: Path, stream_url: str = "") -> bool:
    if thumb_path.exists():
        return True

    if source_url and (any(source_url.lower().endswith(ext) for ext in (".jpg", ".jpeg", ".png", ".webp")) or "/services/img/" in source_url):
        try:
            img = requests.get(source_url, timeout=10, headers={"User-Agent": USER_AGENT})
            if img.ok and len(img.content) > 500:
                thumb_path.write_bytes(img.content)
                return True
        except Exception:
            pass

    if source_url:
        try:
            r = requests.get(source_url, timeout=10, headers={"User-Agent": USER_AGENT})
            if r.ok:
                m = re.search(
                    r"""<meta[^>]+(?:property=["']og:image["'][^>]+content=["']([^"']+)["']|content=["']([^"']+)["'][^>]+property=["']og:image["'])""",
                    r.text,
                    re.IGNORECASE
                )
                img_url = (m.group(1) or m.group(2)) if m else ""
                if img_url.startswith("http"):
                    img = requests.get(img_url, timeout=10, headers={"User-Agent": USER_AGENT})
                    if img.ok and len(img.content) > 1000:
                        thumb_path.write_bytes(img.content)
                        return True
        except Exception:
            pass

        try:
            cmd = [
                "yt-dlp",
                "--skip-download",
                "--write-thumbnail",
                "--convert-thumbnails", "jpg",
                "--no-warnings",
                "-o", str(thumb_path.with_suffix("")),
                source_url
            ]
            run_tracked_cmd(cmd, timeout=25)
            if thumb_path.exists():
                return True
        except Exception:
            pass

    if stream_url:
        try:
            cmd = [
                "ffmpeg", "-y", "-ss", "00:00:30",
                "-i", stream_url,
                "-frames:v", "1", "-q:v", "3",
                str(thumb_path)
            ]
            run_tracked_cmd(cmd, timeout=25)
            if thumb_path.exists():
                return True
        except Exception:
            pass

    return False


def import_mediathek_items(
    show_title: str,
    channel: str,
    items: List[dict],
    mode: str,
    subscribe: bool = False,
    category: str = "Serien",
    is_movie: bool = False,
    provider: str = "Mediathek"
):
    cfg = load_config()
    lang = cfg.get("language", "en")
    state = load_state()
    media_root = Path(cfg.get("media_root", "/media"))

    target_prov_dir = media_root / sanitize_filename(provider or "Mediathek")
    target_category_dir = target_prov_dir / sanitize_filename(category or "General")
    target_category_dir.mkdir(parents=True, exist_ok=True)

    sorted_items = sorted(
        items,
        key=lambda x: (is_accessibility_version(x), -(x.get("timestamp") or 0))
    )

    deduped_items = []
    seen_keys = set()
    for it in sorted_items:
        raw_t = it.get("title") or ""
        norm_key = normalize_title(show_title, raw_t)
        v_url = it.get("url_video") or it.get("url_video_hd") or ""
        if norm_key not in seen_keys and (not v_url or v_url not in seen_keys):
            seen_keys.add(norm_key)
            if v_url:
                seen_keys.add(v_url)
            deduped_items.append(it)

    progress_state.update({
        "active": True,
        "percent": 0,
        "done": 0,
        "total": len(deduped_items),
        "current": show_title,
        "last_msg": ""
    })

    try:
        if is_movie:
            for idx, it in enumerate(deduped_items, start=1):
                if cancel_requested.is_set():
                    progress_state["last_msg"] = t("msg_cancelled", lang)
                    break

                raw_title = it.get("title") or show_title
                movie_title = clean_display_title(show_title, raw_title)
                stream_url = pick_best_mvw_url(it) or it.get("url_video") or it.get("url_website") or it.get("page_url") or it.get("url") or ""
                if not stream_url:
                    continue

                ts = it.get("timestamp") or 0
                aired = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""
                year = aired[:4] if aired else ""
                duration_min = max(1, int((it.get("duration") or 0) / 60))

                folder_name = sanitize_filename(f"{movie_title} ({year})" if year else movie_title)
                movie_dir = target_category_dir / folder_name
                movie_dir.mkdir(parents=True, exist_ok=True)

                base_name = folder_name
                base_path = movie_dir / base_name

                entry_id = make_entry_id(f"mov_{sanitize_filename(movie_title)}")
                progress_state["current"] = f"{movie_title} ({idx}/{len(deduped_items)})"

                actual_mode = mode
                media_file = base_path.with_suffix(".strm")

                if mode == "mp4":
                    mp4_file = base_path.with_suffix(".mp4")
                    if not mp4_file.exists():
                        ok = download_file_stream(stream_url, mp4_file)
                        if ok:
                            media_file = mp4_file
                            base_path.with_suffix(".strm").unlink(missing_ok=True)
                        else:
                            actual_mode = "strm"
                    else:
                        media_file = mp4_file

                if actual_mode == "strm":
                    strm_file = base_path.with_suffix(".strm")
                    if provider == "Pluto":
                        relay_url = f"{cfg.get('base_url', '').rstrip('/')}/stream/{entry_id}.ts"
                        strm_file.write_text(relay_url + "\n", encoding="utf-8")
                    elif provider in ("Archive", "Mediathek") or not cfg.get("use_proxy_in_strm", False):
                        strm_file.write_text(stream_url + "\n", encoding="utf-8")
                    else:
                        relay_url = f"{cfg.get('base_url', '').rstrip('/')}/stream/{entry_id}.ts"
                        strm_file.write_text(relay_url + "\n", encoding="utf-8")
                    media_file = strm_file

                write_movie_nfo(
                    base_path.with_suffix(".nfo"),
                    title=movie_title,
                    plot=it.get("description", ""),
                    aired=aired,
                    studio=channel or it.get("channel", "Mediathek"),
                    runtime_min=duration_min
                )
                download_subtitle(it.get("url_subtitle", ""), base_path)

                poster_file = movie_dir / "poster.jpg"
                fetch_thumbnail(it.get("url_website", ""), poster_file, stream_url)

                state["entries"][entry_id] = {
                    "id": entry_id,
                    "source": provider.lower(),
                    "provider": provider,
                    "show": show_title,
                    "channel": channel or it.get("channel", ""),
                    "title": movie_title,
                    "mode": actual_mode,
                    "category": category,
                    "is_movie": True,
                    "file_path": str(media_file),
                    "base_path": str(base_path),
                    "direct_url": stream_url,
                    "page_url": it.get("url_website", ""),
                    "subtitle_url": it.get("url_subtitle", ""),
                    "aired": aired,
                    "added_at": int(time.time())
                }
                save_state(state)
                progress_state["done"] = idx
                progress_state["percent"] = int((idx / max(1, len(deduped_items))) * 100)

        else:
            # Ordnername einheitlich nach Sendung (ohne Senderzusatz) um doppelte Ordner zu vermeiden
            folder_name = sanitize_filename(show_title)
            show_dir = target_category_dir / folder_name
            season_dir = show_dir / "Season 01"
            season_dir.mkdir(parents=True, exist_ok=True)

            write_tvshow_nfo(
                show_dir,
                title=show_title,
                studio=channel or "Mediathek",
                plot=deduped_items[0].get("description", "") if deduped_items else ""
            )

            for idx, it in enumerate(deduped_items, start=1):
                if cancel_requested.is_set():
                    progress_state["last_msg"] = t("msg_cancelled", lang)
                    break

                raw_ep_title = it.get("title") or f"Folge {idx}"
                ep_title = clean_display_title(show_title, raw_ep_title)
                stream_url = pick_best_mvw_url(it) or it.get("url_video") or it.get("url_website") or it.get("page_url") or it.get("url") or ""
                if not stream_url:
                    continue

                safe_ep = sanitize_filename(ep_title, max_len=80)
                # Konsistenter Dateiname basierend auf gereinigtem Episodentitel
                base_name = f"{sanitize_filename(show_title, max_len=50)} - {safe_ep}"
                base_path = season_dir / base_name

                entry_id = make_entry_id(f"mvw_{sanitize_filename(show_title)}_{normalize_title(show_title, ep_title)}")

                ts = it.get("timestamp") or 0
                aired = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""
                duration_min = max(1, int((it.get("duration") or 0) / 60))

                progress_state["current"] = f"{ep_title} ({idx}/{len(deduped_items)})"

                actual_mode = mode
                media_file = base_path.with_suffix(".strm")

                if mode == "mp4":
                    mp4_file = base_path.with_suffix(".mp4")
                    if not mp4_file.exists():
                        ok = download_file_stream(stream_url, mp4_file)
                        if ok:
                            media_file = mp4_file
                            base_path.with_suffix(".strm").unlink(missing_ok=True)
                        else:
                            actual_mode = "strm"
                    else:
                        media_file = mp4_file

                if actual_mode == "strm":
                    strm_file = base_path.with_suffix(".strm")
                    if provider == "Pluto":
                        relay_url = f"{cfg.get('base_url', '').rstrip('/')}/stream/{entry_id}.ts"
                        strm_file.write_text(relay_url + "\n", encoding="utf-8")
                    elif provider in ("Archive", "Mediathek") or not cfg.get("use_proxy_in_strm", False):
                        strm_file.write_text(stream_url + "\n", encoding="utf-8")
                    else:
                        relay_url = f"{cfg.get('base_url', '').rstrip('/')}/stream/{entry_id}.ts"
                        strm_file.write_text(relay_url + "\n", encoding="utf-8")
                    media_file = strm_file

                write_episode_nfo(
                    base_path.with_suffix(".nfo"),
                    title=ep_title,
                    season=1,
                    episode=idx,
                    plot=it.get("description", ""),
                    aired=aired,
                    studio=channel or it.get("channel", "Mediathek"),
                    runtime_min=duration_min
                )
                download_subtitle(it.get("url_subtitle", ""), base_path)

                thumb_file = base_path.with_name(base_path.stem + "-thumb.jpg")
                if fetch_thumbnail(it.get("url_website", ""), thumb_file, stream_url):
                    for art_name in ("poster.jpg", "backdrop.jpg", "season01-poster.jpg"):
                        art_path = show_dir / art_name
                        if not art_path.exists():
                            shutil.copy2(thumb_file, art_path)

                state["entries"][entry_id] = {
                    "id": entry_id,
                    "source": provider.lower(),
                    "provider": provider,
                    "show": show_title,
                    "channel": channel or it.get("channel", ""),
                    "title": ep_title,
                    "mode": actual_mode,
                    "category": category,
                    "is_movie": False,
                    "file_path": str(media_file),
                    "base_path": str(base_path),
                    "direct_url": stream_url,
                    "page_url": it.get("url_website", ""),
                    "subtitle_url": it.get("url_subtitle", ""),
                    "aired": aired,
                    "added_at": int(time.time())
                }
                save_state(state)

                progress_state["done"] = idx
                progress_state["percent"] = int((idx / max(1, len(deduped_items))) * 100)

        if subscribe and not cancel_requested.is_set():
            sub_id = make_entry_id(f"sub_{channel}_{show_title}")
            state["subscriptions"][sub_id] = {
                "id": sub_id,
                "show": show_title,
                "channel": channel,
                "mode": mode,
                "category": category,
                "is_movie": is_movie,
                "last_sync": int(time.time())
            }
            save_state(state)

        trigger_jellyfin_refresh(cfg)
        if not cancel_requested.is_set():
            progress_state["last_msg"] = f"OK: {show_title} ({len(deduped_items)})"
    finally:
        progress_state["active"] = False


def import_custom_url(url: str, custom_show_name: str, mode: str, category: str = "General", provider: str = "YouTube"):
    cfg = load_config()
    lang = cfg.get("language", "en")
    state = load_state()
    media_root = Path(cfg.get("media_root", "/media"))

    target_prov_dir = media_root / sanitize_filename(provider or "YouTube")
    target_category_dir = target_prov_dir / sanitize_filename(category or "General")
    target_category_dir.mkdir(parents=True, exist_ok=True)

    progress_state.update({
        "active": True,
        "percent": 0,
        "done": 0,
        "total": 1,
        "current": t("progress_working", lang),
        "last_msg": ""
    })

    try:
        cmd_meta = ["yt-dlp", "-J", "--flat-playlist", url]
        res = run_tracked_cmd(cmd_meta, timeout=40)
        if res.returncode != 0:
            raise ValueError(f"yt-dlp: {res.stderr[:200]}")

        meta = json.loads(res.stdout)
        is_playlist = "entries" in meta and bool(meta["entries"])
        raw_items = meta["entries"] if is_playlist else [meta]

        detected_title = custom_show_name.strip() or meta.get("title") or "Import"
        folder_name = sanitize_filename(detected_title)
        show_dir = target_category_dir / folder_name
        season_dir = show_dir / "Season 01"
        season_dir.mkdir(parents=True, exist_ok=True)

        write_tvshow_nfo(show_dir, title=detected_title, studio=meta.get("extractor_key") or "Web", plot=meta.get("description", ""))

        progress_state["total"] = len(raw_items)

        for idx, it in enumerate(raw_items, start=1):
            if cancel_requested.is_set():
                progress_state["last_msg"] = t("msg_cancelled", lang)
                break

            ep_title = clean_display_title(detected_title, it.get("title") or f"Folge {idx}")
            item_url = it.get("webpage_url") or it.get("url") or url
            progress_state["current"] = f"{ep_title} ({idx}/{len(raw_items)})"

            entry_id = make_entry_id(f"url_{it.get('id', idx)}_{idx}")
            safe_ep = sanitize_filename(ep_title, max_len=80)
            base_name = f"{sanitize_filename(detected_title, max_len=60)} - S01E{idx:02d} - {safe_ep}"
            base_path = season_dir / base_name

            upload_date = it.get("upload_date") or ""
            aired = f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]}" if len(upload_date) == 8 else ""
            duration_min = max(1, int((it.get("duration") or 0) / 60))

            actual_mode = mode
            media_file = base_path.with_suffix(".strm")

            if mode == "mp4":
                mp4_file = base_path.with_suffix(".mp4")
                if not mp4_file.exists():
                    dl_cmd = [
                        "yt-dlp",
                        "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
                        "--no-warnings",
                        "-o", str(mp4_file),
                        item_url
                    ]
                    dl_res = run_tracked_cmd(dl_cmd, timeout=600)
                    if dl_res.returncode == 0 and mp4_file.exists():
                        media_file = mp4_file
                        base_path.with_suffix(".strm").unlink(missing_ok=True)
                    else:
                        actual_mode = "strm"
                else:
                    media_file = mp4_file

            if actual_mode == "strm":
                strm_file = base_path.with_suffix(".strm")
                relay_url = f"{cfg.get('base_url', '').rstrip('/')}/stream/{entry_id}.ts"
                strm_file.write_text(relay_url + "\n", encoding="utf-8")
                media_file = strm_file

            write_episode_nfo(
                base_path.with_suffix(".nfo"),
                title=ep_title,
                season=1,
                episode=idx,
                plot=it.get("description", ""),
                aired=aired,
                studio=it.get("extractor_key") or "Web",
                runtime_min=duration_min
            )

            thumb_file = base_path.with_name(base_path.stem + "-thumb.jpg")
            if fetch_thumbnail(item_url, thumb_file):
                for art_name in ("poster.jpg", "backdrop.jpg", "season01-poster.jpg"):
                    art_path = show_dir / art_name
                    if not art_path.exists():
                        shutil.copy2(thumb_file, art_path)

            state["entries"][entry_id] = {
                "id": entry_id,
                "source": provider.lower(),
                "provider": provider,
                "show": detected_title,
                "channel": it.get("extractor_key") or "Web",
                "title": ep_title,
                "mode": actual_mode,
                "category": category,
                "is_movie": False,
                "file_path": str(media_file),
                "base_path": str(base_path),
                "direct_url": "",
                "page_url": item_url,
                "subtitle_url": "",
                "aired": aired,
                "added_at": int(time.time())
            }
            save_state(state)

            progress_state["done"] = idx
            progress_state["percent"] = int((idx / max(1, len(raw_items))) * 100)

        trigger_jellyfin_refresh(cfg)
        if not cancel_requested.is_set():
            progress_state["last_msg"] = f"OK: {detected_title} ({len(raw_items)})"
    except Exception as e:
        progress_state["last_msg"] = f"Error: {e}"
    finally:
        progress_state["active"] = False


def migrate_strm_files():
    cfg = load_config()
    media_root = Path(cfg.get("media_root", "/media"))
    b_url = cfg.get("base_url", "").rstrip("/")
    state = load_state()
    entries = state.get("entries", {})
    if media_root.exists():
        for strm in media_root.glob("**/*.strm"):
            try:
                content = strm.read_text(encoding="utf-8").strip()
                if "/Pluto/" in str(strm) or "\\Pluto\\" in str(strm):
                    parent_name = strm.parent.parent.name if strm.parent.name == "Season 01" else strm.parent.name
                    target_eid = None
                    for eid, ent in entries.items():
                        if ent.get("provider") == "Pluto" and (ent.get("show") == parent_name or parent_name in ent.get("show", "")):
                            target_eid = eid
                            break
                    if not target_eid:
                        target_eid = make_entry_id(f"mvw_{parent_name}_{strm.stem}")
                    target_url = f"{b_url}/stream/{target_eid}.ts"
                    if content != target_url:
                        strm.write_text(target_url + "\n", encoding="utf-8")
                elif "DEINE_OMV_IP" in content and b_url and "DEINE_OMV_IP" not in b_url:
                    content = content.replace("http://DEINE_OMV_IP:8082", b_url)
                    host_only = b_url.replace("http://", "").replace("https://", "").split(":")[0]
                    content = content.replace("DEINE_OMV_IP", host_only)
                    strm.write_text(content + "\n", encoding="utf-8")
            except Exception:
                pass

def resolve_stream_url(entry: dict) -> Optional[str]:
    now = time.time()
    entry_id = entry["id"]

    cached = stream_cache.get(entry_id)
    if cached and cached.get("expires", 0) > now:
        return cached["url"]

    direct = entry.get("direct_url") or ""
    page = entry.get("page_url") or ""

    # Direct playable media file (MP4, HLS m3u8, direct CDN stream)
    is_direct_media = direct.startswith("http") and (
        ".m3u8" in direct.lower() or
        ".mp4" in direct.lower() or
        "mediathekviewweb" in direct.lower() or
        "daserste" in direct.lower() or
        "zdf.de" in direct.lower() or
        "arte.tv" in direct.lower() or
        "archive.org/download/" in direct.lower()
    ) and not ("pluto.tv" in direct.lower() or "youtube.com" in direct.lower() or "youtu.be" in direct.lower() or "redbull.com" in direct.lower())

    if is_direct_media:
        return direct

    # Web portal stream (Pluto TV, YouTube, Red Bull TV) -> resolve with yt-dlp
    target_url = page if (page and page.startswith("http")) else direct
    if target_url and target_url.startswith("http"):
        try:
            cmd = ["yt-dlp", "-g", "--no-warnings", target_url]
            res = run_tracked_cmd(cmd, timeout=30)
            lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip().startswith("http")]
            if lines:
                stream_cache[entry_id] = {"url": lines[0], "expires": now + 3600}
                return lines[0]
        except Exception as e:
            print(f"[Resolve Stream Error] {entry_id}: {e}")

    return direct or None


def download_single_entry_mp4(entry: dict) -> bool:
    try:
        base = Path(entry["base_path"])
        mp4_file = base.with_suffix(".mp4")
        if mp4_file.exists() and mp4_file.stat().st_size > 10000:
            base.with_suffix(".strm").unlink(missing_ok=True)
            return True

        ok = False
        if entry.get("direct_url"):
            ok = download_file_stream(entry["direct_url"], mp4_file)
        if not ok and entry.get("page_url") and not cancel_requested.is_set():
            cmd = ["yt-dlp", "-f", "best[ext=mp4]/best", "-o", str(mp4_file), entry["page_url"]]
            res = run_tracked_cmd(cmd, timeout=600)
            ok = res.returncode == 0 and mp4_file.exists()
        if ok:
            base.with_suffix(".strm").unlink(missing_ok=True)
            return True
    except Exception as e:
        print(f"[Download Error] {entry.get('title')}: {e}")
    return False


def run_show_download_all(show_name: str):
    cancel_requested.clear()
    cfg = load_config()
    lang = cfg.get("language", "en")
    state = load_state()

    clean_show = re.sub(r"\s*\([^\)]+\)$", "", show_name).strip().lower()

    to_download = [
        eid for eid, ent in state.get("entries", {}).items()
        if (re.sub(r"\s*\([^\)]+\)$", "", ent.get("show") or "").strip().lower() == clean_show) and ent.get("mode") != "mp4"
    ]

    if not to_download:
        progress_state["last_msg"] = f"OK: {show_name} (MP4)"
        return

    progress_state.update({
        "active": True,
        "percent": 0,
        "current": f"Download: {show_name} (0/{len(to_download)})",
        "done": 0,
        "total": len(to_download),
        "last_msg": ""
    })

    downloaded = 0
    try:
        for idx, eid in enumerate(to_download, start=1):
            if cancel_requested.is_set():
                progress_state["last_msg"] = t("msg_download_cancelled", lang)
                break

            st = load_state()
            ent = st["entries"].get(eid)
            if not ent:
                continue

            ep_title = ent.get("title") or f"Folge {idx}"
            progress_state["current"] = f"Lade {show_name}: {ep_title} ({idx}/{len(to_download)})"

            success = download_single_entry_mp4(ent)
            if success:
                st = load_state()
                if eid in st["entries"]:
                    st["entries"][eid]["mode"] = "mp4"
                    st["entries"][eid]["file_path"] = str(Path(ent["base_path"]).with_suffix(".mp4"))
                    save_state(st)
                downloaded += 1

            progress_state["done"] = idx
            progress_state["percent"] = int((idx / len(to_download)) * 100)

        st = load_state()
        for sub in st.get("subscriptions", {}).values():
            if re.sub(r"\s*\([^\)]+\)$", "", sub.get("show") or "").strip().lower() == clean_show:
                sub["mode"] = "mp4"
        save_state(st)

        trigger_jellyfin_refresh(cfg)
        if not cancel_requested.is_set():
            progress_state["last_msg"] = f"OK: {show_name} ({downloaded}/{len(to_download)})"
    finally:
        progress_state["active"] = False


def run_subscription_sync():
    cfg = load_config()
    state = load_state()
    subs = list(state.get("subscriptions", {}).values())

    for sub in subs:
        if cancel_requested.is_set():
            break
        try:
            results = query_mediathek(sub["show"], channel=sub.get("channel", ""), size=50)
            exact = [r for r in results if r.get("topic", "").lower() == sub["show"].lower()]
            if exact:
                import_mediathek_items(
                    sub["show"],
                    sub.get("channel", ""),
                    exact,
                    sub.get("mode", "strm"),
                    subscribe=True,
                    category=sub.get("category", "Serien"),
                    is_movie=sub.get("is_movie", False)
                )
        except Exception as e:
            print(f"[Abo-Sync] {sub['show']}: {e}")

    if cfg.get("auto_cleanup_expired", True):
        state = load_state()
        changed = False
        for eid, entry in list(state["entries"].items()):
            if entry.get("source") == "mediathek" and entry.get("mode") == "strm" and entry.get("direct_url"):
                try:
                    head = requests.head(entry["direct_url"], timeout=6, allow_redirects=True)
                    if head.status_code in (404, 410):
                        Path(entry["file_path"]).unlink(missing_ok=True)
                        base = Path(entry["base_path"])
                        base.with_suffix(".nfo").unlink(missing_ok=True)
                        del state["entries"][eid]
                        changed = True
                except Exception:
                    pass
        if changed:
            save_state(state)
            trigger_jellyfin_refresh(cfg)


def run_catalog_sync(target_prov: str = "all"):
    cancel_requested.clear()
    cfg = load_config()
    lang = cfg.get("language", "en")
    if not cfg.get("catalog_enabled", True):
        return

    cat_mode = cfg.get("catalog_mode", "strm")
    max_eps = max(1, int(cfg.get("catalog_max_episodes_per_show", 10)))

    # 1. Mediathek Sync
    if target_prov in ("all", "mediathek"):
        active_presets = cfg.get("catalog_active_presets", ["filme", "krimi", "kochen", "doku", "satire"])
        for p_key in active_presets:
            if cancel_requested.is_set():
                break
            if p_key in CATALOG_PRESETS:
                p_data = CATALOG_PRESETS[p_key]
                for s in p_data["shows"]:
                    if cancel_requested.is_set():
                        break
                    try:
                        results = query_mediathek(s["title"], channel=s.get("channel", ""), size=max_eps * 2)
                        exact = [r for r in results if r.get("topic", "").strip().lower() == s["title"].strip().lower()]
                        if not exact:
                            exact = results[:max_eps]
                        if exact:
                            import_mediathek_items(
                                s["title"],
                                s.get("channel", ""),
                                exact,
                                mode=cat_mode,
                                subscribe=True,
                                category=p_data["category"],
                                is_movie=p_data.get("is_movie", False),
                                provider="Mediathek"
                            )
                    except Exception as e:
                        print(f"[Sync Mediathek Error] {s['title']}: {e}")

    # 2. Internet Archive Sync
    if target_prov in ("all", "archive"):
        active_a = cfg.get("active_presets_archive", ["archive_noir", "archive_silent"])
        for a_key in active_a:
            if cancel_requested.is_set():
                break
            if a_key in CATALOG_PRESETS_ARCHIVE:
                a_data = CATALOG_PRESETS_ARCHIVE[a_key]
                try:
                    results = query_archive_org(a_data["query"], size=max_eps)
                    if not results and a_data.get("shows"):
                        results = []
                        for s_name in a_data["shows"]:
                            slug = re.sub(r'[^a-zA-Z0-9]+', '_', s_name.lower()).strip('_')
                            results.append({
                                "title": s_name,
                                "topic": "Internet Archive",
                                "channel": "Archive.org",
                                "description": f"Classic cinema: {s_name}",
                                "year": "",
                                "identifier": slug,
                                "url_website": f"https://archive.org/services/img/{slug}",
                                "page_url": f"https://archive.org/details/{slug}",
                                "url_video": f"https://archive.org/download/{slug}/{slug}.mp4",
                                "timestamp": int(time.time()),
                                "duration": 0
                            })
                    if results:
                        import_mediathek_items(
                            a_data["title"],
                            "Archive.org",
                            results,
                            mode=cat_mode,
                            subscribe=True,
                            category=a_data["category"],
                            is_movie=True,
                            provider="Archive"
                        )
                except Exception as e:
                    print(f"[Sync Archive Error] {a_data['title']}: {e}")

    # 3. Pluto TV Sync
    if target_prov in ("all", "pluto"):
        active_p = cfg.get("active_presets_pluto", list(CATALOG_PRESETS_PLUTO.keys()))
        for p_key in active_p:
            if cancel_requested.is_set():
                break
            if p_key in CATALOG_PRESETS_PLUTO:
                p_data = CATALOG_PRESETS_PLUTO[p_key]
                for s in p_data.get("shows", []):
                    if cancel_requested.is_set():
                        break
                    s_title = s["title"] if isinstance(s, dict) else str(s)
                    stream_hls = get_pluto_hls(s_title)
                    item = {
                        "title": s_title,
                        "topic": s_title,
                        "channel": "Pluto TV",
                        "description": f"Pluto TV Live & VOD: {s_title}",
                        "url_video": stream_hls,
                        "url_website": stream_hls,
                        "timestamp": int(time.time()),
                        "duration": 0
                    }
                    import_mediathek_items(
                        s_title,
                        "Pluto TV",
                        [item],
                        mode=cat_mode,
                        subscribe=True,
                        category=p_data["category"],
                        is_movie=p_data.get("is_movie", False),
                        provider="Pluto"
                    )

    # 4. Free Movies Sync
    if target_prov in ("all", "freemovies"):
        active_f = cfg.get("active_presets_freemovies", ["freemovies_action"])
        for f_key in active_f:
            if cancel_requested.is_set():
                break
            if f_key in CATALOG_PRESETS_FREEMOVIES:
                f_data = CATALOG_PRESETS_FREEMOVIES[f_key]
                for s_title in f_data.get("shows", []):
                    if cancel_requested.is_set():
                        break
                    item = {
                        "title": s_title,
                        "topic": s_title,
                        "channel": "FreeMovies",
                        "description": f"Licensed feature film: {s_title}",
                        "url_video": f"https://www.youtube.com/results?search_query={s_title}",
                        "url_website": "",
                        "timestamp": int(time.time()),
                        "duration": 0
                    }
                    import_mediathek_items(
                        s_title,
                        "FreeMovies",
                        [item],
                        mode=cat_mode,
                        subscribe=True,
                        category=f_data["category"],
                        is_movie=True,
                        provider="FreeMovies"
                    )

    # 5. Red Bull TV Sync
    if target_prov in ("all", "redbull"):
        active_r = cfg.get("active_presets_redbull", ["redbull_bike", "redbull_docs"])
        for r_key in active_r:
            if cancel_requested.is_set():
                break
            if r_key in CATALOG_PRESETS_REDBULL:
                r_data = CATALOG_PRESETS_REDBULL[r_key]
                for s_title in r_data.get("shows", []):
                    if cancel_requested.is_set():
                        break
                    slug = re.sub(r'[^a-zA-Z0-9]+', '-', s_title.lower()).strip('-')
                    item = {
                        "title": s_title,
                        "topic": s_title,
                        "channel": "Red Bull TV",
                        "description": f"Red Bull TV: {s_title}",
                        "url_video": f"https://www.redbull.com/int-en/films/{slug}",
                        "url_website": f"https://www.redbull.com/int-en/films/{slug}",
                        "timestamp": int(time.time()),
                        "duration": 0
                    }
                    import_mediathek_items(
                        s_title,
                        "Red Bull TV",
                        [item],
                        mode=cat_mode,
                        subscribe=True,
                        category=r_data["category"],
                        is_movie=False,
                        provider="RedBullTV"
                    )

    migrate_strm_files()
    trigger_jellyfin_refresh(cfg)
    if not cancel_requested.is_set():
        progress_state["last_msg"] = f"OK: Catalog sync ({cat_mode.upper()})"
    progress_state["active"] = False


def background_loop():
    while True:
        cfg = load_config()
        interval = max(1, int(cfg.get("sync_interval_hours", 12)))
        time.sleep(interval * 3600)
        run_subscription_sync()
        if cfg.get("catalog_enabled", True) and cfg.get("catalog_auto_sync", True):
            run_catalog_sync()


threading.Thread(target=background_loop, daemon=True).start()
threading.Thread(target=migrate_strm_files, daemon=True).start()


@app.get("/pluto.m3u")
def get_pluto_m3u():
    lines = ["#EXTM3U"]
    for title, cid in PLUTO_CHANNELS.items():
        # Clean title
        ch_name = title
        stream_url = get_pluto_hls(title)
        lines.append(f'#EXTINF:-1 tvg-id="{cid}" tvg-name="{ch_name}" group-title="Pluto TV",{ch_name}')
        lines.append(stream_url)
    content = "\n".join(lines) + "\n"
    return Response(
        content=content,
        media_type="application/x-mpegurl",
        headers={
            "Content-Disposition": "inline; filename=pluto.m3u",
            "Access-Control-Allow-Origin": "*"
        }
    )

@app.options("/stream/{entry_id}")
@app.options("/stream/{entry_id:path}")
@app.options("/play/{entry_id}")
@app.options("/play/{entry_id:path}")
def stream_options(entry_id: str):
    return Response(
        status_code=200,
        headers={
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "GET, HEAD, OPTIONS",
            "Access-Control-Allow-Headers": "*",
        }
    )


@app.head("/stream/{entry_id}")
@app.head("/stream/{entry_id:path}")
@app.head("/play/{entry_id}")
@app.head("/play/{entry_id:path}")
def stream_head(entry_id: str):
    state = load_state()
    clean_id = entry_id.replace(".ts", "").replace(".strm", "")
    entry = state["entries"].get(clean_id) or state["entries"].get(entry_id)
    if not entry:
        for eid, ent in state["entries"].items():
            if eid.startswith(clean_id) or clean_id.startswith(eid):
                entry = ent
                break
    if not entry:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    return Response(
        status_code=200,
        headers={
            "Content-Type": "video/mp2t",
            "Accept-Ranges": "bytes",
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "no-cache",
        }
    )


@app.get("/stream/{entry_id}")
@app.get("/stream/{entry_id:path}")
@app.get("/play/{entry_id}")
@app.get("/play/{entry_id:path}")
def stream_relay(entry_id: str):
    state = load_state()
    clean_id = entry_id.replace(".ts", "").replace(".strm", "")
    entry = state["entries"].get(clean_id) or state["entries"].get(entry_id)
    if not entry:
        for eid, ent in state["entries"].items():
            if eid.startswith(clean_id) or clean_id.startswith(eid):
                entry = ent
                break
    if not entry:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")

    stream_url = resolve_stream_url(entry)
    if not stream_url:
        raise HTTPException(status_code=502, detail="Stream nicht verfügbar")

    # If it is a direct MP4 file that is not from pluto, redirect directly with CORS:
    if stream_url.lower().endswith(".mp4") and "pluto" not in stream_url.lower():
        return RedirectResponse(url=stream_url, status_code=302, headers={"Access-Control-Allow-Origin": "*"})

    # For Pluto TV, HLS or web streams: relay continuous MPEG-TS via ffmpeg with Browser User-Agent
    u_agent = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    cmd = [
        "ffmpeg",
        "-loglevel", "error",
        "-headers", f"User-Agent: {u_agent}\r\nReferer: https://pluto.tv/\r\n",
        "-re",
        "-i", stream_url,
        "-c", "copy",
        "-f", "mpegts",
        "pipe:1"
    ]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    with procs_lock:
        active_procs.append(proc)

    def iter_stream():
        try:
            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                yield chunk
        except Exception:
            pass
        finally:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                proc.kill()
            with procs_lock:
                if proc in active_procs:
                    active_procs.remove(proc)

    return StreamingResponse(
        iter_stream(),
        media_type="video/mp2t",
        headers={
            "Content-Type": "video/mp2t",
            "Accept-Ranges": "bytes",
            "Access-Control-Allow-Origin": "*",
            "Cache-Control": "no-cache",
        }
    )


@app.get("/api/progress")
def get_progress():
    return JSONResponse(progress_state)


@app.post("/api/cancel")
def cancel_current_operation(tab: str = "library"):
    cancel_requested.set()
    with procs_lock:
        for p in list(active_procs):
            try:
                p.terminate()
            except Exception:
                pass
    progress_state["active"] = False
    progress_state["last_msg"] = "Cancelled."
    return RedirectResponse(f"/?tab={tab}", status_code=303)


@app.get("/set-language/{lang}")
def route_set_language(lang: str, tab: str = "catalog"):
    if lang in ("de", "en"):
        cfg = load_config()
        cfg["language"] = lang
        save_config(cfg)
    return RedirectResponse(f"/?tab={tab}", status_code=303)


@app.get("/api/test-jellyfin")
def api_test_jellyfin():
    cfg = load_config()
    try:
        r = jellyfin_request("GET", "/System/Info", cfg)
        r.raise_for_status()
        info = r.json()
        return {"ok": True, "msg": f"OK: {info.get('ServerName')} (v{info.get('Version')})"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}


@app.post("/catalog/sync")
def route_catalog_sync(provider: str = "all", tab: str = "catalog"):
    threading.Thread(target=run_catalog_sync, args=(provider,), daemon=True).start()
    return RedirectResponse(f"/?tab={tab}", status_code=303)


@app.post("/catalog/config")
def route_catalog_config(
    provider: str = Form("mediathek"),
    tab: str = Form("catalog"),
    catalog_enabled: Optional[str] = Form(None),
    catalog_auto_sync: Optional[str] = Form(None),
    catalog_mode: str = Form("strm"),
    catalog_max_episodes: int = Form(10),
    active_presets: List[str] = Form([])
):
    cfg = load_config()
    cfg["catalog_enabled"] = catalog_enabled == "on"
    cfg["catalog_auto_sync"] = catalog_auto_sync == "on"
    cfg["catalog_mode"] = catalog_mode
    cfg["catalog_max_episodes_per_show"] = max(1, catalog_max_episodes)
    if provider == "mediathek":
        cfg["catalog_active_presets"] = active_presets
    elif provider == "pluto":
        cfg["active_presets_pluto"] = active_presets
    elif provider == "archive":
        cfg["active_presets_archive"] = active_presets
    elif provider == "freemovies":
        cfg["active_presets_freemovies"] = active_presets
    elif provider == "redbull":
        cfg["active_presets_redbull"] = active_presets
    save_config(cfg)
    threading.Thread(target=run_catalog_sync, args=(provider,), daemon=True).start()
    return RedirectResponse(f"/?tab={tab}", status_code=303)


@app.post("/catalog/add-custom")
def route_catalog_add_custom(
    show_title: str = Form(...),
    category: str = Form("Serien"),
    is_movie: Optional[str] = Form(None)
):
    name = show_title.strip()
    if name:
        cfg = load_config()
        custom = cfg.get("catalog_custom_shows", [])
        exists = any((s == name if isinstance(s, str) else s.get("title") == name) for s in custom)
        if not exists:
            custom.append({
                "title": name,
                "category": category,
                "is_movie": is_movie == "on"
            })
            cfg["catalog_custom_shows"] = custom
            save_config(cfg)
    return RedirectResponse("/?tab=catalog", status_code=303)


@app.post("/catalog/delete-custom")
def route_catalog_delete_custom(show_title: str = Form(...)):
    cfg = load_config()
    custom = [s for s in cfg.get("catalog_custom_shows", []) if (s != show_title and (not isinstance(s, dict) or s.get("title") != show_title))]
    cfg["catalog_custom_shows"] = custom
    save_config(cfg)
    return RedirectResponse("/?tab=catalog", status_code=303)


@app.post("/settings")
def update_settings(
    language: str = Form("en"),
    media_root: str = Form("/media"),
    base_url: str = Form(...),
    jellyfin_url: str = Form(""),
    jellyfin_api_key: str = Form(""),
    default_mode: str = Form("strm"),
    catalog_mode: str = Form("strm"),
    use_proxy_in_strm: Optional[str] = Form(None),
    auto_cleanup_expired: Optional[str] = Form(None),
    sync_interval_hours: int = Form(12)
):
    cfg = load_config()
    cfg.update({
        "language": language if language in ("de", "en") else "en",
        "media_root": media_root.strip() or "/media",
        "base_url": base_url.strip().rstrip("/"),
        "jellyfin_url": jellyfin_url.strip().rstrip("/"),
        "jellyfin_api_key": jellyfin_api_key.strip(),
        "default_mode": default_mode,
        "catalog_mode": catalog_mode,
        "use_proxy_in_strm": use_proxy_in_strm == "on",
        "auto_cleanup_expired": auto_cleanup_expired == "on",
        "sync_interval_hours": max(1, sync_interval_hours)
    })
    save_config(cfg)
    return RedirectResponse("/?tab=settings", status_code=303)


@app.post("/import/show")
def route_import_show(
    show_title: str = Form(...),
    channel: str = Form(""),
    mode: str = Form("strm"),
    category: str = Form("Serien"),
    is_movie: Optional[str] = Form(None),
    subscribe: Optional[str] = Form(None)
):
    cancel_requested.clear()
    results = query_mediathek(show_title, channel=channel, size=100)
    exact = [r for r in results if r.get("topic", "").lower() == show_title.lower()]
    if not exact:
        exact = results[:30]
    threading.Thread(
        target=import_mediathek_items,
        args=(show_title, channel, exact, mode, subscribe == "on", category, is_movie == "on"),
        daemon=True
    ).start()
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/import/url")
def route_import_url(
    url: str = Form(...),
    show_name: str = Form(""),
    mode: str = Form("strm"),
    category: str = Form("Eigene")
):
    cancel_requested.clear()
    threading.Thread(
        target=import_custom_url,
        args=(url.strip(), show_name, mode, category),
        daemon=True
    ).start()
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/upgrade/{entry_id}")
def upgrade_to_mp4(entry_id: str):
    state = load_state()
    entry = state["entries"].get(entry_id)
    if not entry:
        raise HTTPException(status_code=404)

    cancel_requested.clear()
    def _job():
        cfg = load_config()
        lang = cfg.get("language", "en")
        progress_state.update({"active": True, "percent": 20, "current": f"MP4: {entry['title']}", "done": 0, "total": 1})
        try:
            ok = download_single_entry_mp4(entry)
            if ok and not cancel_requested.is_set():
                st = load_state()
                st["entries"][entry_id]["mode"] = "mp4"
                st["entries"][entry_id]["file_path"] = str(Path(entry["base_path"]).with_suffix(".mp4"))
                save_state(st)
                trigger_jellyfin_refresh(cfg)
                progress_state["last_msg"] = f"{t('saved_msg', lang)} {entry['title']}"
            elif cancel_requested.is_set():
                progress_state["last_msg"] = t("msg_download_cancelled", lang)
        finally:
            progress_state["percent"] = 100
            progress_state["active"] = False

    threading.Thread(target=_job, daemon=True).start()
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/show/download-all")
def route_show_download_all(show_name: str = Form(...)):
    threading.Thread(target=run_show_download_all, args=(show_name.strip(),), daemon=True).start()
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/api/refresh-jellyfin")
def route_refresh_jellyfin():
    cfg = load_config()
    trigger_jellyfin_refresh(cfg)
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/delete/{entry_id}")
def delete_entry(entry_id: str):
    cfg = load_config()
    state = load_state()
    entry = state["entries"].pop(entry_id, None)
    if entry:
        base = Path(entry.get("base_path", ""))
        for suffix in (".strm", ".mp4", ".nfo", ".de.srt", ".de.vtt"):
            base.with_suffix(suffix).unlink(missing_ok=True)
        base.with_name(base.stem + "-thumb.jpg").unlink(missing_ok=True)

        parent_dir = base.parent
        show_dir = parent_dir.parent if parent_dir.name == "Season 01" else parent_dir
        if show_dir.exists():
            remaining = list(show_dir.glob("**/*.strm")) + list(show_dir.glob("**/*.mp4"))
            if not remaining:
                shutil.rmtree(show_dir, ignore_errors=True)

        save_state(state)
        trigger_jellyfin_refresh(cfg)
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/delete/show")
def delete_show(show_name: str = Form(...)):
    cfg = load_config()
    state = load_state()
    removed_count = 0
    show_dirs_to_clean = set()

    clean_target = re.sub(r"\s*\([^\)]+\)$", "", show_name).strip().lower()

    for eid, entry in list(state.get("entries", {}).items()):
        e_show = re.sub(r"\s*\([^\)]+\)$", "", entry.get("show") or "").strip().lower()
        if e_show == clean_target:
            removed_count += 1
            base = Path(entry.get("base_path", ""))
            for suffix in (".strm", ".mp4", ".nfo", ".de.srt", ".de.vtt"):
                base.with_suffix(suffix).unlink(missing_ok=True)
            base.with_name(base.stem + "-thumb.jpg").unlink(missing_ok=True)

            parent_dir = base.parent
            show_dir = parent_dir.parent if parent_dir.name == "Season 01" else parent_dir
            if show_dir.exists():
                show_dirs_to_clean.add(show_dir)

            del state["entries"][eid]

    for sdir in show_dirs_to_clean:
        shutil.rmtree(sdir, ignore_errors=True)

    for sub_id, sub in list(state.get("subscriptions", {}).items()):
        s_show = re.sub(r"\s*\([^\)]+\)$", "", sub.get("show") or "").strip().lower()
        if s_show == clean_target:
            del state["subscriptions"][sub_id]

    media_root = Path(cfg.get("media_root", "/media"))
    safe_show = sanitize_filename(show_name)
    clean_safe_show = sanitize_filename(re.sub(r"\s*\([^\)]+\)$", "", show_name).strip())

    if media_root.exists():
        for s_name in (safe_show, clean_safe_show):
            if (media_root / s_name).exists():
                shutil.rmtree(media_root / s_name, ignore_errors=True)
            for l1 in media_root.iterdir():
                if l1.is_dir():
                    if (l1 / s_name).exists():
                        shutil.rmtree(l1 / s_name, ignore_errors=True)
                    for l2 in l1.iterdir():
                        if l2.is_dir() and (l2 / s_name).exists():
                            shutil.rmtree(l2 / s_name, ignore_errors=True)

    save_state(state)
    trigger_jellyfin_refresh(cfg)
    progress_state["last_msg"] = f"OK: {show_name} (-{removed_count})"
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/sub/delete/{sub_id}")
def delete_sub(sub_id: str):
    state = load_state()
    state.get("subscriptions", {}).pop(sub_id, None)
    save_state(state)
    return RedirectResponse("/?tab=library", status_code=303)


@app.get("/", response_class=HTMLResponse)
def index(request: Request, tab: str = "catalog", q: str = "", channel: str = ""):
    cfg = load_config()
    if request:
        detected = str(request.base_url).rstrip("/")
        if detected and "127.0.0.1" not in detected and "localhost" not in detected:
            if cfg.get("base_url") in ("http://localhost:8082", "http://DEINE_OMV_IP:8082", ""):
                cfg["base_url"] = detected
                save_config(cfg)
    lang = cfg.get("language", "en")
    state = load_state()
    entries = list(state.get("entries", {}).values())
    subs = list(state.get("subscriptions", {}).values())

    # Gruppierung ohne doppelte Serien und ohne doppelte Folgen
    shows_map: Dict[str, dict] = {}
    for e in entries:
        raw_show = e.get("show") or "Unbekannt"
        # Vereinheitliche z. B. 'Tatort (ARD)' und 'Tatort'
        clean_show_title = re.sub(r"\s*\([^\)]+\)$", "", raw_show).strip() or raw_show.strip()
        prov = e.get("provider") or "Mediathek"
        show_key = f"{prov.lower()}_{clean_show_title.lower()}"

        if show_key not in shows_map:
            shows_map[show_key] = {
                "title": clean_show_title,
                "provider": prov,
                "channel": e.get("channel") or prov,
                "category": e.get("category") or "General",
                "episodes": [],
                "seen_episodes": set(),
                "latest_added": e.get("added_at") or 0,
                "has_mp4": False,
                "has_strm": False
            }

        ep_norm = normalize_title(clean_show_title, e.get("title") or "")
        if ep_norm not in shows_map[show_key]["seen_episodes"]:
            shows_map[show_key]["seen_episodes"].add(ep_norm)
            shows_map[show_key]["episodes"].append(e)

        if (e.get("added_at") or 0) > shows_map[show_key]["latest_added"]:
            shows_map[show_key]["latest_added"] = e.get("added_at") or 0
        if e.get("mode") == "mp4":
            shows_map[show_key]["has_mp4"] = True
        else:
            shows_map[show_key]["has_strm"] = True

    sorted_shows = sorted(shows_map.values(), key=lambda x: x["latest_added"], reverse=True)
    count_strm = sum(1 for e in entries if e.get("mode") != "mp4")
    count_mp4 = sum(1 for e in entries if e.get("mode") == "mp4")

    # --- TAB: CATALOG ---
    active_presets = set(cfg.get("catalog_active_presets", ["filme", "krimi", "kochen", "doku", "satire"]))
    custom_shows = cfg.get("catalog_custom_shows", [])
    max_eps = cfg.get("catalog_max_episodes_per_show", 10)
    current_cat_mode = cfg.get("catalog_mode", "strm")

    catalog_cards_html = ""
    for p_id, p_info in CATALOG_PRESETS.items():
        is_checked = p_id in active_presets
        shows_list_str = ", ".join(s["title"] for s in p_info["shows"])
        p_title = t(p_info.get("title_key", ""), lang) or p_info.get("category", "")
        catalog_cards_html += f"""
        <div class="preset-row">
            <label class="preset-label">
                <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''}>
                <strong>{html.escape(p_title)}</strong>
                <span class="cat-pill">{html.escape(p_info['category'])}</span>
            </label>
            <div class="shows-preview">{html.escape(shows_list_str)}</div>
        </div>
        """

    custom_shows_rows = ""
    for s in custom_shows:
        title = s if isinstance(s, str) else s.get("title", "")
        cat = "Serien" if isinstance(s, str) else s.get("category", "Serien")
        is_m = False if isinstance(s, str) else s.get("is_movie", False)
        custom_shows_rows += f"""<tr>
            <td><strong>{html.escape(title)}</strong></td>
            <td><span class="cat-pill">{html.escape(cat)}</span> {'(Film)' if is_m else ''}</td>
            <td style="text-align:right;">
                <form method="post" action="/catalog/delete-custom" style="display:inline;">
                    <input type="hidden" name="show_title" value="{html.escape(title)}">
                    <button type="submit" class="btn-danger-sm">{t('btn_delete', lang)}</button>
                </form>
            </td>
        </tr>"""


    # --- TAB: PLUTO CARDS ---
    active_pluto = set(cfg.get("active_presets_pluto", list(CATALOG_PRESETS_PLUTO.keys())))
    pluto_cards_html = ""
    for p_id, p_info in CATALOG_PRESETS_PLUTO.items():
        is_checked = p_id in active_pluto
        shows_list_str = ", ".join(p_info["shows"])
        pluto_cards_html += f"""
        <div class="preset-row">
            <label class="preset-label">
                <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''}>
                <strong>{html.escape(p_info['title'])}</strong>
                <span class="cat-pill">{html.escape(p_info['category'])}</span>
            </label>
            <div class="shows-preview">{html.escape(shows_list_str)}</div>
        </div>
        """

    # --- TAB: ARCHIVE CARDS ---
    active_archive = set(cfg.get("active_presets_archive", ["archive_noir", "archive_silent"]))
    archive_cards_html = ""
    for p_id, p_info in CATALOG_PRESETS_ARCHIVE.items():
        is_checked = p_id in active_archive
        shows_list_str = ", ".join(p_info["shows"])
        archive_cards_html += f"""
        <div class="preset-row">
            <label class="preset-label">
                <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''}>
                <strong>{html.escape(p_info['title'])}</strong>
                <span class="cat-pill">{html.escape(p_info['category'])}</span>
            </label>
            <div class="shows-preview">{html.escape(shows_list_str)}</div>
        </div>
        """

    # --- TAB: FREEMOVIES CARDS ---
    active_freemovies = set(cfg.get("active_presets_freemovies", ["freemovies_action"]))
    freemovies_cards_html = ""
    for p_id, p_info in CATALOG_PRESETS_FREEMOVIES.items():
        is_checked = p_id in active_freemovies
        shows_list_str = ", ".join(p_info["shows"])
        freemovies_cards_html += f"""
        <div class="preset-row">
            <label class="preset-label">
                <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''}>
                <strong>{html.escape(p_info['title'])}</strong>
                <span class="cat-pill">{html.escape(p_info['category'])}</span>
            </label>
            <div class="shows-preview">{html.escape(shows_list_str)}</div>
        </div>
        """

    # --- TAB: REDBULL CARDS ---
    active_redbull = set(cfg.get("active_presets_redbull", ["redbull_bike", "redbull_docs"]))
    redbull_cards_html = ""
    for p_id, p_info in CATALOG_PRESETS_REDBULL.items():
        is_checked = p_id in active_redbull
        shows_list_str = ", ".join(p_info["shows"])
        redbull_cards_html += f"""
        <div class="preset-row">
            <label class="preset-label">
                <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''}>
                <strong>{html.escape(p_info['title'])}</strong>
                <span class="cat-pill">{html.escape(p_info['category'])}</span>
            </label>
            <div class="shows-preview">{html.escape(shows_list_str)}</div>
        </div>
        """

    # --- TAB: SEARCH ---
    search_html = ""
    if tab == "search" and q.strip():
        try:
            raw = query_mediathek(q.strip(), channel=channel.strip(), size=100)
            grouped: Dict[tuple, List[dict]] = {}
            for r in raw:
                key = (r.get("topic") or "Unbekannt", r.get("channel") or "")
                grouped.setdefault(key, []).append(r)

            if not grouped:
                search_html = f"<p class='muted'>{t('no_results', lang)}</p>"
            else:
                cards = ""
                for (topic, ch), eps in grouped.items():
                    sample = eps[0]
                    desc = html.escape((sample.get("description") or "")[:200])
                    cards += f"""
                    <div class="card">
                        <div class="card-head">
                            <div>
                                <strong>{html.escape(topic)}</strong>
                                <span class="badge">{html.escape(ch)}</span>
                                <span class="badge ok">{len(eps)} {t('label_entries_count', lang)}</span>
                            </div>
                            <form method="post" action="/import/show" class="inline-form">
                                <input type="hidden" name="show_title" value="{html.escape(topic)}">
                                <input type="hidden" name="channel" value="{html.escape(ch)}">
                                <select name="category">
                                    <option value="Serien">{t('folder_prefix', lang)} {t('cat_krimi', lang)} (Serien)</option>
                                    <option value="Filme">{t('folder_prefix', lang)} {t('cat_filme', lang)} (Filme)</option>
                                    <option value="Kochen-Ernaehrung">{t('folder_prefix', lang)} {t('cat_kochen', lang)}</option>
                                    <option value="Verbraucher">{t('folder_prefix', lang)} {t('cat_verbraucher', lang)}</option>
                                    <option value="Dokus">{t('folder_prefix', lang)} {t('cat_doku', lang)}</option>
                                    <option value="Wissen">{t('folder_prefix', lang)} {t('cat_wissen', lang)}</option>
                                    <option value="Reise-Heimat">{t('folder_prefix', lang)} {t('cat_reise', lang)}</option>
                                    <option value="Gesundheit">{t('folder_prefix', lang)} {t('cat_gesundheit', lang)}</option>
                                    <option value="Satire-Talk">{t('folder_prefix', lang)} {t('cat_satire', lang)}</option>
                                    <option value="Reportagen">{t('folder_prefix', lang)} {t('cat_reportage', lang)}</option>
                                    <option value="Kultur">{t('folder_prefix', lang)} {t('cat_kultur', lang)}</option>
                                    <option value="Kinder">{t('folder_prefix', lang)} {t('cat_kinder', lang)}</option>
                                    <option value="Sport">{t('folder_prefix', lang)} {t('cat_sport', lang)}</option>
                                </select>
                                <select name="mode">
                                    <option value="strm" {'selected' if cfg['default_mode']=='strm' else ''}>{t('opt_strm', lang)}</option>
                                    <option value="mp4" {'selected' if cfg['default_mode']=='mp4' else ''}>{t('opt_mp4', lang)}</option>
                                </select>
                                <label class="chk"><input type="checkbox" name="is_movie"> {t('label_movie', lang)}</label>
                                <label class="chk"><input type="checkbox" name="subscribe"> {t('label_sub', lang)}</label>
                                <button type="submit" class="btn">{t('btn_import', lang)}</button>
                            </form>
                        </div>
                        <p class="muted" style="margin-top:6px;">{desc}...</p>
                    </div>
                    """
                search_html = cards
        except Exception as e:
            search_html = f"<p class='err'>{t('search_error', lang)} {html.escape(str(e))}</p>"

    # --- TAB: LIBRARY ---
    shows_cards_html = ""
    for s in sorted_shows:
        s_title = s["title"]
        s_chan = s["channel"]
        s_cat = s.get("category", "Serien")
        eps = sorted(s["episodes"], key=lambda x: x.get("title", ""))
        added_date = datetime.fromtimestamp(s["latest_added"]).strftime("%d.%m.%Y, %H:%M") if s["latest_added"] else "-"

        badges = [f'<span class="cat-pill">{html.escape(s.get("provider", "Mediathek"))}</span>']
        if s["has_strm"]:
            badges.append('<span class="badge">STRM</span>')
        if s["has_mp4"]:
            badges.append('<span class="badge ok">MP4</span>')
        badges_html = " ".join(badges)

        download_all_btn = f'''
            <form method="post" action="/show/download-all" style="display:inline; margin-right:4px;">
                <input type="hidden" name="show_name" value="{html.escape(s_title)}">
                <button type="submit" class="btn-sm" style="background:#2563eb;" title="{t('btn_download_season', lang)}">{t('btn_download_season', lang)}</button>
            </form>
        ''' if s["has_strm"] else ""

        ep_rows = ""
        for ep in eps:
            ep_mode = '<span class="badge ok">MP4</span>' if ep.get("mode") == "mp4" else '<span class="badge">STRM</span>'
            up_btn = f'''<form method="post" action="/upgrade/{ep['id']}" style="display:inline;">
                        <button type="submit" class="btn-sm">{t('btn_download_single', lang)}</button>
                    </form>''' if ep.get("mode") == "strm" else ""
            del_btn = f'''<form method="post" action="/delete/{ep['id']}" style="display:inline;" onsubmit="return confirm('{t('confirm_delete_entry', lang)}');">
                    <button type="submit" class="btn-danger-sm">{t('btn_delete', lang)}</button>
                </form>'''
            ep_rows += f'''
                <tr>
                    <td style="font-size:0.9rem;">{html.escape(ep.get('title') or 'Unbenannt')}</td>
                    <td>{ep_mode}</td>
                    <td class="muted" style="font-size:0.85rem;">{html.escape(ep.get('aired') or '-')}</td>
                    <td style="text-align:right;">{up_btn} {del_btn}</td>
                </tr>
            '''

        shows_cards_html += f'''
        <div class="card" style="margin-bottom:12px;">
            <div class="card-head">
                <div>
                    <strong style="font-size:1.05rem;">{html.escape(s_title)}</strong>
                    <span class="badge">{html.escape(s_chan)}</span>
                    <span class="cat-pill">{html.escape(s_cat)}</span>
                    <span class="badge ok">{len(eps)}</span>
                    {badges_html}
                    <span class="muted" style="margin-left:10px; font-size:0.8rem;">{added_date}</span>
                </div>
                <div>
                    {download_all_btn}
                    <form method="post" action="/delete/show" style="display:inline;" onsubmit="return confirm('{t('confirm_delete_show', lang)}');">
                        <input type="hidden" name="show_name" value="{html.escape(s_title)}">
                        <button type="submit" class="btn-danger-sm">{t('btn_delete', lang)}</button>
                    </form>
                </div>
            </div>
            <details style="margin-top:8px;">
                <summary class="muted" style="cursor:pointer; font-size:0.85rem;">{t('show_entries_toggle', lang)} ({len(eps)}) ▾</summary>
                <table style="margin-top:8px; width:100%;">
                    <thead>
                        <tr>
                            <th>{t('th_title', lang)}</th>
                            <th>{t('th_mode', lang)}</th>
                            <th>{t('th_date', lang)}</th>
                            <th style="text-align:right;">{t('th_action', lang)}</th>
                        </tr>
                    </thead>
                    <tbody>{ep_rows}</tbody>
                </table>
            </details>
        </div>
        '''

    sub_rows = "".join(
        f'''<tr>
            <td><strong>{html.escape(s['show'])}</strong> ({html.escape(s.get('channel',''))})</td>
            <td><span class="cat-pill">{html.escape(s.get('category','Serien'))}</span></td>
            <td>{html.escape(s.get('mode','strm').upper())}</td>
            <td style="text-align:right;">
                <form method="post" action="/sub/delete/{s['id']}" style="display:inline;">
                    <button type="submit" class="btn-danger-sm">{t('btn_sub_cancel', lang)}</button>
                </form>
                <form method="post" action="/show/download-all" style="display:inline; margin-left:6px;">
                    <input type="hidden" name="show_name" value="{html.escape(s['show'])}">
                    <button type="submit" class="btn-sm" style="background:#2563eb;">{t('btn_download_season', lang)}</button>
                </form>
            </td>
        </tr>'''
        for s in subs
    )

    return f"""<!doctype html>
<html lang="{lang}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mediathek</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #0f1115; color: #d1d5db; margin: 0; padding: 18px; line-height: 1.4; }}
  .nav-bar {{ display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #232730; padding-bottom: 10px; margin-bottom: 18px; flex-wrap: wrap; gap: 8px; }}
  .nav {{ display: flex; gap: 8px; flex-wrap: wrap; }}
  .nav a {{ color: #9ca3af; text-decoration: none; padding: 6px 12px; border-radius: 5px; font-weight: 500; font-size: 0.92rem; }}
  .nav a.active {{ background: #2563eb; color: #fff; }}
  .lang-switch {{ display: flex; gap: 4px; font-size: 0.85rem; align-items: center; }}
  .lang-switch a {{ color: #9ca3af; text-decoration: none; padding: 3px 7px; border-radius: 4px; border: 1px solid #2e3440; }}
  .lang-switch a.current {{ background: #374151; color: #fff; font-weight: bold; border-color: #4b5563; }}
  input, select {{ background: #161920; border: 1px solid #2e3440; color: #fff; padding: 6px 10px; border-radius: 5px; font-size: 0.9rem; }}
  .btn {{ background: #2563eb; color: #fff; border: none; padding: 6px 12px; border-radius: 5px; cursor: pointer; font-weight: 500; font-size: 0.9rem; }}
  .btn-sm {{ background: #374151; color: #fff; border: none; padding: 4px 8px; border-radius: 4px; cursor: pointer; font-size: 0.8rem; }}
  .btn-danger-sm {{ background: #991b1b; color: #fff; border: none; padding: 4px 8px; border-radius: 4px; cursor: pointer; font-size: 0.8rem; }}
  .btn-sync {{ background: #15803d; color: #fff; border: none; padding: 8px 16px; border-radius: 5px; cursor: pointer; font-weight: 600; font-size: 0.95rem; }}
  .card {{ background: #14171e; border: 1px solid #222630; border-radius: 6px; padding: 12px; margin-bottom: 10px; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 8px; }}
  .inline-form {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
  .badge {{ background: #2a303c; color: #9ca3af; padding: 2px 6px; border-radius: 4px; font-size: 0.78rem; }}
  .badge.ok {{ background: #14532d; color: #86efac; }}
  .cat-pill {{ background: #1e3a5f; color: #93c5fd; padding: 2px 6px; border-radius: 4px; font-size: 0.78rem; }}
  .muted {{ color: #6b7280; font-size: 0.85rem; }}
  .err {{ color: #ef4444; }}
  .chk {{ font-size: 0.85rem; display: flex; align-items: center; gap: 5px; cursor: pointer; }}
  table {{ width: 100%; border-collapse: collapse; background: #14171e; border-radius: 6px; overflow: hidden; }}
  th, td {{ padding: 8px 10px; border-bottom: 1px solid #222630; text-align: left; font-size: 0.88rem; }}
  th {{ background: #1a1e27; font-size: 0.78rem; text-transform: uppercase; color: #9ca3af; }}
  .progress-wrap {{ display: none; background: #14171e; border: 1px solid #2563eb; padding: 10px; border-radius: 6px; margin-bottom: 14px; font-size: 0.88rem; }}
  .bar-bg {{ background: #222630; height: 8px; border-radius: 4px; overflow: hidden; margin-top: 6px; }}
  .bar-fill {{ background: #2563eb; height: 100%; width: 0%; transition: width 0.3s; }}
  .form-grid {{ display: grid; gap: 10px; max-width: 550px; }}
  .form-grid label {{ display: flex; flex-direction: column; gap: 4px; font-size: 0.88rem; }}
  .preset-row {{ display: flex; align-items: center; justify-content: space-between; padding: 8px 10px; border-bottom: 1px solid #1f232b; gap: 12px; }}
  .preset-row:last-child {{ border-bottom: none; }}
  .preset-label {{ display: flex; align-items: center; gap: 8px; font-size: 0.92rem; cursor: pointer; min-width: 260px; }}
  .shows-preview {{ font-size: 0.8rem; color: #6b7280; text-align: right; }}
</style>
</head>
<body>
  <div class="nav-bar">
    <div class="nav">
      <a href="/?tab=catalog" class="{'active' if tab=='catalog' else ''}">{t('nav_catalog', lang)}</a>
      <a href="/?tab=pluto" class="{'active' if tab=='pluto' else ''}">{t('nav_pluto', lang)}</a>
      <a href="/?tab=archive" class="{'active' if tab=='archive' else ''}">{t('nav_archive', lang)}</a>
      <a href="/?tab=freemovies" class="{'active' if tab=='freemovies' else ''}">{t('nav_freemovies', lang)}</a>
      <a href="/?tab=redbull" class="{'active' if tab=='redbull' else ''}">{t('nav_redbull', lang)}</a>
      <a href="/?tab=url" class="{'active' if tab=='url' else ''}">{t('nav_youtube', lang)}</a>
      <a href="/?tab=search" class="{'active' if tab=='search' else ''}">{t('nav_search', lang)}</a>
      <a href="/?tab=library" class="{'active' if tab=='library' else ''}">{t('nav_library', lang)} ({len(sorted_shows)})</a>
      <a href="/?tab=settings" class="{'active' if tab=='settings' else ''}">{t('nav_settings', lang)}</a>
    </div>
    <div class="lang-switch">
      <a href="/set-language/en?tab={tab}" class="{'current' if lang=='en' else ''}">EN</a>
      <a href="/set-language/de?tab={tab}" class="{'current' if lang=='de' else ''}">DE</a>
    </div>
  </div>

  <div id="progressBox" class="progress-wrap">
    <div style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
      <div id="progressText">{t('progress_working', lang)}</div>
      <form id="cancelForm" method="post" action="/api/cancel?tab={tab}" style="margin:0;">
        <button type="submit" class="btn-danger-sm" style="padding:4px 10px; font-weight:600;">{t('btn_cancel', lang)}</button>
      </form>
    </div>
    <div class="bar-bg"><div id="progressFill" class="bar-fill"></div></div>
  </div>

  {f'''
  <div class="card" style="margin-bottom:14px;">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
      <strong>{t('catalog_heading', lang)}</strong>
      <form method="post" action="/catalog/sync">
        <button type="submit" class="btn-sync">{t('btn_sync_now', lang)}</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div style="display:flex; gap:14px; align-items:center; flex-wrap:wrap;">
          <label class="chk">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> {t('chk_active', lang)}
          </label>
          <label class="chk">
            <input type="checkbox" name="catalog_auto_sync" {'checked' if cfg.get('catalog_auto_sync', True) else ''}> {t('chk_auto_sync', lang)}
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.85rem;">{t('label_import_type', lang)}
            <select name="catalog_mode">
              <option value="strm" {'selected' if current_cat_mode=='strm' else ''}>{t('opt_strm', lang)}</option>
              <option value="mp4" {'selected' if current_cat_mode=='mp4' else ''}>{t('opt_mp4', lang)}</option>
            </select>
          </label>
          <label style="font-size:0.85rem;">{t('label_max_episodes', lang)}
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:55px;">
          </label>
          <button type="submit" class="btn">{t('btn_save', lang)}</button>
        </div>
      </div>
    </div>

    <div class="card" style="padding:4px 0; margin-bottom:16px;">
      {catalog_cards_html}
    </div>
    <div style="text-align:right; margin-bottom:20px;">
      <button type="submit" class="btn">{t('btn_save_selection', lang)}</button>
    </div>
  </form>

  <h4 style="margin:18px 0 8px 0;">{t('custom_shows_heading', lang)}</h4>
  <div class="card">
    <form method="post" action="/catalog/add-custom" class="inline-form" style="margin-bottom:10px;">
      <input type="text" name="show_title" placeholder="{t('placeholder_show_title', lang)}" style="min-width:240px;" required>
      <select name="category">
        <option value="Serien">{t('folder_prefix', lang)} {t('cat_krimi', lang)} (Serien)</option>
        <option value="Filme">{t('folder_prefix', lang)} {t('cat_filme', lang)} (Filme)</option>
        <option value="Kochen-Ernaehrung">{t('folder_prefix', lang)} {t('cat_kochen', lang)}</option>
        <option value="Verbraucher">{t('folder_prefix', lang)} {t('cat_verbraucher', lang)}</option>
        <option value="Dokus">{t('folder_prefix', lang)} {t('cat_doku', lang)}</option>
        <option value="Wissen">{t('folder_prefix', lang)} {t('cat_wissen', lang)}</option>
        <option value="Reise-Heimat">{t('folder_prefix', lang)} {t('cat_reise', lang)}</option>
        <option value="Gesundheit">{t('folder_prefix', lang)} {t('cat_gesundheit', lang)}</option>
        <option value="Satire-Talk">{t('folder_prefix', lang)} {t('cat_satire', lang)}</option>
        <option value="Reportagen">{t('folder_prefix', lang)} {t('cat_reportage', lang)}</option>
        <option value="Kultur">{t('folder_prefix', lang)} {t('cat_kultur', lang)}</option>
        <option value="Kinder">{t('folder_prefix', lang)} {t('cat_kinder', lang)}</option>
        <option value="Sport">{t('folder_prefix', lang)} {t('cat_sport', lang)}</option>
      </select>
      <label class="chk"><input type="checkbox" name="is_movie"> {t('chk_is_movie', lang)}</label>
      <button type="submit" class="btn">{t('btn_add', lang)}</button>
    </form>
    {f"""
    <table>
      <thead><tr><th>{t('th_title', lang)}</th><th>{t('th_folder', lang)}</th><th style="text-align:right;">{t('th_action', lang)}</th></tr></thead>
      <tbody>{custom_shows_rows}</tbody>
    </table>
    """ if custom_shows else f"<span class='muted'>{t('no_custom_shows', lang)}</span>"}
  </div>
  ''' if tab == 'catalog' else ''}
  {f'''
  <div class="card" style="margin-bottom:14px;">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
      <div>
        <strong>Pluto TV Catalog & Live TV Tuner</strong>
        <div class="muted" style="font-size:0.85rem;">Curated FAST channels. In Jellyfin für verzögerungsfreien Live-Start: <strong>Dashboard ➔ Live TV ➔ M3U Tuner</strong> mit URL: <code style="background:#222630; padding:2px 6px; border-radius:4px; color:#93c5fd;">{cfg.get('base_url','http://192.168.178.200:8082').rstrip('/')}/pluto.m3u</code></div>
      </div>
      <form method="post" action="/catalog/sync?provider=pluto&tab=pluto">
        <button type="submit" class="btn-sync">{t('btn_sync_now', lang)}</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <input type="hidden" name="provider" value="pluto">
    <input type="hidden" name="tab" value="pluto">
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div style="display:flex; gap:14px; align-items:center; flex-wrap:wrap;">
          <label class="chk">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> {t('chk_active', lang)}
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.85rem;">{t('label_import_type', lang)}
            <select name="catalog_mode">
              <option value="strm" {'selected' if current_cat_mode=='strm' else ''}>{t('opt_strm', lang)}</option>
              <option value="mp4" {'selected' if current_cat_mode=='mp4' else ''}>{t('opt_mp4', lang)}</option>
            </select>
          </label>
          <label style="font-size:0.85rem;">{t('label_max_episodes', lang)}
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:55px;">
          </label>
          <button type="submit" class="btn">{t('btn_save', lang)}</button>
        </div>
      </div>
    </div>

    <div class="card" style="padding:4px 0; margin-bottom:16px;">
      {pluto_cards_html}
    </div>
    <div style="text-align:right; margin-bottom:20px;">
      <button type="submit" class="btn">{t('btn_save_selection', lang)}</button>
    </div>
  </form>
  ''' if tab == 'pluto' else ''}

  {f'''
  <div class="card" style="margin-bottom:14px;">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
      <div>
        <strong>Internet Archive Catalog</strong>
        <div class="muted" style="font-size:0.85rem;">Public domain feature films, vintage cinema & historical archives (stored in /media/Archive/).</div>
      </div>
      <form method="post" action="/catalog/sync?provider=archive&tab=archive">
        <button type="submit" class="btn-sync">{t('btn_sync_now', lang)}</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <input type="hidden" name="provider" value="archive">
    <input type="hidden" name="tab" value="archive">
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div style="display:flex; gap:14px; align-items:center; flex-wrap:wrap;">
          <label class="chk">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> {t('chk_active', lang)}
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.85rem;">{t('label_import_type', lang)}
            <select name="catalog_mode">
              <option value="strm" {'selected' if current_cat_mode=='strm' else ''}>{t('opt_strm', lang)}</option>
              <option value="mp4" {'selected' if current_cat_mode=='mp4' else ''}>{t('opt_mp4', lang)}</option>
            </select>
          </label>
          <label style="font-size:0.85rem;">{t('label_max_episodes', lang)}
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:55px;">
          </label>
          <button type="submit" class="btn">{t('btn_save', lang)}</button>
        </div>
      </div>
    </div>

    <div class="card" style="padding:4px 0; margin-bottom:16px;">
      {archive_cards_html}
    </div>
    <div style="text-align:right; margin-bottom:20px;">
      <button type="submit" class="btn">{t('btn_save_selection', lang)}</button>
    </div>
  </form>
  ''' if tab == 'archive' else ''}

  {f'''
  <div class="card" style="margin-bottom:14px;">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
      <div>
        <strong>Free Legal Movies Catalog</strong>
        <div class="muted" style="font-size:0.85rem;">Licensed full-length feature films for your local library (stored in /media/FreeMovies/).</div>
      </div>
      <form method="post" action="/catalog/sync?provider=freemovies&tab=freemovies">
        <button type="submit" class="btn-sync">{t('btn_sync_now', lang)}</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <input type="hidden" name="provider" value="freemovies">
    <input type="hidden" name="tab" value="freemovies">
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div style="display:flex; gap:14px; align-items:center; flex-wrap:wrap;">
          <label class="chk">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> {t('chk_active', lang)}
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.85rem;">{t('label_import_type', lang)}
            <select name="catalog_mode">
              <option value="strm" {'selected' if current_cat_mode=='strm' else ''}>{t('opt_strm', lang)}</option>
              <option value="mp4" {'selected' if current_cat_mode=='mp4' else ''}>{t('opt_mp4', lang)}</option>
            </select>
          </label>
          <label style="font-size:0.85rem;">{t('label_max_episodes', lang)}
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:55px;">
          </label>
          <button type="submit" class="btn">{t('btn_save', lang)}</button>
        </div>
      </div>
    </div>

    <div class="card" style="padding:4px 0; margin-bottom:16px;">
      {freemovies_cards_html}
    </div>
    <div style="text-align:right; margin-bottom:20px;">
      <button type="submit" class="btn">{t('btn_save_selection', lang)}</button>
    </div>
  </form>
  ''' if tab == 'freemovies' else ''}

  {f'''
  <div class="card" style="margin-bottom:14px;">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
      <div>
        <strong>Red Bull TV Catalog</strong>
        <div class="muted" style="font-size:0.85rem;">Extreme sports, outdoor adventures, nature & culture documentaries (stored in /media/RedBullTV/).</div>
      </div>
      <form method="post" action="/catalog/sync?provider=redbull&tab=redbull">
        <button type="submit" class="btn-sync">{t('btn_sync_now', lang)}</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <input type="hidden" name="provider" value="redbull">
    <input type="hidden" name="tab" value="redbull">
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div style="display:flex; gap:14px; align-items:center; flex-wrap:wrap;">
          <label class="chk">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> {t('chk_active', lang)}
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.85rem;">{t('label_import_type', lang)}
            <select name="catalog_mode">
              <option value="strm" {'selected' if current_cat_mode=='strm' else ''}>{t('opt_strm', lang)}</option>
              <option value="mp4" {'selected' if current_cat_mode=='mp4' else ''}>{t('opt_mp4', lang)}</option>
            </select>
          </label>
          <label style="font-size:0.85rem;">{t('label_max_episodes', lang)}
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:55px;">
          </label>
          <button type="submit" class="btn">{t('btn_save', lang)}</button>
        </div>
      </div>
    </div>

    <div class="card" style="padding:4px 0; margin-bottom:16px;">
      {redbull_cards_html}
    </div>
    <div style="text-align:right; margin-bottom:20px;">
      <button type="submit" class="btn">{t('btn_save_selection', lang)}</button>
    </div>
  </form>
  ''' if tab == 'redbull' else ''}


  {f'''
  <form method="get" action="/" class="inline-form" style="margin-bottom:14px;">
    <input type="hidden" name="tab" value="search">
    <input type="text" name="q" value="{html.escape(q)}" placeholder="{t('search_placeholder', lang)}" style="min-width:280px;" required>
    <input type="text" name="channel" value="{html.escape(channel)}" placeholder="{t('channel_placeholder', lang)}">
    <button type="submit" class="btn">{t('btn_search', lang)}</button>
  </form>
  {search_html}
  ''' if tab == 'search' else ''}

  {f'''
  <div class="card">
    <form method="post" action="/import/url" class="form-grid">
      <label>{t('label_url', lang)}
        <input type="url" name="url" placeholder="https://..." required>
      </label>
      <label>{t('th_folder', lang)}
        <select name="category">
          <option value="Serien">{t('cat_krimi', lang)} (Serien)</option>
          <option value="Filme">{t('cat_filme', lang)} (Filme)</option>
          <option value="Kochen-Ernaehrung">{t('cat_kochen', lang)}</option>
          <option value="Verbraucher">{t('cat_verbraucher', lang)}</option>
          <option value="Dokus">{t('cat_doku', lang)}</option>
          <option value="Wissen">{t('cat_wissen', lang)}</option>
          <option value="Reise-Heimat">{t('cat_reise', lang)}</option>
          <option value="Gesundheit">{t('cat_gesundheit', lang)}</option>
          <option value="Satire-Talk">{t('cat_satire', lang)}</option>
          <option value="Reportagen">{t('cat_reportage', lang)}</option>
          <option value="Kultur">{t('cat_kultur', lang)}</option>
          <option value="Kinder">{t('cat_kinder', lang)}</option>
          <option value="Sport">{t('cat_sport', lang)}</option>
          <option value="Eigene">{t('cat_eigene', lang)}</option>
        </select>
      </label>
      <label>{t('label_custom_title', lang)}
        <input type="text" name="show_name" placeholder="{t('placeholder_auto', lang)}">
      </label>
      <label>{t('th_mode', lang)}
        <select name="mode">
          <option value="strm">{t('opt_strm', lang)}</option>
          <option value="mp4">{t('opt_mp4', lang)}</option>
        </select>
      </label>
      <button type="submit" class="btn">{t('btn_import', lang)}</button>
    </form>
  </div>
  ''' if tab == 'url' else ''}

  {f'''
  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px; background:#14171e; border:1px solid #222630; border-radius:6px; padding:10px 14px;">
    <div style="display:flex; gap:14px; flex-wrap:wrap; align-items:center; font-size:0.88rem;">
      <span><strong>{len(sorted_shows)}</strong> {t('summary_shows_movies', lang)}</span>
      <span><strong>{len(entries)}</strong> {t('summary_entries', lang)} ({count_strm} STRM / {count_mp4} MP4)</span>
      <span><strong>{len(subs)}</strong> {t('summary_subs', lang)}</span>
    </div>
    <form method="post" action="/api/refresh-jellyfin" class="inline-form">
      <button type="submit" class="btn-sm">{t('btn_jf_sync', lang)}</button>
    </form>
  </div>

  {f"""
  <h4 style="margin:16px 0 8px 0;">{t('heading_subs', lang)} ({len(subs)})</h4>
  <table style="margin-bottom:18px;">
    <thead><tr><th>{t('th_title', lang)}</th><th>{t('th_folder', lang)}</th><th>{t('th_type', lang)}</th><th style="text-align:right;">{t('th_action', lang)}</th></tr></thead>
    <tbody>{sub_rows}</tbody>
  </table>
  """ if subs else ""}

  <h4 style="margin:16px 0 8px 0;">{t('heading_library', lang)}</h4>
  {shows_cards_html or f'<div class="card"><span class="muted">{t("no_entries_yet", lang)}</span></div>'}
  ''' if tab == 'library' else ''}

  {f'''
  <form method="post" action="/settings" class="form-grid">
    <label>{t('setting_language', lang)}
      <select name="language">
        <option value="en" {'selected' if lang=='en' else ''}>English (Default)</option>
        <option value="de" {'selected' if lang=='de' else ''}>Deutsch (German)</option>
      </select>
    </label>
    <label>{t('setting_media_root', lang)}
      <input type="text" name="media_root" value="{html.escape(cfg['media_root'])}">
    </label>
    <label>{t('setting_base_url', lang)}
      <input type="text" name="base_url" value="{html.escape(cfg['base_url'])}">
    </label>
    <label>{t('setting_jf_url', lang)}
      <input type="text" name="jellyfin_url" value="{html.escape(cfg['jellyfin_url'])}">
    </label>
    <label>{t('setting_jf_api', lang)}
      <input type="text" name="jellyfin_api_key" value="{html.escape(cfg['jellyfin_api_key'])}">
    </label>
    <label>{t('setting_default_mode', lang)}
      <select name="default_mode">
        <option value="strm" {'selected' if cfg['default_mode']=='strm' else ''}>{t('opt_strm', lang)}</option>
        <option value="mp4" {'selected' if cfg['default_mode']=='mp4' else ''}>{t('opt_mp4', lang)}</option>
      </select>
    </label>
    <label>{t('setting_catalog_mode', lang)}
      <select name="catalog_mode">
        <option value="strm" {'selected' if cfg.get('catalog_mode','strm')=='strm' else ''}>{t('opt_strm', lang)}</option>
        <option value="mp4" {'selected' if cfg.get('catalog_mode','strm')=='mp4' else ''}>{t('opt_mp4', lang)}</option>
      </select>
    </label>
    <label>{t('setting_interval', lang)}
      <input type="number" name="sync_interval_hours" value="{cfg['sync_interval_hours']}" min="1">
    </label>
    <label class="chk"><input type="checkbox" name="use_proxy_in_strm" {'checked' if cfg.get('use_proxy_in_strm') else ''}> {t('setting_proxy', lang)}</label>
    <label class="chk"><input type="checkbox" name="auto_cleanup_expired" {'checked' if cfg.get('auto_cleanup_expired') else ''}> {t('setting_cleanup', lang)}</label>
    <div class="inline-form" style="margin-top:8px;">
      <button type="submit" class="btn">{t('btn_save', lang)}</button>
      <button type="button" class="btn-sm" onclick="testJF()">{t('btn_test_jf', lang)}</button>
      <span id="jfResult" class="muted"></span>
    </div>
  </form>
  ''' if tab == 'settings' else ''}

<script>
async function pollProgress() {{
  try {{
    const r = await fetch('/api/progress');
    const d = await r.json();
    const box = document.getElementById('progressBox');
    const cancelForm = document.getElementById('cancelForm');
    if (d.active) {{
      box.style.display = 'block';
      if (cancelForm) cancelForm.style.display = 'block';
      document.getElementById('progressText').innerText = d.current + ' (' + d.percent + '%)';
      document.getElementById('progressFill').style.width = d.percent + '%';
    }} else if (d.last_msg) {{
      box.style.display = 'block';
      if (cancelForm) cancelForm.style.display = 'none';
      document.getElementById('progressText').innerText = d.last_msg;
      document.getElementById('progressFill').style.width = '100%';
    }} else {{
      box.style.display = 'none';
    }}
  }} catch (e) {{}}
}}
setInterval(pollProgress, 2000);
pollProgress();

async function testJF() {{
  const el = document.getElementById('jfResult');
  el.innerText = 'Testing...';
  const r = await fetch('/api/test-jellyfin');
  const d = await r.json();
  el.innerText = d.msg;
}}
</script>
</body>
</html>
"""
