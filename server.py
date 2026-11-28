import os
import re
import json
import time
import html
import shutil
import threading
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional
from xml.sax.saxutils import escape as xml_escape

import requests
from fastapi import FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

app = FastAPI(title="Mediathek-STRM")

DATA_DIR = Path("/data")
DATA_DIR.mkdir(parents=True, exist_ok=True)
CONFIG_FILE = DATA_DIR / "config.json"
STATE_FILE = DATA_DIR / "state.json"

MVW_API_URL = "https://mediathekviewweb.de/api/query"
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

# 15 fein aufgedröselte Rubriken für Mediatheken & Jellyfin
CATALOG_PRESETS = {
    "filme": {
        "title": "Spielfilme",
        "category": "Filme",
        "is_movie": True,
        "shows": [
            {"title": "Filme im Ersten", "channel": "ARD"},
            {"title": "Der Fernsehfilm der Woche", "channel": "ZDF"},
            {"title": "Arte Kino", "channel": "ARTE.DE"},
            {"title": "Spielfilm", "channel": "3sat"},
            {"title": "Sommerkino im Ersten", "channel": "ARD"}
        ]
    },
    "krimi": {
        "title": "Krimi & Spannung",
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
        "title": "Kochen, Genuss & Besseresser",
        "category": "Kochen-Ernaehrung",
        "is_movie": False,
        "shows": [
            {"title": "ZDFbesseresser", "channel": "ZDF"},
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
        "title": "Verbraucher, Finanzen & Tests",
        "category": "Verbraucher",
        "is_movie": False,
        "shows": [
            {"title": "WISO", "channel": "ZDF"},
            {"title": "Markt", "channel": "NDR"},
            {"title": "Markt", "channel": "WDR"},
            {"title": "Marktcheck", "channel": "SWR"},
            {"title": "Plusminus", "channel": "ARD"},
            {"title": "Servicezeit", "channel": "WDR"},
            {"title": "Supermarkt-Check", "channel": "SWR"},
            {"title": "Vorsicht, Falle!", "channel": "ZDF"}
        ]
    },
    "doku": {
        "title": "Dokus & Geschichte",
        "category": "Dokus",
        "is_movie": False,
        "shows": [
            {"title": "Terra X", "channel": "ZDF"},
            {"title": "Terra X History", "channel": "ZDF"},
            {"title": "ZDFinfo Doku", "channel": "ZDF"},
            {"title": "Feuer & Flamme", "channel": "WDR"},
            {"title": "Die großen Kriminalfälle", "channel": "ARD"},
            {"title": "ZDFinfo", "channel": "ZDF"}
        ]
    },
    "wissen": {
        "title": "Wissenschaft & Technik",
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
        "title": "Natur, Tiere & Umwelt",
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
        "title": "Reise, Heimat & Eisenbahn",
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
        "title": "Gesundheit & Medizin",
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
        "title": "Satire & Comedy",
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
        "title": "Talkshows & Diskurs",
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
        "title": "Reportagen & Investigativ",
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
        "title": "Kultur, Musik & Konzerte",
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
        "title": "Kinder & Familie",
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
        "title": "Sport & Sportschau",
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

DEFAULT_CONFIG = {
    "media_root": "/media",
    "base_url": "http://DEINE_OMV_IP:8082",
    "jellyfin_url": "http://DEINE_OMV_IP:8096",
    "jellyfin_api_key": "",
    "default_mode": "strm",
    "catalog_mode": "strm",
    "use_proxy_in_strm": True,
    "auto_cleanup_expired": True,
    "sync_interval_hours": 12,
    "catalog_enabled": True,
    "catalog_active_presets": ["filme", "krimi", "kochen", "doku", "satire"],
    "catalog_custom_shows": [],
    "catalog_max_episodes_per_show": 10,
    "catalog_auto_sync": True
}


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


def clean_title(title: str) -> str:
    t = re.sub(r'[\(\[\{]\s*(?:hörfassung|audiodeskription|ad|dgs|gebärdensprache|barrierefrei|untertitel|ov|omdu)\s*[\)\]\}]', '', title or '', flags=re.IGNORECASE)
    t = re.sub(r'\s+', ' ', t).strip(' -:')
    return t or (title or 'Unbenannt')


def is_accessibility_version(item: dict) -> bool:
    t = (item.get("title") or "") + " " + (item.get("description") or "")
    return bool(re.search(r'hörfassung|audiodeskription|gebärdensprache|\bdgs\b', t, re.IGNORECASE))


def load_config() -> dict:
    cfg = DEFAULT_CONFIG.copy()
    if CONFIG_FILE.exists():
        try:
            cfg.update(json.loads(CONFIG_FILE.read_text(encoding="utf-8")))
        except Exception:
            pass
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
        s_title = ent.get("show") or "Unbekannt"
        e_title = clean_title(ent.get("title") or "")
        key = (s_title.lower(), e_title.lower())

        if key not in cleaned_entries:
            cleaned_entries[key] = (eid, ent)
        else:
            prev_eid, prev_ent = cleaned_entries[key]
            if ent.get("mode") == "mp4" and prev_ent.get("mode") != "mp4":
                try:
                    Path(prev_ent["file_path"]).unlink(missing_ok=True)
                except Exception:
                    pass
                cleaned_entries[key] = (eid, ent)
                changed = True
            else:
                try:
                    Path(ent["file_path"]).unlink(missing_ok=True)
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


def pick_best_mvw_url(item: dict) -> str:
    return item.get("url_video_hd") or item.get("url_video") or item.get("url_video_low") or ""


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
    is_movie: bool = False
):
    cfg = load_config()
    state = load_state()
    media_root = Path(cfg.get("media_root", "/media"))

    target_category_dir = media_root / sanitize_filename(category or "Serien")
    target_category_dir.mkdir(parents=True, exist_ok=True)

    sorted_items = sorted(
        items,
        key=lambda x: (is_accessibility_version(x), -(x.get("timestamp") or 0))
    )

    deduped_items = []
    seen_keys = set()
    for it in sorted_items:
        c_title = clean_title(it.get("title") or "")
        key = c_title.lower()
        if key not in seen_keys:
            seen_keys.add(key)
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
                    progress_state["last_msg"] = "Vorgang abgebrochen."
                    break

                raw_title = it.get("title") or show_title
                movie_title = clean_title(raw_title)
                stream_url = pick_best_mvw_url(it)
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
                    if cfg.get("use_proxy_in_strm", True):
                        proxy_url = f"{cfg.get('base_url', '').rstrip('/')}/play/{entry_id}"
                        strm_file.write_text(proxy_url + "\n", encoding="utf-8")
                    else:
                        strm_file.write_text(stream_url + "\n", encoding="utf-8")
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
                    "source": "mediathek",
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
            folder_name = sanitize_filename(f"{show_title} ({channel})" if channel else show_title)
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
                    progress_state["last_msg"] = "Vorgang abgebrochen."
                    break

                raw_ep_title = it.get("title") or f"Folge {idx}"
                ep_title = clean_title(raw_ep_title)
                stream_url = pick_best_mvw_url(it)
                if not stream_url:
                    continue

                safe_ep = sanitize_filename(ep_title, max_len=80)
                base_name = f"{sanitize_filename(show_title, max_len=50)} - {safe_ep}"
                base_path = season_dir / base_name

                entry_id = make_entry_id(f"mvw_{sanitize_filename(show_title)}_{safe_ep}")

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
                    if cfg.get("use_proxy_in_strm", True):
                        proxy_url = f"{cfg.get('base_url', '').rstrip('/')}/play/{entry_id}"
                        strm_file.write_text(proxy_url + "\n", encoding="utf-8")
                    else:
                        strm_file.write_text(stream_url + "\n", encoding="utf-8")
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
                    "source": "mediathek",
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
            progress_state["last_msg"] = f"Fertig: {show_title} ({len(deduped_items)} Einträge)"
    finally:
        progress_state["active"] = False


def import_custom_url(url: str, custom_show_name: str, mode: str, category: str = "Eigene"):
    cfg = load_config()
    state = load_state()
    media_root = Path(cfg.get("media_root", "/media"))

    target_category_dir = media_root / sanitize_filename(category or "Eigene")
    target_category_dir.mkdir(parents=True, exist_ok=True)

    progress_state.update({
        "active": True,
        "percent": 0,
        "done": 0,
        "total": 1,
        "current": "Metadaten laden...",
        "last_msg": ""
    })

    try:
        cmd_meta = ["yt-dlp", "-J", "--flat-playlist", url]
        res = run_tracked_cmd(cmd_meta, timeout=40)
        if res.returncode != 0:
            raise ValueError(f"yt-dlp Fehler: {res.stderr[:200]}")

        meta = json.loads(res.stdout)
        is_playlist = "entries" in meta and bool(meta["entries"])
        raw_items = meta["entries"] if is_playlist else [meta]

        detected_title = custom_show_name.strip() or meta.get("title") or "Eigener Import"
        folder_name = sanitize_filename(detected_title)
        show_dir = target_category_dir / folder_name
        season_dir = show_dir / "Season 01"
        season_dir.mkdir(parents=True, exist_ok=True)

        write_tvshow_nfo(show_dir, title=detected_title, studio=meta.get("extractor_key") or "Web", plot=meta.get("description", ""))

        progress_state["total"] = len(raw_items)

        for idx, it in enumerate(raw_items, start=1):
            if cancel_requested.is_set():
                progress_state["last_msg"] = "Vorgang abgebrochen."
                break

            ep_title = clean_title(it.get("title") or f"Folge {idx}")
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
                proxy_url = f"{cfg.get('base_url', '').rstrip('/')}/play/{entry_id}"
                strm_file.write_text(proxy_url + "\n", encoding="utf-8")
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
                "source": "custom_url",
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
            progress_state["last_msg"] = f"Fertig: {detected_title} ({len(raw_items)} Folgen)"
    except Exception as e:
        progress_state["last_msg"] = f"Fehler beim Import: {e}"
    finally:
        progress_state["active"] = False


def resolve_stream_url(entry: dict) -> Optional[str]:
    now = time.time()
    entry_id = entry["id"]

    cached = stream_cache.get(entry_id)
    if cached and cached.get("expires", 0) > now:
        return cached["url"]

    direct = entry.get("direct_url")
    if direct and direct.startswith("http"):
        try:
            head = requests.head(direct, timeout=5, allow_redirects=True, headers={"User-Agent": USER_AGENT})
            if head.status_code in (200, 302, 206):
                stream_cache[entry_id] = {"url": direct, "expires": now + 7200}
                return direct
        except Exception:
            pass

    page = entry.get("page_url")
    if not page:
        return direct or None

    try:
        cmd = ["yt-dlp", "-g", "-f", "best[ext=mp4]/best", page]
        res = run_tracked_cmd(cmd, timeout=20)
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip().startswith("http")]
        if lines:
            stream_cache[entry_id] = {"url": lines[0], "expires": now + 1800}
            return lines[0]
    except Exception as e:
        print(f"[Resolve] {entry_id}: {e}")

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
    state = load_state()

    to_download = [
        eid for eid, ent in state.get("entries", {}).items()
        if ent.get("show") == show_name and ent.get("mode") != "mp4"
    ]

    if not to_download:
        progress_state["last_msg"] = f"Alle Folgen von '{show_name}' sind bereits als MP4 geladen."
        return

    progress_state.update({
        "active": True,
        "percent": 0,
        "current": f"Staffel-Download: {show_name} (0/{len(to_download)})",
        "done": 0,
        "total": len(to_download),
        "last_msg": ""
    })

    downloaded = 0
    try:
        for idx, eid in enumerate(to_download, start=1):
            if cancel_requested.is_set():
                progress_state["last_msg"] = f"Download von '{show_name}' abgebrochen."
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
            if sub.get("show") == show_name:
                sub["mode"] = "mp4"
        save_state(st)

        trigger_jellyfin_refresh(cfg)
        if not cancel_requested.is_set():
            progress_state["last_msg"] = f"Staffel-Download fertig: {show_name} ({downloaded}/{len(to_download)} Folgen gespeichert)"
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


def run_catalog_sync():
    cancel_requested.clear()
    cfg = load_config()
    if not cfg.get("catalog_enabled", True):
        return

    active_presets = cfg.get("catalog_active_presets", ["filme", "krimi", "kochen", "doku", "satire"])
    custom_shows = cfg.get("catalog_custom_shows", [])
    max_eps = max(1, int(cfg.get("catalog_max_episodes_per_show", 10)))
    cat_mode = cfg.get("catalog_mode", "strm")

    tasks = []
    for p_key in active_presets:
        if p_key in CATALOG_PRESETS:
            p_data = CATALOG_PRESETS[p_key]
            for s in p_data["shows"]:
                tasks.append({
                    "title": s["title"],
                    "channel": s.get("channel", ""),
                    "category": p_data["category"],
                    "is_movie": p_data.get("is_movie", False)
                })

    for cs in custom_shows:
        if isinstance(cs, str) and cs.strip():
            tasks.append({"title": cs.strip(), "channel": "", "category": "Serien", "is_movie": False})
        elif isinstance(cs, dict) and cs.get("title"):
            tasks.append({
                "title": cs["title"],
                "channel": cs.get("channel", ""),
                "category": cs.get("category", "Serien"),
                "is_movie": cs.get("is_movie", False)
            })

    seen = set()
    unique_tasks = []
    for t in tasks:
        k = (t["title"].lower(), t.get("channel", "").lower())
        if k not in seen:
            seen.add(k)
            unique_tasks.append(t)

    progress_state.update({
        "active": True,
        "percent": 0,
        "current": f"Katalog-Sync ({len(unique_tasks)} Rubriken)...",
        "done": 0,
        "total": len(unique_tasks),
        "last_msg": ""
    })

    try:
        for idx, task in enumerate(unique_tasks, start=1):
            if cancel_requested.is_set():
                progress_state["last_msg"] = "Katalog-Sync abgebrochen."
                break

            s_title = task["title"]
            s_chan = task.get("channel", "")
            s_cat = task.get("category", "Serien")
            s_mov = task.get("is_movie", False)

            progress_state["current"] = f"{s_title} ({idx}/{len(unique_tasks)})"
            try:
                results = query_mediathek(s_title, channel=s_chan, size=max_eps * 3)
                exact = [r for r in results if r.get("topic", "").strip().lower() == s_title.strip().lower()]
                if not exact:
                    exact = results[:max_eps]
                if exact:
                    import_mediathek_items(
                        s_title,
                        s_chan,
                        exact,
                        mode=cat_mode,
                        subscribe=True,
                        category=s_cat,
                        is_movie=s_mov
                    )
            except Exception as e:
                print(f"[Katalog-Sync Fehler] {s_title}: {e}")

            progress_state["done"] = idx
            progress_state["percent"] = int((idx / max(1, len(unique_tasks))) * 100)

        trigger_jellyfin_refresh(cfg)
        if not cancel_requested.is_set():
            progress_state["last_msg"] = f"Katalog fertig: {len(unique_tasks)} Rubriken aktualisiert ({cat_mode.upper()})"
    finally:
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


@app.get("/play/{entry_id}")
def play_proxy(entry_id: str):
    state = load_state()
    entry = state["entries"].get(entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Eintrag nicht gefunden")
    url = resolve_stream_url(entry)
    if not url:
        raise HTTPException(status_code=502, detail="Stream nicht verfügbar")
    return RedirectResponse(url=url, status_code=302)


@app.get("/api/progress")
def get_progress():
    return JSONResponse(progress_state)


@app.post("/api/cancel")
def cancel_current_operation():
    cancel_requested.set()
    with procs_lock:
        for p in list(active_procs):
            try:
                p.terminate()
            except Exception:
                pass
    progress_state["active"] = False
    progress_state["last_msg"] = "Vorgang abgebrochen."
    return RedirectResponse("/?tab=library", status_code=303)


@app.get("/api/test-jellyfin")
def api_test_jellyfin():
    cfg = load_config()
    try:
        r = jellyfin_request("GET", "/System/Info", cfg)
        r.raise_for_status()
        info = r.json()
        return {"ok": True, "msg": f"Verbunden mit {info.get('ServerName')} (v{info.get('Version')})"}
    except Exception as e:
        return {"ok": False, "msg": str(e)}


@app.post("/catalog/sync")
def route_catalog_sync():
    threading.Thread(target=run_catalog_sync, daemon=True).start()
    return RedirectResponse("/?tab=catalog", status_code=303)


@app.post("/catalog/config")
def route_catalog_config(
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
    cfg["catalog_active_presets"] = active_presets
    save_config(cfg)
    return RedirectResponse("/?tab=catalog", status_code=303)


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
        progress_state.update({"active": True, "percent": 20, "current": f"MP4-Download: {entry['title']}", "done": 0, "total": 1})
        try:
            ok = download_single_entry_mp4(entry)
            if ok and not cancel_requested.is_set():
                st = load_state()
                st["entries"][entry_id]["mode"] = "mp4"
                st["entries"][entry_id]["file_path"] = str(Path(entry["base_path"]).with_suffix(".mp4"))
                save_state(st)
                trigger_jellyfin_refresh(cfg)
                progress_state["last_msg"] = f"Gespeichert: {entry['title']}"
            elif cancel_requested.is_set():
                progress_state["last_msg"] = "Download abgebrochen."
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

    for eid, entry in list(state.get("entries", {}).items()):
        if (entry.get("show") or "").strip().lower() == show_name.strip().lower():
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
        if (sub.get("show") or "").strip().lower() == show_name.strip().lower():
            del state["subscriptions"][sub_id]

    media_root = Path(cfg.get("media_root", "/media"))
    safe_show = sanitize_filename(show_name)
    if (media_root / safe_show).exists():
        shutil.rmtree(media_root / safe_show, ignore_errors=True)
    if media_root.exists():
        for cat_dir in media_root.iterdir():
            if cat_dir.is_dir():
                target_show_dir = cat_dir / safe_show
                if target_show_dir.exists():
                    shutil.rmtree(target_show_dir, ignore_errors=True)

    save_state(state)
    trigger_jellyfin_refresh(cfg)
    progress_state["last_msg"] = f"Gelöscht: {show_name} ({removed_count} Einträge)"
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/sub/delete/{sub_id}")
def delete_sub(sub_id: str):
    state = load_state()
    state.get("subscriptions", {}).pop(sub_id, None)
    save_state(state)
    return RedirectResponse("/?tab=library", status_code=303)


@app.get("/", response_class=HTMLResponse)
def index(tab: str = "catalog", q: str = "", channel: str = ""):
    cfg = load_config()
    state = load_state()
    entries = list(state.get("entries", {}).values())
    subs = list(state.get("subscriptions", {}).values())

    shows_map: Dict[str, dict] = {}
    for e in entries:
        s_title = e.get("show") or "Unbekannt"
        if s_title not in shows_map:
            shows_map[s_title] = {
                "title": s_title,
                "channel": e.get("channel") or "Mediathek",
                "category": e.get("category") or "Serien",
                "episodes": [],
                "latest_added": e.get("added_at") or 0,
                "has_mp4": False,
                "has_strm": False
            }
        shows_map[s_title]["episodes"].append(e)
        if (e.get("added_at") or 0) > shows_map[s_title]["latest_added"]:
            shows_map[s_title]["latest_added"] = e.get("added_at") or 0
        if e.get("mode") == "mp4":
            shows_map[s_title]["has_mp4"] = True
        else:
            shows_map[s_title]["has_strm"] = True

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
        catalog_cards_html += f"""
        <div class="preset-row">
            <label class="preset-label">
                <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''}>
                <strong>{html.escape(p_info['title'])}</strong>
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
                    <button type="submit" class="btn-danger-sm">Löschen</button>
                </form>
            </td>
        </tr>"""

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
                search_html = "<p class='muted'>Keine Treffer gefunden.</p>"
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
                                <span class="badge ok">{len(eps)} Einträge</span>
                            </div>
                            <form method="post" action="/import/show" class="inline-form">
                                <input type="hidden" name="show_title" value="{html.escape(topic)}">
                                <input type="hidden" name="channel" value="{html.escape(ch)}">
                                <select name="category">
                                    <option value="Serien">Ordner: Serien</option>
                                    <option value="Filme">Ordner: Filme</option>
                                    <option value="Kochen-Ernaehrung">Ordner: Kochen & Ernährung</option>
                                    <option value="Verbraucher">Ordner: Verbraucher</option>
                                    <option value="Dokus">Ordner: Dokus</option>
                                    <option value="Wissen">Ordner: Wissen</option>
                                    <option value="Reise-Heimat">Ordner: Reise & Heimat</option>
                                    <option value="Gesundheit">Ordner: Gesundheit</option>
                                    <option value="Satire-Talk">Ordner: Satire-Talk</option>
                                    <option value="Reportagen">Ordner: Reportagen</option>
                                    <option value="Kultur">Ordner: Kultur</option>
                                    <option value="Kinder">Ordner: Kinder</option>
                                    <option value="Sport">Ordner: Sport</option>
                                </select>
                                <select name="mode">
                                    <option value="strm" {'selected' if cfg['default_mode']=='strm' else ''}>STRM (0 MB)</option>
                                    <option value="mp4" {'selected' if cfg['default_mode']=='mp4' else ''}>MP4 Download</option>
                                </select>
                                <label class="chk"><input type="checkbox" name="is_movie"> Film</label>
                                <label class="chk"><input type="checkbox" name="subscribe"> Abo</label>
                                <button type="submit" class="btn">Importieren</button>
                            </form>
                        </div>
                        <p class="muted" style="margin-top:6px;">{desc}...</p>
                    </div>
                    """
                search_html = cards
        except Exception as e:
            search_html = f"<p class='err'>Fehler bei der Suche: {html.escape(str(e))}</p>"

    # --- TAB: LIBRARY ---
    shows_cards_html = ""
    for s in sorted_shows:
        s_title = s["title"]
        s_chan = s["channel"]
        s_cat = s.get("category", "Serien")
        eps = sorted(s["episodes"], key=lambda x: x.get("title", ""))
        added_date = datetime.fromtimestamp(s["latest_added"]).strftime("%d.%m.%Y, %H:%M") if s["latest_added"] else "-"

        badges = []
        if s["has_strm"]:
            badges.append('<span class="badge">STRM</span>')
        if s["has_mp4"]:
            badges.append('<span class="badge ok">MP4</span>')
        badges_html = " ".join(badges)

        download_all_btn = f'''
            <form method="post" action="/show/download-all" style="display:inline; margin-right:4px;">
                <input type="hidden" name="show_name" value="{html.escape(s_title)}">
                <button type="submit" class="btn-sm" style="background:#2563eb;" title="Alle Folgen dieser Sendung herunterladen">⬇️ Staffel als MP4 laden</button>
            </form>
        ''' if s["has_strm"] else ""

        ep_rows = ""
        for ep in eps:
            ep_mode = '<span class="badge ok">MP4</span>' if ep.get("mode") == "mp4" else '<span class="badge">STRM</span>'
            up_btn = f'''<form method="post" action="/upgrade/{ep['id']}" style="display:inline;">
                        <button type="submit" class="btn-sm">Als MP4 laden</button>
                    </form>''' if ep.get("mode") == "strm" else ""
            del_btn = f'''<form method="post" action="/delete/{ep['id']}" style="display:inline;" onsubmit="return confirm('Eintrag löschen?');">
                    <button type="submit" class="btn-danger-sm">Löschen</button>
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
                    <form method="post" action="/delete/show" style="display:inline;" onsubmit="return confirm('Sendung löschen?');">
                        <input type="hidden" name="show_name" value="{html.escape(s_title)}">
                        <button type="submit" class="btn-danger-sm">Löschen</button>
                    </form>
                </div>
            </div>
            <details style="margin-top:8px;">
                <summary class="muted" style="cursor:pointer; font-size:0.85rem;">Einträge anzeigen ({len(eps)}) ▾</summary>
                <table style="margin-top:8px; width:100%;">
                    <thead>
                        <tr>
                            <th>Titel</th>
                            <th>Modus</th>
                            <th>Datum</th>
                            <th style="text-align:right;">Aktion</th>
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
                    <button type="submit" class="btn-danger-sm">Abo beenden</button>
                </form>
                <form method="post" action="/show/download-all" style="display:inline; margin-left:6px;">
                    <input type="hidden" name="show_name" value="{html.escape(s['show'])}">
                    <button type="submit" class="btn-sm" style="background:#2563eb;">⬇️ Ganze Staffel als MP4 laden</button>
                </form>
            </td>
        </tr>'''
        for s in subs
    )

    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mediathek</title>
<style>
  body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif; background: #0f1115; color: #d1d5db; margin: 0; padding: 18px; line-height: 1.4; }}
  .nav {{ display: flex; gap: 8px; margin-bottom: 18px; border-bottom: 1px solid #232730; padding-bottom: 10px; flex-wrap: wrap; }}
  .nav a {{ color: #9ca3af; text-decoration: none; padding: 6px 12px; border-radius: 5px; font-weight: 500; font-size: 0.92rem; }}
  .nav a.active {{ background: #2563eb; color: #fff; }}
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
  <div class="nav">
    <a href="/?tab=catalog" class="{'active' if tab=='catalog' else ''}">Katalog (TV)</a>
    <a href="/?tab=search" class="{'active' if tab=='search' else ''}">Suche</a>
    <a href="/?tab=url" class="{'active' if tab=='url' else ''}">Eigene URL</a>
    <a href="/?tab=library" class="{'active' if tab=='library' else ''}">Bibliothek ({len(sorted_shows)})</a>
    <a href="/?tab=settings" class="{'active' if tab=='settings' else ''}">Einstellungen</a>
  </div>

  <div id="progressBox" class="progress-wrap">
    <div style="display:flex; justify-content:space-between; align-items:center; gap:10px;">
      <div id="progressText">Verarbeitung...</div>
      <form id="cancelForm" method="post" action="/api/cancel" style="margin:0;">
        <button type="submit" class="btn-danger-sm" style="padding:4px 10px; font-weight:600;">Abbrechen</button>
      </form>
    </div>
    <div class="bar-bg"><div id="progressFill" class="bar-fill"></div></div>
  </div>

  {f'''
  <div class="card" style="margin-bottom:14px;">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
      <strong>TV-Katalog</strong>
      <form method="post" action="/catalog/sync">
        <button type="submit" class="btn-sync">Katalog jetzt abgleichen</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <div class="card" style="margin-bottom:14px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;">
        <div style="display:flex; gap:14px; align-items:center; flex-wrap:wrap;">
          <label class="chk">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> Aktiv
          </label>
          <label class="chk">
            <input type="checkbox" name="catalog_auto_sync" {'checked' if cfg.get('catalog_auto_sync', True) else ''}> Regelmäßig im Hintergrund abgleichen
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.85rem;">Import-Typ:
            <select name="catalog_mode">
              <option value="strm" {'selected' if current_cat_mode=='strm' else ''}>STRM (0 MB Stream)</option>
              <option value="mp4" {'selected' if current_cat_mode=='mp4' else ''}>MP4 Download (Offline)</option>
            </select>
          </label>
          <label style="font-size:0.85rem;">Max. Folgen:
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:55px;">
          </label>
          <button type="submit" class="btn">Speichern</button>
        </div>
      </div>
    </div>

    <div class="card" style="padding:4px 0; margin-bottom:16px;">
      {catalog_cards_html}
    </div>
    <div style="text-align:right; margin-bottom:20px;">
      <button type="submit" class="btn">Auswahl speichern</button>
    </div>
  </form>

  <h4 style="margin:18px 0 8px 0;">Eigene Sendungen zum Katalog hinzufügen</h4>
  <div class="card">
    <form method="post" action="/catalog/add-custom" class="inline-form" style="margin-bottom:10px;">
      <input type="text" name="show_title" placeholder="Titel (z. B. Die Rosenheim-Cops)..." style="min-width:240px;" required>
      <select name="category">
        <option value="Serien">Ordner: Serien</option>
        <option value="Filme">Ordner: Filme</option>
        <option value="Kochen-Ernaehrung">Ordner: Kochen & Ernährung</option>
        <option value="Verbraucher">Ordner: Verbraucher</option>
        <option value="Dokus">Ordner: Dokus</option>
        <option value="Wissen">Ordner: Wissen</option>
        <option value="Reise-Heimat">Ordner: Reise & Heimat</option>
        <option value="Gesundheit">Ordner: Gesundheit</option>
        <option value="Satire-Talk">Ordner: Satire-Talk</option>
        <option value="Reportagen">Ordner: Reportagen</option>
        <option value="Kultur">Ordner: Kultur</option>
        <option value="Kinder">Ordner: Kinder</option>
        <option value="Sport">Ordner: Sport</option>
      </select>
      <label class="chk"><input type="checkbox" name="is_movie"> Einzelner Film</label>
      <button type="submit" class="btn">Hinzufügen</button>
    </form>
    {f"""
    <table>
      <thead><tr><th>Titel</th><th>Zielordner</th><th style="text-align:right;">Aktion</th></tr></thead>
      <tbody>{custom_shows_rows}</tbody>
    </table>
    """ if custom_shows else "<span class='muted'>Keine eigenen Sendungen hinterlegt.</span>"}
  </div>
  ''' if tab == 'catalog' else ''}

  {f'''
  <form method="get" action="/" class="inline-form" style="margin-bottom:14px;">
    <input type="hidden" name="tab" value="search">
    <input type="text" name="q" value="{html.escape(q)}" placeholder="Titel, Doku oder Sendung..." style="min-width:280px;" required>
    <input type="text" name="channel" value="{html.escape(channel)}" placeholder="Sender optional">
    <button type="submit" class="btn">Suchen</button>
  </form>
  {search_html}
  ''' if tab == 'search' else ''}

  {f'''
  <div class="card">
    <form method="post" action="/import/url" class="form-grid">
      <label>URL (Einzelvideo oder Playlist)
        <input type="url" name="url" placeholder="https://..." required>
      </label>
      <label>Zielordner
        <select name="category">
          <option value="Serien">Serien</option>
          <option value="Filme">Filme</option>
          <option value="Kochen-Ernaehrung">Kochen & Ernährung</option>
          <option value="Verbraucher">Verbraucher</option>
          <option value="Dokus">Dokus</option>
          <option value="Wissen">Wissen</option>
          <option value="Reise-Heimat">Reise & Heimat</option>
          <option value="Gesundheit">Gesundheit</option>
          <option value="Satire-Talk">Satire-Talk</option>
          <option value="Reportagen">Reportagen</option>
          <option value="Kultur">Kultur</option>
          <option value="Kinder">Kinder</option>
          <option value="Sport">Sport</option>
          <option value="Eigene">Eigene</option>
        </select>
      </label>
      <label>Titel (optional)
        <input type="text" name="show_name" placeholder="Leer = Automatisch">
      </label>
      <label>Modus
        <select name="mode">
          <option value="strm">STRM (0 MB Stream)</option>
          <option value="mp4">MP4 Download</option>
        </select>
      </label>
      <button type="submit" class="btn">Importieren</button>
    </form>
  </div>
  ''' if tab == 'url' else ''}

  {f'''
  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:14px; background:#14171e; border:1px solid #222630; border-radius:6px; padding:10px 14px;">
    <div style="display:flex; gap:14px; flex-wrap:wrap; align-items:center; font-size:0.88rem;">
      <span><strong>{len(sorted_shows)}</strong> Sendungen / Filme</span>
      <span><strong>{len(entries)}</strong> Einträge ({count_strm} STRM / {count_mp4} MP4)</span>
      <span><strong>{len(subs)}</strong> Abos</span>
    </div>
    <form method="post" action="/api/refresh-jellyfin" class="inline-form">
      <button type="submit" class="btn-sm">Jellyfin Sync</button>
    </form>
  </div>

  {f"""
  <h4 style="margin:16px 0 8px 0;">Abos ({len(subs)})</h4>
  <table style="margin-bottom:18px;">
    <thead><tr><th>Titel</th><th>Ordner</th><th>Typ</th><th style="text-align:right;">Aktion</th></tr></thead>
    <tbody>{sub_rows}</tbody>
  </table>
  """ if subs else ""}

  <h4 style="margin:16px 0 8px 0;">Bestand</h4>
  {shows_cards_html or '<div class="card"><span class="muted">Noch keine Einträge vorhanden.</span></div>'}
  ''' if tab == 'library' else ''}

  {f'''
  <form method="post" action="/settings" class="form-grid">
    <label>Medienpfad (Container)
      <input type="text" name="media_root" value="{html.escape(cfg['media_root'])}">
    </label>
    <label>Basis-URL (Container)
      <input type="text" name="base_url" value="{html.escape(cfg['base_url'])}">
    </label>
    <label>Jellyfin URL
      <input type="text" name="jellyfin_url" value="{html.escape(cfg['jellyfin_url'])}">
    </label>
    <label>Jellyfin API-Key
      <input type="text" name="jellyfin_api_key" value="{html.escape(cfg['jellyfin_api_key'])}">
    </label>
    <label>Standard-Modus Suche/Import
      <select name="default_mode">
        <option value="strm" {'selected' if cfg['default_mode']=='strm' else ''}>STRM (0 MB)</option>
        <option value="mp4" {'selected' if cfg['default_mode']=='mp4' else ''}>MP4 Download</option>
      </select>
    </label>
    <label>Standard-Modus Auto-Katalog
      <select name="catalog_mode">
        <option value="strm" {'selected' if cfg.get('catalog_mode','strm')=='strm' else ''}>STRM (0 MB Stream)</option>
        <option value="mp4" {'selected' if cfg.get('catalog_mode','strm')=='mp4' else ''}>MP4 Download</option>
      </select>
    </label>
    <label>Sync-Intervall (Stunden)
      <input type="number" name="sync_interval_hours" value="{cfg['sync_interval_hours']}" min="1">
    </label>
    <label class="chk"><input type="checkbox" name="use_proxy_in_strm" {'checked' if cfg.get('use_proxy_in_strm') else ''}> Proxy-Redirect in .strm</label>
    <label class="chk"><input type="checkbox" name="auto_cleanup_expired" {'checked' if cfg.get('auto_cleanup_expired') else ''}> Abgelaufene .strm automatisch löschen</label>
    <div class="inline-form" style="margin-top:8px;">
      <button type="submit" class="btn">Speichern</button>
      <button type="button" class="btn-sm" onclick="testJF()">Jellyfin testen</button>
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
  el.innerText = 'Teste...';
  const r = await fetch('/api/test-jellyfin');
  const d = await r.json();
  el.innerText = d.msg;
}}
</script>
</body>
</html>
"""
