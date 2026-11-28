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

# Kuratierte Katalog-Pakete fuer den Fernseher & Jellyfin
CATALOG_PRESETS = {
    "krimi": {
        "title": "Krimi & Spannung",
        "description": "Kult-Krimis & Ermittler (Tatort, Polizeiruf 110, Nord bei Nordwest, Tatortreiniger)",
        "icon": "🕵️",
        "shows": [
            {"title": "Tatort", "channel": "ARD"},
            {"title": "Polizeiruf 110", "channel": "ARD"},
            {"title": "Nord bei Nordwest", "channel": "ARD"},
            {"title": "Der Tatortreiniger", "channel": "NDR"},
            {"title": "Der Staatsanwalt", "channel": "ZDF"},
            {"title": "Der Bergdoktor", "channel": "ZDF"}
        ]
    },
    "doku": {
        "title": "Dokus & Wissen",
        "description": "Faszinierende Dokumentationen, Natur & Geschichte (Terra X, Feuer & Flamme, Planet Erde)",
        "icon": "🌍",
        "shows": [
            {"title": "Terra X", "channel": "ZDF"},
            {"title": "Feuer & Flamme", "channel": "WDR"},
            {"title": "Leschs Kosmos", "channel": "ZDF"},
            {"title": "Planet Erde", "channel": ""},
            {"title": "Die großen Kriminalfälle", "channel": "ARD"}
        ]
    },
    "satire": {
        "title": "Satire & Comedy",
        "description": "Scharfe Satire & humorvolle Rückblicke (heute-show, Magazin Royale, Die Anstalt, extra 3)",
        "icon": "🎭",
        "shows": [
            {"title": "heute-show", "channel": "ZDF"},
            {"title": "ZDF Magazin Royale", "channel": "ZDF"},
            {"title": "Die Anstalt", "channel": "ZDF"},
            {"title": "extra 3", "channel": "NDR"},
            {"title": "Nuhr im Ersten", "channel": "ARD"}
        ]
    },
    "reportage": {
        "title": "Reportagen & Investigativ",
        "description": "Journalistische Recherchen & Reportagen (STRG_F, Y-Kollektiv, Panorama, Monitor)",
        "icon": "📰",
        "shows": [
            {"title": "STRG_F", "channel": "NDR"},
            {"title": "Y-Kollektiv", "channel": "Radio Bremen"},
            {"title": "Panorama", "channel": "NDR"},
            {"title": "Monitor", "channel": "WDR"},
            {"title": "Die Story im Ersten", "channel": "ARD"}
        ]
    },
    "kinder": {
        "title": "Kinder & Familie",
        "description": "Unterhaltung und Wissen für Groß und Klein (Maus, Löwenzahn, Pfefferkörner)",
        "icon": "🐭",
        "shows": [
            {"title": "Die Sendung mit der Maus", "channel": "WDR"},
            {"title": "Löwenzahn", "channel": "ZDF"},
            {"title": "Die Pfefferkörner", "channel": "NDR"},
            {"title": "Wissen macht Ah!", "channel": "WDR"},
            {"title": "Checker Tobi", "channel": "BR"}
        ]
    }
}

progress_state = {
    "active": False,
    "percent": 0,
    "current": "",
    "done": 0,
    "total": 0,
    "last_msg": ""
}

DEFAULT_CONFIG = {
    "media_root": "/media",
    "base_url": "http://DEINE_OMV_IP:8082",
    "jellyfin_url": "http://DEINE_OMV_IP:8096",
    "jellyfin_api_key": "",
    "default_mode": "strm",
    "use_proxy_in_strm": True,
    "auto_cleanup_expired": True,
    "sync_interval_hours": 12,
    "catalog_enabled": True,
    "catalog_active_presets": ["krimi", "doku", "satire"],
    "catalog_custom_shows": [],
    "catalog_max_episodes_per_show": 10,
    "catalog_auto_sync": True
}


@app.middleware("http")
async def allow_iframe_middleware(request: Request, call_next):
    response = await call_next(request)
    # Erlaubt die direkte Einbettung in Jellyfin (Custom Tabs / Plugin-Frame)
    response.headers["Content-Security-Policy"] = "frame-ancestors *"
    if "X-Frame-Options" in response.headers:
        del response.headers["X-Frame-Options"]
    return response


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
    if STATE_FILE.exists():
        try:
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {"entries": {}, "subscriptions": {}}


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
        print(f"[Jellyfin Refresh Fehler] {e}")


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


def download_file_stream(url: str, dest: Path) -> bool:
    tmp = dest.with_suffix(dest.suffix + ".part")
    try:
        with requests.get(url, stream=True, timeout=30, headers={"User-Agent": USER_AGENT}) as r:
            r.raise_for_status()
            with open(tmp, "wb") as f:
                for chunk in r.iter_content(chunk_size=1024 * 256):
                    if chunk:
                        f.write(chunk)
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

    # Stufe 1: Schnellster Weg ueber og:image der Sender-Webseite (ARD/ZDF/3sat/Arte)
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

        # Stufe 2: Fallback ueber yt-dlp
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
            subprocess.run(cmd, capture_output=True, text=True, timeout=25)
            if thumb_path.exists():
                return True
        except Exception:
            pass

    # Stufe 3: Garantierter Fallback - einzelnes Standbild per ffmpeg aus dem Stream (Sekunde 30)
    if stream_url:
        try:
            cmd = [
                "ffmpeg", "-y", "-ss", "00:00:30",
                "-i", stream_url,
                "-frames:v", "1", "-q:v", "3",
                str(thumb_path)
            ]
            subprocess.run(cmd, capture_output=True, text=True, timeout=25)
            if thumb_path.exists():
                return True
        except Exception:
            pass

    return False


