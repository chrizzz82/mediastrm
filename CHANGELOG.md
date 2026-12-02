# Changelog - Mediathek-STRM

All notable changes to this project will be documented in this file.  
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [1.5.0] - 2026-12-02 (Current: server-v28.py)

### Added
- **Preserved Search Context:**
  - When importing a broadcast from the search view, the user remains on the search page (`?tab=search`) with the query string and selected channel preserved, allowing rapid multi-item importing without re-entering search parameters.
- **Dedicated Regional & Broadcaster Dropdown:**
  - Replaced the free-text channel input with a structured dropdown featuring German national networks (ARD, ZDF, 3sat, Arte, KiKa, etc.), regional Third Programmes (WDR, NDR, MDR, BR, SWR, HR, rbb, Radio Bremen, SR), and Alpine broadcasters (ORF, SRF).
- **Direct Live Input for Jellyfin Auth Verification:**
  - The "Jellyfin Verbindung testen" button now reads the API key and URL directly from form fields in real-time without requiring prior saving.
  - Multi-tier authentication support: dispatches `X-Emby-Token`, `Authorization: MediaBrowser Token="..."`, and `?api_key=...` query parameters to prevent false `401 Unauthorized` responses across all Jellyfin versions (10.8 through 10.10+).

### Changed
- **Opt-in Clean Slate on Fresh Install:**
  - Catalog presets and background synchronization are now completely disabled by default (`catalog_enabled: False`, `catalog_auto_sync: False`, `active_presets: []`).
  - New installations start with zero subscriptions and an empty media folder; users explicitly select only the categories they wish to track.
- **Natural Terminology:**
  - Replaced technical jargon `"Medien-Wurzelverzeichnis"` with `"Medien-Quelle (Jellyfin Speicherpfad)"`.

---

## [1.4.0] - 2026-12-01 (Current: server-v27.py)

### Added
- **Dedicated Root Categories for Jellyfin:**
  - `Nachrichten` (News): Dedicated library for daily current affairs (*Tagesschau*, *Tagesthemen*, *heute*, *heute journal*, *ZDF spezial*, *Brennpunkt*).
  - `Regional` (Local TV): Isolated storage for German third programmes and regional broadcasts (*WDR Lokalzeit* across all regions, *NDR Hamburg Journal*, *Hallo Niedersachsen*, *BR Abendschau*, *MDR Sachsenspiegel*, *SWR Landesschau*, etc.).
  - `Krimis` (Crime Drama): Dedicated library separating crime procedurals (*Tatort*, *Polizeiruf 110*, etc.) to keep the main series library clean.
  - `Magazine` (Consumer & Tech): Dedicated section for advisory shows (*WISO*, *Markt*, *Plusminus*, *c't magazin*).
- **Year-Based Season Scheme for Daily Broadcasts:**
  - News and regional programs are automatically organized under `Season YYYY`.
  - Standardized naming scheme `S{YYYY}E{MMDD} - YYYY-MM-DD - Title.strm` ensuring clean chronological sorting in Jellyfin (newest episodes always on top).
- **Dead Stream Scanner & Auto-Purge:**
  - Fast HTTP HEAD/Range health checks against CDN endpoints (detecting `404 Not Found`, `410 Gone`, `403 Forbidden`).
  - Automatic deletion of expired `.strm` stream files, accompanying `.nfo` metadata, and cached thumbnails.
  - Automatic cleanup of emptied season and show directories.
  - New web UI button: `🧹 Tote Links bereinigen` (Clean dead links).
  - Background execution integrated into the daily scheduled sync cycle.

### Fixed
- Resolved folder clutter where regional *WDR Lokalzeit* editions intermingled with fictional series.
- Eliminated invalid phantom seasons for daily broadcasts lacking traditional episode numbering.

---

## [1.3.0] - 2026-11-30 (Current: server-v26.py)

### Added
- **Full DACH Public Broadcaster Coverage:**
  - Seamless integration for ARD, ZDF, Arte, 3sat, KiKa, ORF (Austria), and SRF (Switzerland).
- **Extended Catalog Presets:**
  - Curated presets for Talk Shows, Satire & Comedy, History, True Crime, Cooking, Health, and Kids.
- **Task Management & Progress Tracking:**
  - Real-time progress bar with percentage indicator in the web dashboard.
  - Global cancellation control (`/api/cancel`) for ongoing import and sync tasks.

---

## [1.2.0] - 2026-11-28

### Changed
- **Direct CDN Streaming (Direct Play):**
  - Writes direct HTTPS CDN stream URLs into `.strm` files by default.
  - Prevents HTTP 405 errors during Jellyfin `ffprobe` pre-checks and eliminates unnecessary proxy CPU/network overhead.

### Fixed
- Sanitized redundant redirect chains from third-party scrapers.
- Automated filtering of accessibility duplicates (audio descriptions and sign language / DGS).

---

## [1.1.0] - 2026-11-28

### Added
- **3-Tier Thumbnail Engine:**
  1. Primary extraction of native broadcaster preview images from metadata.
  2. Webpage crawler fallback.
  3. Video frame capture fallback via `ffmpeg` at timestamp 00:01:00 for guaranteed poster coverage.
- Automatic creation of `poster.jpg`, `backdrop.jpg`, and season posters (`seasonXX-poster.jpg`).
- Automatic German subtitle extraction (`.de.vtt` / `.de.srt`).

---

## [1.0.0] - 2026-11-27

### Initial Release
- FastAPI web UI and backend service.
- Integration with the MediathekViewWeb API.
- Dual-mode importing: lightweight 0 MB `.strm` pointers or full offline MP4 downloads.
- Automatic Jellyfin-compatible XML NFO generation (`tvshow.nfo`, `episodedetails`, `movie`).
- Automated Jellyfin library scan triggers via API token.