def import_mediathek_items(show_title: str, channel: str, items: List[dict], mode: str, subscribe: bool = False):
    cfg = load_config()
    state = load_state()
    media_root = Path(cfg.get("media_root", "/media"))

    folder_name = sanitize_filename(f"{show_title} ({channel})" if channel else show_title)
    show_dir = media_root / folder_name
    season_dir = show_dir / "Season 01"
    season_dir.mkdir(parents=True, exist_ok=True)

    sorted_items = sorted(items, key=lambda x: x.get("timestamp", 0))
    write_tvshow_nfo(
        show_dir,
        title=show_title,
        studio=channel or "Mediathek",
        plot=sorted_items[0].get("description", "") if sorted_items else ""
    )

    progress_state.update({
        "active": True,
        "percent": 0,
        "done": 0,
        "total": len(sorted_items),
        "current": show_title,
        "last_msg": ""
    })

    try:
        for idx, it in enumerate(sorted_items, start=1):
            ep_title = it.get("title") or f"Folge {idx}"
            stream_url = pick_best_mvw_url(it)
            if not stream_url:
                continue

            entry_id = make_entry_id(f"mvw_{it.get('id', idx)}")
            safe_ep = sanitize_filename(ep_title, max_len=80)
            base_name = f"{sanitize_filename(show_title, max_len=60)} - S01E{idx:02d} - {safe_ep}"
            base_path = season_dir / base_name

            ts = it.get("timestamp") or 0
            aired = datetime.fromtimestamp(ts).strftime("%Y-%m-%d") if ts else ""
            duration_min = max(1, int((it.get("duration") or 0) / 60))

            progress_state["current"] = f"{ep_title} ({idx}/{len(sorted_items)})"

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
            progress_state["percent"] = int((idx / max(1, len(sorted_items))) * 100)

        if subscribe:
            sub_id = make_entry_id(f"sub_{channel}_{show_title}")
            state["subscriptions"][sub_id] = {
                "id": sub_id,
                "show": show_title,
                "channel": channel,
                "mode": mode,
                "last_sync": int(time.time())
            }
            save_state(state)

        trigger_jellyfin_refresh(cfg)
        progress_state["last_msg"] = f"Import abgeschlossen: {show_title} ({len(sorted_items)} Folgen)"
    finally:
        progress_state["active"] = False


def import_custom_url(url: str, custom_show_name: str, mode: str):
    cfg = load_config()
    state = load_state()
    media_root = Path(cfg.get("media_root", "/media"))

    progress_state.update({
        "active": True,
        "percent": 5,
        "done": 0,
        "total": 1,
        "current": "Metadaten werden gelesen...",
        "last_msg": ""
    })

    try:
        cmd = ["yt-dlp", "--dump-single-json", "--flat-playlist", "--no-warnings", url]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode != 0 or not res.stdout.strip():
            progress_state["last_msg"] = f"Fehler beim Lesen der URL: {res.stderr[:200]}"
            return

        info = json.loads(res.stdout)
        entries = info.get("entries") or [info]
        show_title = custom_show_name.strip() or info.get("title") or info.get("uploader") or "Eigene Quelle"
        studio = info.get("uploader") or "Web"

        show_dir = media_root / sanitize_filename(show_title)
        season_dir = show_dir / "Season 01"
        season_dir.mkdir(parents=True, exist_ok=True)
        write_tvshow_nfo(show_dir, title=show_title, studio=studio, plot=info.get("description", ""))

        progress_state["total"] = len(entries)

        for idx, entry in enumerate(entries, start=1):
            if not entry:
                continue
            ep_title = entry.get("title") or f"Folge {idx}"
            ep_url = entry.get("webpage_url") or entry.get("url") or url
            if ep_url and not ep_url.startswith("http"):
                ep_url = f"https://www.youtube.com/watch?v={ep_url}"

            entry_id = make_entry_id(f"url_{entry.get('id', idx)}_{idx}")
            base_name = f"{sanitize_filename(show_title, 60)} - S01E{idx:02d} - {sanitize_filename(ep_title, 80)}"
            base_path = season_dir / base_name
            progress_state["current"] = f"{ep_title} ({idx}/{len(entries)})"

            actual_mode = mode
            media_file = base_path.with_suffix(".strm")

            if mode == "mp4":
                mp4_file = base_path.with_suffix(".mp4")
                dl_cmd = [
                    "yt-dlp",
                    "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]/best[ext=mp4]/best",
                    "--merge-output-format", "mp4",
                    "--no-warnings",
                    "-o", str(mp4_file),
                    ep_url
                ]
                dl = subprocess.run(dl_cmd, capture_output=True, text=True, timeout=600)
                if dl.returncode == 0 and mp4_file.exists():
                    media_file = mp4_file
                else:
                    actual_mode = "strm"

            if actual_mode == "strm":
                proxy_url = f"{cfg.get('base_url', '').rstrip('/')}/play/{entry_id}"
                media_file = base_path.with_suffix(".strm")
                media_file.write_text(proxy_url + "\n", encoding="utf-8")

            upload_date = entry.get("upload_date") or ""
            aired = f"{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]}" if len(upload_date) == 8 else ""
            duration_min = max(1, int((entry.get("duration") or 0) / 60))

            write_episode_nfo(
                base_path.with_suffix(".nfo"),
                title=ep_title,
                season=1,
                episode=idx,
                plot=entry.get("description", ""),
                aired=aired,
                studio=studio,
                runtime_min=duration_min
            )
            thumb_file = base_path.with_name(base_path.stem + "-thumb.jpg")
            if fetch_thumbnail(ep_url, thumb_file):
                for art_name in ("poster.jpg", "backdrop.jpg", "season01-poster.jpg"):
                    art_path = show_dir / art_name
                    if not art_path.exists():
                        shutil.copy2(thumb_file, art_path)

            state["entries"][entry_id] = {
                "id": entry_id,
                "source": "custom_url",
                "show": show_title,
                "channel": studio,
                "title": ep_title,
                "mode": actual_mode,
                "file_path": str(media_file),
                "base_path": str(base_path),
                "direct_url": "",
                "page_url": ep_url,
                "subtitle_url": "",
                "aired": aired,
                "added_at": int(time.time())
            }
            save_state(state)

            progress_state["done"] = idx
            progress_state["percent"] = int((idx / max(1, len(entries))) * 100)

        trigger_jellyfin_refresh(cfg)
        progress_state["last_msg"] = f"URL-Import abgeschlossen: {show_title}"
    finally:
        progress_state["active"] = False


def resolve_stream_url(entry: dict) -> Optional[str]:
    entry_id = entry["id"]
    now = time.time()
    cached = stream_cache.get(entry_id)
    if cached and cached["expires"] > now:
        return cached["url"]

    direct = entry.get("direct_url", "")
    if direct:
        try:
            head = requests.head(direct, timeout=5, allow_redirects=True, headers={"User-Agent": USER_AGENT})
            if head.status_code < 400:
                stream_cache[entry_id] = {"url": direct, "expires": now + 1800}
                return direct
        except Exception:
            pass

    page_url = entry.get("page_url") or direct
    if not page_url:
        return None

    try:
        cmd = ["yt-dlp", "-g", "-f", "best[ext=mp4]/best", "--no-warnings", page_url]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=25)
        lines = [ln.strip() for ln in res.stdout.splitlines() if ln.strip().startswith("http")]
        if lines:
            stream_cache[entry_id] = {"url": lines[0], "expires": now + 1800}
            return lines[0]
    except Exception as e:
        print(f"[Resolve Fehler] {entry_id}: {e}")

    return direct or None


def run_subscription_sync():
    cfg = load_config()
    state = load_state()
    subs = list(state.get("subscriptions", {}).values())

    for sub in subs:
        try:
            results = query_mediathek(sub["show"], channel=sub.get("channel", ""), size=60)
            exact = [r for r in results if r.get("topic", "").lower() == sub["show"].lower()]
            if exact:
                import_mediathek_items(sub["show"], sub.get("channel", ""), exact, sub.get("mode", "strm"), subscribe=True)
        except Exception as e:
            print(f"[Abo-Sync Fehler] {sub['show']}: {e}")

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
    cfg = load_config()
    if not cfg.get("catalog_enabled", True):
        return

    active_presets = cfg.get("catalog_active_presets", ["krimi", "doku", "satire"])
    custom_shows = cfg.get("catalog_custom_shows", [])
    max_eps = max(1, int(cfg.get("catalog_max_episodes_per_show", 10)))

    all_shows = []
    for p_key in active_presets:
        if p_key in CATALOG_PRESETS:
            all_shows.extend(CATALOG_PRESETS[p_key]["shows"])
    for cs in custom_shows:
        if isinstance(cs, str) and cs.strip():
            all_shows.append({"title": cs.strip(), "channel": ""})
        elif isinstance(cs, dict) and cs.get("title"):
            all_shows.append(cs)

    # Deduplizieren
    seen = set()
    unique_shows = []
    for s in all_shows:
        k = (s["title"].lower(), s.get("channel", "").lower())
        if k not in seen:
            seen.add(k)
            unique_shows.append(s)

    progress_state.update({
        "active": True,
        "percent": 0,
        "current": f"Auto-Katalog Aktualisierung startet ({len(unique_shows)} Sendungen)...",
        "done": 0,
        "total": len(unique_shows),
        "last_msg": ""
    })

    try:
        for idx, show_info in enumerate(unique_shows, start=1):
            s_title = show_info["title"]
            s_chan = show_info.get("channel", "")
            progress_state["current"] = f"Katalog: {s_title} ({idx}/{len(unique_shows)})"
            try:
                results = query_mediathek(s_title, channel=s_chan, size=max_eps * 3)
                exact = [r for r in results if r.get("topic", "").strip().lower() == s_title.strip().lower()]
                if not exact:
                    exact = results[:max_eps]
                # Neueste zuerst
                exact_sorted = sorted(exact, key=lambda x: x.get("timestamp", 0), reverse=True)[:max_eps]
                if exact_sorted:
                    import_mediathek_items(s_title, s_chan, exact_sorted, mode="strm", subscribe=True)
            except Exception as e:
                print(f"[Katalog-Sync Fehler] {s_title}: {e}")

            progress_state["done"] = idx
            progress_state["percent"] = int((idx / max(1, len(unique_shows))) * 100)

        trigger_jellyfin_refresh(cfg)
        progress_state["last_msg"] = f"Katalog fertig: {len(unique_shows)} Sendungen in Jellyfin gespiegelt!"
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
        raise HTTPException(status_code=502, detail="Stream konnte nicht aufgelöst werden")
    return RedirectResponse(url=url, status_code=302)


@app.get("/api/progress")
def get_progress():
    return JSONResponse(progress_state)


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
    catalog_max_episodes: int = Form(10),
    active_presets: List[str] = Form([])
):
    cfg = load_config()
    cfg["catalog_enabled"] = catalog_enabled == "on"
    cfg["catalog_auto_sync"] = catalog_auto_sync == "on"
    cfg["catalog_max_episodes_per_show"] = max(1, catalog_max_episodes)
    cfg["catalog_active_presets"] = active_presets
    save_config(cfg)
    return RedirectResponse("/?tab=catalog", status_code=303)


@app.post("/catalog/add-custom")
def route_catalog_add_custom(show_title: str = Form(...)):
    name = show_title.strip()
    if name:
        cfg = load_config()
        custom = cfg.get("catalog_custom_shows", [])
        if name not in custom:
            custom.append(name)
            cfg["catalog_custom_shows"] = custom
            save_config(cfg)
    return RedirectResponse("/?tab=catalog", status_code=303)


@app.post("/catalog/delete-custom")
def route_catalog_delete_custom(show_title: str = Form(...)):
    cfg = load_config()
    custom = [s for s in cfg.get("catalog_custom_shows", []) if s != show_title]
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
    subscribe: Optional[str] = Form(None)
):
    results = query_mediathek(show_title, channel=channel, size=100)
    exact = [r for r in results if r.get("topic", "").lower() == show_title.lower()]
    if not exact:
        exact = results[:30]
    threading.Thread(
        target=import_mediathek_items,
        args=(show_title, channel, exact, mode, subscribe == "on"),
        daemon=True
    ).start()
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/import/url")
def route_import_url(
    url: str = Form(...),
    show_name: str = Form(""),
    mode: str = Form("strm")
):
    threading.Thread(
        target=import_custom_url,
        args=(url.strip(), show_name, mode),
        daemon=True
    ).start()
    return RedirectResponse("/?tab=library", status_code=303)


@app.post("/upgrade/{entry_id}")
def upgrade_to_mp4(entry_id: str):
    state = load_state()
    entry = state["entries"].get(entry_id)
    if not entry:
        raise HTTPException(status_code=404)

    def _job():
        cfg = load_config()
        progress_state.update({"active": True, "percent": 15, "current": f"Upgrade: {entry['title']}", "done": 0, "total": 1})
        try:
            base = Path(entry["base_path"])
            mp4_file = base.with_suffix(".mp4")
            ok = False
            if entry.get("direct_url"):
                ok = download_file_stream(entry["direct_url"], mp4_file)
            if not ok and entry.get("page_url"):
                cmd = ["yt-dlp", "-f", "best[ext=mp4]/best", "-o", str(mp4_file), entry["page_url"]]
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
                ok = res.returncode == 0 and mp4_file.exists()
            if ok:
                base.with_suffix(".strm").unlink(missing_ok=True)
                st = load_state()
                st["entries"][entry_id]["mode"] = "mp4"
                st["entries"][entry_id]["file_path"] = str(mp4_file)
                save_state(st)
                trigger_jellyfin_refresh(cfg)
                progress_state["last_msg"] = f"Dauerhaft gespeichert: {entry['title']}"
        finally:
            progress_state["percent"] = 100
            progress_state["active"] = False

    threading.Thread(target=_job, daemon=True).start()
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
        base = Path(entry["base_path"])
        for suffix in (".strm", ".mp4", ".nfo", ".de.srt", ".de.vtt"):
            base.with_suffix(suffix).unlink(missing_ok=True)
        base.with_name(base.stem + "-thumb.jpg").unlink(missing_ok=True)

        # Prüfen, ob noch weitere Mediendateien in der Staffel/Sendung existieren
        season_dir = base.parent
        show_dir = season_dir.parent if season_dir.name == "Season 01" else season_dir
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
    media_root = Path(cfg.get("media_root", "/media"))
    removed_count = 0
    show_dirs_to_clean = set()

    for eid, entry in list(state.get("entries", {}).items()):
        if entry.get("show") == show_name:
            removed_count += 1
            base = Path(entry.get("base_path", ""))
            for suffix in (".strm", ".mp4", ".nfo", ".de.srt", ".de.vtt"):
                base.with_suffix(suffix).unlink(missing_ok=True)
            base.with_name(base.stem + "-thumb.jpg").unlink(missing_ok=True)

            season_dir = base.parent
            show_dir = season_dir.parent if season_dir.name == "Season 01" else season_dir
            if show_dir.exists():
                show_dirs_to_clean.add(show_dir)

            del state["entries"][eid]

    # Ganzen Serien-Ordner löschen
    for sdir in show_dirs_to_clean:
        shutil.rmtree(sdir, ignore_errors=True)

    save_state(state)
    trigger_jellyfin_refresh(cfg)
    progress_state["last_msg"] = f"Sendung '{show_name}' und {removed_count} Folge(n) komplett gelöscht."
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

    # Gruppierung nach Sendung für den Verlauf / Bibliotheksübersicht
    shows_map: Dict[str, dict] = {}
    for e in entries:
        s_title = e.get("show") or "Unbekannte Sendung"
        if s_title not in shows_map:
            shows_map[s_title] = {
                "title": s_title,
                "channel": e.get("channel") or "Mediathek",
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
    active_presets = set(cfg.get("catalog_active_presets", ["krimi", "doku", "satire"]))
    custom_shows = cfg.get("catalog_custom_shows", [])
    max_eps = cfg.get("catalog_max_episodes_per_show", 10)

    total_catalog_shows = 0
    for p_id in active_presets:
        if p_id in CATALOG_PRESETS:
            total_catalog_shows += len(CATALOG_PRESETS[p_id]["shows"])
    total_catalog_shows += len(custom_shows)

    catalog_cards_html = ""
    for p_id, p_info in CATALOG_PRESETS.items():
        is_checked = p_id in active_presets
        shows_list_str = ", ".join(s["title"] for s in p_info["shows"])
        catalog_cards_html += f"""
        <div class="card" style="margin-bottom:12px; border-left: 4px solid {'#2563eb' if is_checked else '#374151'};">
            <div class="card-head">
                <label style="cursor:pointer; display:flex; align-items:center; gap:10px; font-size:1.05rem;">
                    <input type="checkbox" name="active_presets" value="{p_id}" {'checked' if is_checked else ''} style="transform: scale(1.2);">
                    <strong>{p_info['icon']} {html.escape(p_info['title'])}</strong>
                    <span class="badge">{len(p_info['shows'])} Sendungen</span>
                </label>
            </div>
            <p class="muted" style="margin: 6px 0 4px 28px;">{html.escape(p_info['description'])}</p>
            <div class="muted" style="margin-left: 28px; font-size:0.82rem; color:#60a5fa;">Enthält: {html.escape(shows_list_str)}</div>
        </div>
        """

    custom_shows_rows = "".join(
        f"""<tr>
            <td><strong>{html.escape(s)}</strong></td>
            <td style="text-align:right;">
                <form method="post" action="/catalog/delete-custom" style="display:inline;">
                    <input type="hidden" name="show_title" value="{html.escape(s)}">
                    <button type="submit" class="danger" style="padding:4px 8px; font-size:0.8rem;">Entfernen</button>
                </form>
            </td>
        </tr>"""
        for s in custom_shows
    )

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
                    desc = html.escape((sample.get("description") or "")[:220])
                    cards += f"""
                    <div class="card">
                        <div class="card-head">
                            <div>
                                <strong>{html.escape(topic)}</strong>
                                <span class="badge">{html.escape(ch)}</span>
                                <span class="badge ok">{len(eps)} Folgen</span>
                            </div>
                            <form method="post" action="/import/show" class="inline-form">
                                <input type="hidden" name="show_title" value="{html.escape(topic)}">
                                <input type="hidden" name="channel" value="{html.escape(ch)}">
                                <select name="mode">
                                    <option value="strm" {'selected' if cfg['default_mode']=='strm' else ''}>STRM (0 MB)</option>
                                    <option value="mp4" {'selected' if cfg['default_mode']=='mp4' else ''}>MP4 Download</option>
                                </select>
                                <label class="chk"><input type="checkbox" name="subscribe"> Abo</label>
                                <button type="submit">Importieren</button>
                            </form>
                        </div>
                        <p class="muted">{desc}...</p>
                    </div>
                    """
                search_html = cards
        except Exception as e:
            search_html = f"<p class='err'>Fehler bei der Mediathek-Suche: {html.escape(str(e))}</p>"

    shows_cards_html = ""
    for s in sorted_shows:
        s_title = s["title"]
        s_chan = s["channel"]
        eps = sorted(s["episodes"], key=lambda x: x.get("title", ""))
        added_date = datetime.fromtimestamp(s["latest_added"]).strftime("%d.%m.%Y, %H:%M Uhr") if s["latest_added"] else "Unbekannt"
        
        badges = []
        if s["has_strm"]:
            badges.append('<span class="badge">STRM</span>')
        if s["has_mp4"]:
            badges.append('<span class="badge ok">MP4</span>')
        badges_html = " ".join(badges)

        ep_rows = ""
        for ep in eps:
            ep_mode = '<span class="badge ok">MP4</span>' if ep.get("mode") == "mp4" else '<span class="badge">STRM</span>'
            up_btn = f'''<form method="post" action="/upgrade/{ep['id']}" style="display:inline;">
                        <button type="submit" style="padding:4px 8px; font-size:0.8rem;">Als MP4 speichern</button>
                    </form>''' if ep.get("mode") == "strm" else ""
            del_btn = f'''<form method="post" action="/delete/{ep['id']}" style="display:inline;" onsubmit="return confirm('Folge wirklich löschen?');">
                    <button type="submit" class="danger" style="padding:4px 8px; font-size:0.8rem;">Löschen</button>
                </form>'''
            ep_rows += f'''
                <tr>
                    <td style="font-size:0.9rem;">{html.escape(ep.get('title') or 'Unbenannte Folge')}</td>
                    <td>{ep_mode}</td>
                    <td class="muted" style="font-size:0.85rem;">{html.escape(ep.get('aired') or '-')}</td>
                    <td style="text-align:right;">{up_btn} {del_btn}</td>
                </tr>
            '''

        shows_cards_html += f'''
        <div class="card" style="margin-bottom:16px;">
            <div class="card-head" style="margin-bottom:8px;">
                <div>
                    <strong style="font-size:1.15rem;">{html.escape(s_title)}</strong>
                    <span class="badge">{html.escape(s_chan)}</span>
                    <span class="badge ok">{len(eps)} Folge{'n' if len(eps)!=1 else ''}</span>
                    {badges_html}
                    <div class="muted" style="margin-top:4px; font-size:0.82rem;">Importiert / Zuletzt aktualisiert: {added_date}</div>
                </div>
                <div class="inline-form">
                    <form method="post" action="/delete/show" onsubmit="return confirm('Möchtest du die gesamte Sendung \"{html.escape(s_title)}\" inklusive aller {len(eps)} Mediendateien und Cover wirklich vollständig löschen?');">
                        <input type="hidden" name="show_name" value="{html.escape(s_title)}">
                        <button type="submit" class="danger">🗑️ Ganze Sendung löschen</button>
                    </form>
                </div>
            </div>
            <details style="margin-top:10px; background:#12141a; border-radius:6px; padding:8px 12px; border:1px solid #232731;">
                <summary style="cursor:pointer; font-weight:500; color:#9ca3af; outline:none; user-select:none;">
                    Folgen anzeigen & einzeln verwalten ({len(eps)}) ▾
                </summary>
                <table style="margin-top:10px; width:100%;">
                    <thead>
                        <tr>
                            <th>Titel der Folge</th>
                            <th>Typ</th>
                            <th>Ausstrahlung</th>
                            <th style="text-align:right;">Aktion</th>
                        </tr>
                    </thead>
                    <tbody>
                        {ep_rows}
                    </tbody>
                </table>
            </details>
        </div>
        '''

    sub_rows = "".join(
        f'''<tr>
            <td><strong>{html.escape(s['show'])}</strong> ({html.escape(s.get('channel',''))})</td>
            <td>{html.escape(s.get('mode','strm').upper())}</td>
            <td><form method="post" action="/sub/delete/{s['id']}"><button type="submit" class="danger" style="padding:4px 8px; font-size:0.8rem;">Abo beenden</button></form></td>
        </tr>'''
        for s in subs
    )

    return f"""<!doctype html>
<html lang="de">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Mediathek-STRM</title>
<style>
  body {{ font-family: system-ui, sans-serif; background: #101216; color: #e5e7eb; margin: 0; padding: 20px; }}
  .nav {{ display: flex; gap: 10px; margin-bottom: 20px; flex-wrap: wrap; border-bottom: 1px solid #262a33; padding-bottom: 12px; }}
  .nav a {{ color: #9ca3af; text-decoration: none; padding: 8px 14px; border-radius: 6px; font-weight: 500; }}
  .nav a.active {{ background: #2563eb; color: #fff; }}
  input, select {{ background: #1c2028; border: 1px solid #323846; color: #fff; padding: 8px 10px; border-radius: 6px; }}
  button {{ background: #2563eb; color: #fff; border: none; padding: 8px 14px; border-radius: 6px; cursor: pointer; font-weight: 500; }}
  button.danger {{ background: #b91c1c; }}
  .card {{ background: #171a21; border: 1px solid #262a33; border-radius: 8px; padding: 14px; margin-bottom: 12px; }}
  .card-head {{ display: flex; justify-content: space-between; align-items: center; flex-wrap: wrap; gap: 10px; }}
  .inline-form {{ display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }}
  .badge {{ background: #374151; color: #e5e7eb; padding: 2px 8px; border-radius: 4px; font-size: 0.8rem; margin-left: 6px; }}
  .badge.ok {{ background: #14532d; color: #86efac; }}
  .muted {{ color: #9ca3af; font-size: 0.88rem; }}
  .err {{ color: #f87171; }}
  .chk {{ font-size: 0.85rem; display: flex; align-items: center; gap: 4px; }}
  table {{ width: 100%; border-collapse: collapse; background: #171a21; border-radius: 8px; overflow: hidden; }}
  th, td {{ padding: 10px 12px; border-bottom: 1px solid #262a33; text-align: left; }}
  th {{ background: #1f242d; font-size: 0.8rem; text-transform: uppercase; color: #9ca3af; }}
  .progress-wrap {{ display: none; background: #171a21; border: 1px solid #2563eb; padding: 12px; border-radius: 8px; margin-bottom: 16px; }}
  .bar-bg {{ background: #262a33; height: 10px; border-radius: 5px; overflow: hidden; margin-top: 6px; }}
  .bar-fill {{ background: #2563eb; height: 100%; width: 0%; transition: width 0.3s; }}
  .form-grid {{ display: grid; gap: 12px; max-width: 600px; }}
  .form-grid label {{ display: flex; flex-direction: column; gap: 4px; font-size: 0.9rem; }}
</style>
</head>
<body>
  <div class="nav">
    <a href="/?tab=catalog" class="{'active' if tab=='catalog' else ''}">✨ Auto-Katalog (TV)</a>
    <a href="/?tab=search" class="{'active' if tab=='search' else ''}">Mediathek-Suche</a>
    <a href="/?tab=url" class="{'active' if tab=='url' else ''}">Eigene URL</a>
    <a href="/?tab=library" class="{'active' if tab=='library' else ''}">Verlauf & Bibliothek ({len(sorted_shows)})</a>
    <a href="/?tab=settings" class="{'active' if tab=='settings' else ''}">Einstellungen</a>
  </div>

  <div id="progressBox" class="progress-wrap">
    <div id="progressText">Verarbeitung läuft...</div>
    <div class="bar-bg"><div id="progressFill" class="bar-fill"></div></div>
  </div>

  
  {f'''
  <div class="banner">
    <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:16px;">
      <div>
        <h2 style="margin:0 0 6px 0; font-size:1.35rem;">📺 Automatischer Katalog für Smart-TV & Apps</h2>
        <p style="margin:0; color:#bfdbfe; font-size:0.92rem; max-width:700px;">
          Befüllt deine Jellyfin-Bibliothek automatisch mit den beliebtesten Mediathek-Sendungen als schlanke <strong>0-MB-STRM-Dateien</strong>. 
          Auf dem Fernseher (Android TV, Fire TV, Apple TV) und in Apps (Moonfin) kannst du sofort mit der <strong>Fernbedienung stöbern und suchen</strong>!
        </p>
      </div>
      <form method="post" action="/catalog/sync">
        <button type="submit" class="success">🚀 Katalog jetzt aktualisieren</button>
      </form>
    </div>
  </div>

  <form method="post" action="/catalog/config">
    <div class="card" style="margin-bottom:16px;">
      <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:10px;">
        <div style="display:flex; gap:16px; align-items:center; flex-wrap:wrap;">
          <label class="chk" style="font-size:0.95rem;">
            <input type="checkbox" name="catalog_enabled" {'checked' if cfg.get('catalog_enabled', True) else ''}> <strong>Auto-Katalog aktiv</strong>
          </label>
          <label class="chk" style="font-size:0.95rem;">
            <input type="checkbox" name="catalog_auto_sync" {'checked' if cfg.get('catalog_auto_sync', True) else ''}> Regelmäßig im Hintergrund aktualisieren
          </label>
        </div>
        <div class="inline-form">
          <label style="font-size:0.9rem;">Max. Folgen pro Sendung:
            <input type="number" name="catalog_max_episodes" value="{max_eps}" min="1" max="50" style="width:70px;">
          </label>
          <button type="submit">Konfiguration speichern</button>
        </div>
      </div>
    </div>

    <h3 style="margin: 20px 0 10px 0;">📦 Kuratierte Themen-Pakete (Klick zum Aktivieren)</h3>
    {catalog_cards_html}

    <div style="text-align:right; margin-top:12px; margin-bottom:24px;">
      <button type="submit">Ausgewählte Pakete speichern</button>
    </div>
  </form>

  <h3 style="margin-top:28px;">➕ Eigene Wunsch-Sendungen für den automatischen TV-Katalog</h3>
  <div class="card">
    <p class="muted">Trage hier Sendungsnamen ein, die Mediathek-STRM automatisch für deinen Fernseher spiegeln soll (z. B. "Die Rosenheim-Cops" oder "Markus Lanz"):</p>
    <form method="post" action="/catalog/add-custom" class="inline-form" style="margin-bottom:14px;">
      <input type="text" name="show_title" placeholder="Name der Sendung..." style="min-width:320px;" required>
      <button type="submit">Zur Katalog-Automatik hinzufügen</button>
    </form>
    {f"""
    <table>
      <thead><tr><th>Eigene Sendung</th><th style="text-align:right;">Aktion</th></tr></thead>
      <tbody>{custom_shows_rows}</tbody>
    </table>
    """ if custom_shows else "<p class='muted'>Noch keine eigenen Sendungen hinzugefügt.</p>"}
  </div>
  ''' if tab == 'catalog' else ''}

  {f'''
  <form method="get" action="/" class="inline-form" style="margin-bottom:20px;">
    <input type="hidden" name="tab" value="search">
    <input type="text" name="q" value="{html.escape(q)}" placeholder="Serie, Doku oder Sendung (z. B. Feuer & Flamme, Terra X)..." style="min-width:300px;" required>
    <input type="text" name="channel" value="{html.escape(channel)}" placeholder="Sender optional (ARD, ZDF, ARTE.DE...)">
    <button type="submit">Suchen</button>
  </form>
  {search_html}
  ''' if tab == 'search' else ''}

  {f'''
  <div class="card">
    <p class="muted">Manueller Import über öffentliche URLs oder Playlists (yt-dlp). Kein DRM-Support; die Verantwortung für die gewählte Quelle liegt beim Nutzer.</p>
    <form method="post" action="/import/url" class="form-grid">
      <label>URL (Playlist oder Einzelvideo)
        <input type="url" name="url" placeholder="https://..." required>
      </label>
      <label>Serien-/Ordnername in Jellyfin (optional)
        <input type="text" name="show_name" placeholder="Leer = Titel der Quelle">
      </label>
      <label>Modus
        <select name="mode">
          <option value="strm">STRM (0 MB Speicher, Proxy-Stream)</option>
          <option value="mp4">MP4 Download (lokal speichern)</option>
        </select>
      </label>
      <button type="submit">Import starten</button>
    </form>
  </div>
  ''' if tab == 'url' else ''}

  {f'''
  <div style="display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px; margin-bottom:20px; background:#171a21; border:1px solid #262a33; border-radius:8px; padding:12px 16px;">
    <div style="display:flex; gap:16px; flex-wrap:wrap; align-items:center;">
      <span>📺 <strong>{len(sorted_shows)}</strong> <span class="muted">Sendung{'en' if len(sorted_shows)!=1 else ''}</span></span>
      <span>🎬 <strong>{len(entries)}</strong> <span class="muted">Folgen ({count_strm} STRM / {count_mp4} MP4)</span></span>
      <span>🔔 <strong>{len(subs)}</strong> <span class="muted">Aktive{'s' if len(subs)==1 else ''} Abo{'s' if len(subs)!=1 else ''}</span></span>
    </div>
    <form method="post" action="/api/refresh-jellyfin" class="inline-form">
      <button type="submit" style="background:#374151; font-size:0.85rem;">🔄 Jellyfin jetzt aktualisieren</button>
    </form>
  </div>

  {f"""
  <h3 style="margin-top:20px;">Aktive Abos ({len(subs)})</h3>
  <table style="margin-bottom:24px;">
    <thead><tr><th>Sendung</th><th>Modus</th><th style="text-align:right;">Aktion</th></tr></thead>
    <tbody>{sub_rows}</tbody>
  </table>
  """ if subs else ""}

  <h3 style="margin-top:20px; margin-bottom:12px;">Import-Verlauf & Sendungen</h3>
  {shows_cards_html or '<div class="card"><p class="muted">Noch keine Sendungen importiert. Nutze die Suche oder Eigene URL, um Inhalte hinzuzufügen.</p></div>'}
  ''' if tab == 'library' else ''}

  {f'''
  <form method="post" action="/settings" class="form-grid">
    <label>Container-Medienpfad
      <input type="text" name="media_root" value="{html.escape(cfg['media_root'])}">
    </label>
    <label>Erreichbare Basis-URL dieses Containers (für .strm Proxy)
      <input type="text" name="base_url" value="{html.escape(cfg['base_url'])}">
    </label>
    <label>Jellyfin URL
      <input type="text" name="jellyfin_url" value="{html.escape(cfg['jellyfin_url'])}">
    </label>
    <label>Jellyfin API-Key
      <input type="text" name="jellyfin_api_key" value="{html.escape(cfg['jellyfin_api_key'])}">
    </label>
    <label>Standard-Modus
      <select name="default_mode">
        <option value="strm" {'selected' if cfg['default_mode']=='strm' else ''}>STRM</option>
        <option value="mp4" {'selected' if cfg['default_mode']=='mp4' else ''}>MP4 Download</option>
      </select>
    </label>
    <label>Abo-Sync Intervall (Stunden)
      <input type="number" name="sync_interval_hours" value="{cfg['sync_interval_hours']}" min="1">
    </label>
    <label class="chk"><input type="checkbox" name="use_proxy_in_strm" {'checked' if cfg.get('use_proxy_in_strm') else ''}> Proxy-Redirect in .strm nutzen (empfohlen)</label>
    <label class="chk"><input type="checkbox" name="auto_cleanup_expired" {'checked' if cfg.get('auto_cleanup_expired') else ''}> Depublizierte .strm-Dateien automatisch entfernen</label>
    <div class="inline-form">
      <button type="submit">Speichern</button>
      <button type="button" onclick="testJF()">Jellyfin testen</button>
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
    if (d.active) {{
      box.style.display = 'block';
      document.getElementById('progressText').innerText = d.current + ' (' + d.percent + '%)';
      document.getElementById('progressFill').style.width = d.percent + '%';
    }} else if (d.last_msg) {{
      box.style.display = 'block';
      document.getElementById('progressText').innerText = d.last_msg;
      document.getElementById('progressFill').style.width = '100%';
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
